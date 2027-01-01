# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What the history stores have in common: one small SQLite file that is private to the user.

The file carries a schema version, so a later release can add columns without losing anyone's data (a store lists
its migration steps); a damaged file is set aside as ``<name>.broken`` and replaced by a fresh one rather than
blocking the app; and a file written by a *newer* release is left strictly alone (the store is unavailable, nothing
is changed).

A store is a convenience, never a reason for the app to fail: its methods are decorated with ``safe``, which catches
database errors, logs them, and answers as if there were nothing to report (None, an empty list, zero, False). Use a
store from one thread: the GTK main loop.
"""

from __future__ import annotations

import functools
import logging
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger(__name__)


class StoreUnavailable(Exception):
    """The database cannot be used (it comes from a newer release); the store does nothing rather than risk it."""


def safe(empty: Callable[[], object]):
    """Decorate a store method so that it returns ``empty()`` (and logs why) instead of raising a database error.

    A database that SQLite reports as damaged is set aside and the method is tried once more on a fresh one, so a
    record that arrives just after the damage is found is not lost.
    """
    def decorate(method):
        @functools.wraps(method)
        def wrapper(self, *args, **kwargs):
            for attempt in (1, 2):
                try:
                    return method(self, *args, **kwargs)
                except (sqlite3.OperationalError, StoreUnavailable, OSError) as error:
                    # Locked, no space, no permission, or a newer release's file: not damage, so left as it is.
                    log.warning("%s: %s failed: %s", self.label, method.__name__, error)
                    return empty()
                except sqlite3.DatabaseError as error:
                    # Only the base class means "damaged"; its subclasses (integrity errors and the like) describe
                    # ordinary failures.
                    if type(error) is not sqlite3.DatabaseError:
                        log.warning("%s: %s failed: %s", self.label, method.__name__, error)
                        return empty()
                    log.warning("%s: the database is damaged (%s)", self.label, error)
                    if attempt == 2 or not self._set_aside():
                        return empty()
                except sqlite3.Error as error:
                    log.warning("%s: %s failed: %s", self.label, method.__name__, error)
                    return empty()
        return wrapper
    return decorate


class SqliteStore:
    """A SQLite file with a versioned schema, opened on first use.

    A subclass names itself in ``label`` (for the log), lists its schema steps in ``_migration_steps`` and may add
    functions to every new connection in ``_add_functions``. The location is settled when the store is made, so one
    store always means one database. Nothing is created on disk until something is written.

    Args:
        path: The database file.
    """

    #: How the store is named in the log.
    label = "Store"

    def __init__(self, path: Path) -> None:
        self._path = path
        self._connection: sqlite3.Connection | None = None

    @property
    def path(self) -> Path:
        """The location of the database file."""
        return self._path

    def close(self) -> None:
        """Close the database connection, if one is open; a later call reopens it as needed."""
        if self._connection is not None:
            try:
                self._connection.close()
            except sqlite3.Error:
                pass
            self._connection = None

    # --- Hooks of a subclass ---

    def _migration_steps(self) -> list[Callable[[sqlite3.Connection], None]]:
        """Return the schema steps. Step n takes a database from version n to version n + 1.

        Append a step to change the schema; never edit one that has shipped. The database's ``user_version`` says
        how many steps it has been through.
        """
        raise NotImplementedError

    def _add_functions(self, connection: sqlite3.Connection) -> None:
        """Register the SQL functions the store's queries use on a new connection."""

    # --- Database ---

    @staticmethod
    @contextmanager
    def _transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
        """Run the block in one write transaction: commit on success, roll back on any exception."""
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        connection.execute("COMMIT")

    def _open(self) -> sqlite3.Connection:
        """Return the database connection, creating the database the first time it is needed."""
        if self._connection is None:
            self._connection = self._connect()
        return self._connection

    def _existing(self) -> sqlite3.Connection | None:
        """Return the database connection if the database exists, else None.

        Reading, deleting and clearing use this, so they never create the database.
        """
        if self._connection is None and not self.path.exists():
            return None
        return self._open()

    def _connect(self) -> sqlite3.Connection:
        """Open the database, first creating its folder (private to the user) if needed."""
        path = self.path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        return self._prepare(path)

    def _set_aside(self) -> bool:
        """Move a damaged database and its journal files out of the way, as ``<name>.broken``.

        Returns False if the database could not be moved.
        """
        self.close()
        path = self.path
        try:
            os.replace(path, path.with_name(path.name + ".broken"))
        except OSError as error:
            log.warning("%s: could not set %s aside: %s", self.label, path, error)
            return False
        for suffix in ("-journal", "-wal", "-shm"):
            try:
                os.unlink(path.with_name(path.name + suffix))
            except OSError:
                pass
        return True

    def _prepare(self, path: Path) -> sqlite3.Connection:
        """Open the database file, creating it if needed, and bring its schema up to date."""
        if not path.exists():
            # Created with mode 0600, so that the file is private from the first byte.
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        # Autocommit: transactions are begun by hand (see _transaction), which also makes the schema changes in
        # _migrate part of one.
        connection = sqlite3.connect(path, timeout=5.0, isolation_level=None)
        try:
            connection.row_factory = sqlite3.Row
            self._add_functions(connection)
            # Deleted text is wiped, not left behind in the file's free space.
            connection.execute("PRAGMA secure_delete = ON")
            self._migrate(connection)
        except BaseException:
            connection.close()
            raise
        return connection

    def _migrate(self, connection: sqlite3.Connection) -> None:
        """Run the migration steps this database has not been through yet, all in one transaction.

        Raises:
            StoreUnavailable: The database was written by a newer release.
        """
        steps = self._migration_steps()
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > len(steps):
            raise StoreUnavailable(f"the database is version {version}, this release understands {len(steps)}")
        if version == len(steps):
            return
        connection.execute("BEGIN IMMEDIATE")
        try:
            for step in steps[version:]:
                step(connection)
            connection.execute(f"PRAGMA user_version = {len(steps)}")
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        connection.execute("COMMIT")
