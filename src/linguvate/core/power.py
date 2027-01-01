# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Turning the computer off when a long job is over.

The commands are the ones the operating system offers to a normal user, so no administrator rights are asked for.
Nothing here imports GTK: the interface decides when to call it and warns the user first.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable

# How long a shutdown command may take to hand the request over to the system.
_COMMAND_TIMEOUT_SECONDS = 15


class ShutdownFailed(Exception):
    """The computer could not be asked to turn off. The message says why, for the user."""


def shutdown_commands(platform: str | None = None) -> list[list[str]]:
    """Return the commands that turn the computer off on ``platform``, in the order they are tried.

    Args:
        platform: A ``sys.platform`` value; the running system when omitted.

    Returns:
        Nothing for a system this application does not know how to turn off.
    """
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return [["shutdown", "/s", "/t", "0"]]
    if platform == "darwin":
        return [["osascript", "-e", 'tell application "System Events" to shut down']]
    if platform.startswith("linux"):
        return [["systemctl", "poweroff"], ["loginctl", "poweroff"], ["shutdown", "-h", "now"]]
    return []


def can_shut_down(platform: str | None = None) -> bool:
    """Return whether the application knows how to turn this system off."""
    return bool(shutdown_commands(platform))


def shut_down(platform: str | None = None, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
    """Ask the system to turn the computer off.

    Each command is tried until one is accepted, so a system without ``systemctl`` falls back to the next one.

    Args:
        platform: A ``sys.platform`` value; the running system when omitted.
        run: Runs a command like ``subprocess.run``; replaced by the tests.

    Raises:
        ShutdownFailed: The system has no known command, or every command was refused.
    """
    commands = shutdown_commands(platform)
    if not commands:
        raise ShutdownFailed("This system cannot be turned off from here.")
    reason = ""
    for command in commands:
        try:
            result = run(command, capture_output=True, text=True, timeout=_COMMAND_TIMEOUT_SECONDS, check=False)
        except FileNotFoundError:
            continue
        except (OSError, subprocess.SubprocessError) as error:
            reason = str(error)
            continue
        if result.returncode == 0:
            return
        reason = (result.stderr or "").strip().splitlines()[0] if (result.stderr or "").strip() else reason
    raise ShutdownFailed(reason or "No shutdown command is available.")
