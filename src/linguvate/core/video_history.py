# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The Video tab's history: every job that ended well, kept in a small SQLite database of its own.

It is separate from the translation history of the Text tab (``core.history``): its own file, its own switch and its
own list, so that clearing or turning off one never touches the other. Nothing leaves the computer, and the file is
private to the user. A job is one entry, whether it covered a single video or a whole folder.

The plumbing (schema versions, a damaged file, a newer release's file) is shared with the translation history (see
``core.sqlite_store``); like it, this store never raises a database error.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .history import like_pattern, search_fold
from .paths import data_dir
from .sqlite_store import SqliteStore
from .sqlite_store import safe as _safe

VIDEO_HISTORY_FILE_NAME = "video_history.db"
# How many jobs are kept. Older ones are removed first.
VIDEO_HISTORY_KEEP = 1000
DEFAULT_PAGE_SIZE = 50
MODES = ("transcribe", "translate")


@dataclass(frozen=True)
class VideoJobEntry:
    """One job of the Video tab that finished.

    Attributes:
        id: Database key; entries are ordered by it, newest last.
        created_at: When the job finished, in seconds since the epoch (UTC).
        input_path: The video, subtitle file or folder that was chosen.
        is_folder: Whether ``input_path`` is a folder (a batch).
        files: How many files the job covered.
        mode: ``"transcribe"`` or ``"translate"``.
        source_language: As the picker showed it: a language name, or "Auto-detect".
        target_languages: The languages translated into; empty when the job only transcribed.
        output_dir: The folder chosen for the output; empty when it went next to each input file.
        seconds: How long the job took.
    """

    id: int
    created_at: float
    input_path: str
    is_folder: bool
    files: int
    mode: str
    source_language: str
    target_languages: tuple[str, ...] = ()
    output_dir: str = ""
    seconds: float = 0.0


@dataclass(frozen=True)
class VideoJobRecord:
    """What the Video tab reports when a job ends well: an entry before the store has given it an id and a time.

    The attributes are those of ``VideoJobEntry`` that the job decides, and the names match the arguments of
    ``VideoHistoryStore.add``.
    """

    input_path: str
    is_folder: bool
    files: int
    mode: str
    source_language: str
    target_languages: tuple[str, ...] = ()
    output_dir: str = ""
    seconds: float = 0.0


# Everything a search looks at, joined into one folded string (search_fold is registered on the connection).
_HAYSTACK = "search_fold(input_path || ' ' || source_language || ' ' || target_languages || ' ' || output_dir)"


def _where(query: str, before_id: int | None) -> tuple[str, list]:
    """Return the WHERE clause (and its values) for a search: every word of the query must appear somewhere."""
    conditions: list[str] = []
    values: list = []
    for term in search_fold(query).split():
        conditions.append(f"{_HAYSTACK} LIKE ? ESCAPE '\\'")
        values.append(like_pattern(term))
    if before_id is not None:
        conditions.append("id < ?")
        values.append(before_id)
    return (" WHERE " + " AND ".join(conditions)) if conditions else "", values


def _create_video_jobs(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE video_jobs (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at        REAL    NOT NULL,
            input_path        TEXT    NOT NULL,
            is_folder         INTEGER NOT NULL DEFAULT 0,
            files             INTEGER NOT NULL DEFAULT 1,
            mode              TEXT    NOT NULL,
            source_language   TEXT    NOT NULL DEFAULT '',
            target_languages  TEXT    NOT NULL DEFAULT '[]',
            output_dir        TEXT    NOT NULL DEFAULT '',
            seconds           REAL    NOT NULL DEFAULT 0
        )
        """
    )


# Step n takes a database from version n to version n + 1. Append a step to change the schema; never edit one that
# has shipped.
_MIGRATIONS: list[Callable[[sqlite3.Connection], None]] = [_create_video_jobs]


class VideoHistoryStore(SqliteStore):
    """The video jobs kept so far.

    The location is settled when the store is made (the XDG data folder as it is then, or the ``path`` given), so one
    store always means one database. Nothing is created on disk until something is added.
    """

    label = "Video history"

    def __init__(self, path: Path | None = None) -> None:
        super().__init__(path if path is not None else data_dir() / VIDEO_HISTORY_FILE_NAME)

    def _migration_steps(self) -> list[Callable[[sqlite3.Connection], None]]:
        return _MIGRATIONS

    def _add_functions(self, connection: sqlite3.Connection) -> None:
        connection.create_function("search_fold", 1, search_fold, deterministic=True)

    # --- Writing ---

    @_safe(lambda: None)
    def add(
        self, input_path: str, *, is_folder: bool, files: int, mode: str, source_language: str,
        target_languages: list[str] | tuple[str, ...] = (), output_dir: str = "", seconds: float = 0.0,
        keep: int = VIDEO_HISTORY_KEEP, now: float | None = None,
    ) -> VideoJobEntry | None:
        """Remember a finished job and return it (None if there was nothing to remember).

        Only the newest ``keep`` entries stay. ``now`` replaces the current time as the entry's timestamp.
        """
        if not input_path.strip() or mode not in MODES:
            return None
        moment = time.time() if now is None else now
        with self._transaction(self._open()) as connection:
            entry_id = connection.execute(
                "INSERT INTO video_jobs (created_at, input_path, is_folder, files, mode, source_language,"
                " target_languages, output_dir, seconds) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (moment, input_path, int(is_folder), max(files, 0), mode, source_language,
                 json.dumps(list(target_languages), ensure_ascii=False), output_dir, seconds),
            ).lastrowid
            self._trim(connection, keep)
            row = connection.execute("SELECT * FROM video_jobs WHERE id = ?", (entry_id,)).fetchone()
        return _entry(row) if row is not None else None

    @_safe(lambda: False)
    def restore(self, entry: VideoJobEntry) -> bool:
        """Put back an entry that was just deleted, in its old place (it keeps its id and time).

        Returns False if an entry with that id exists again.
        """
        with self._transaction(self._open()) as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO video_jobs (id, created_at, input_path, is_folder, files, mode,"
                " source_language, target_languages, output_dir, seconds) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (entry.id, entry.created_at, entry.input_path, int(entry.is_folder), entry.files, entry.mode,
                 entry.source_language, json.dumps(list(entry.target_languages), ensure_ascii=False),
                 entry.output_dir, entry.seconds),
            )
            return cursor.rowcount == 1

    @_safe(lambda: False)
    def delete(self, entry_id: int) -> bool:
        """Delete one entry and return whether it existed."""
        connection = self._existing()
        if connection is None:
            return False
        with self._transaction(connection):
            return connection.execute("DELETE FROM video_jobs WHERE id = ?", (entry_id,)).rowcount == 1

    @_safe(lambda: 0)
    def clear(self) -> int:
        """Forget everything and return how many entries there were.

        The file is compacted afterwards, and the deleted text is overwritten rather than left in the file's free
        space.
        """
        connection = self._existing()
        if connection is None:
            return 0
        with self._transaction(connection):
            removed = connection.execute("DELETE FROM video_jobs").rowcount
        connection.execute("VACUUM")
        return removed

    @staticmethod
    def _trim(connection: sqlite3.Connection, keep: int) -> int:
        """Delete all but the newest *keep* entries; must be called inside a transaction."""
        return connection.execute(
            "DELETE FROM video_jobs WHERE id NOT IN (SELECT id FROM video_jobs ORDER BY id DESC LIMIT ?)",
            (max(keep, 0),),
        ).rowcount

    # --- Reading ---

    @_safe(list)
    def find(
        self, query: str = "", *, limit: int = DEFAULT_PAGE_SIZE, before_id: int | None = None,
    ) -> list[VideoJobEntry]:
        """Return the entries, newest first, that contain every word of ``query`` (all of them when it is blank).

        To get the next page, pass the id of the last entry of the previous one as ``before_id``.
        """
        connection = self._existing()
        if connection is None:
            return []
        where, values = _where(query, before_id)
        rows = connection.execute(
            f"SELECT * FROM video_jobs{where} ORDER BY id DESC LIMIT ?", [*values, max(limit, 0)],
        ).fetchall()
        return [_entry(row) for row in rows]

    @_safe(lambda: 0)
    def count(self, query: str = "") -> int:
        """Return how many entries match *query* (all of them when it is blank)."""
        connection = self._existing()
        if connection is None:
            return 0
        where, values = _where(query, None)
        return connection.execute(f"SELECT COUNT(*) FROM video_jobs{where}", values).fetchone()[0]

    @_safe(lambda: None)
    def get(self, entry_id: int) -> VideoJobEntry | None:
        """Return the entry with this id, or None if there is none."""
        connection = self._existing()
        row = None if connection is None else connection.execute(
            "SELECT * FROM video_jobs WHERE id = ?", (entry_id,)).fetchone()
        return _entry(row) if row is not None else None


def _languages(text: str) -> tuple[str, ...]:
    """Return the languages in a stored list; a value that is not a list of names (a hand-edited file) gives none."""
    try:
        names = json.loads(text)
    except ValueError:
        return ()
    if not isinstance(names, list):
        return ()
    return tuple(name for name in names if isinstance(name, str))


def _entry(row: sqlite3.Row) -> VideoJobEntry:
    return VideoJobEntry(
        id=row["id"], created_at=row["created_at"], input_path=row["input_path"], is_folder=bool(row["is_folder"]),
        files=row["files"], mode=row["mode"], source_language=row["source_language"],
        target_languages=_languages(row["target_languages"]), output_dir=row["output_dir"], seconds=row["seconds"],
    )
