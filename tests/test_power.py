# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Turning the computer off: which commands each system gets, and what happens when they fail."""

import subprocess
from types import SimpleNamespace

import pytest

from linguvate.core import power


def runner(*results):
    """A stand-in for subprocess.run that answers with each of ``results`` in turn and remembers the commands."""
    answers = list(results)
    asked = []

    def run(command, **_kwargs):
        asked.append(command)
        answer = answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    run.asked = asked
    return run


def done(code=0, error=""):
    return SimpleNamespace(returncode=code, stderr=error)


def test_windows_is_turned_off_at_once():
    assert power.shutdown_commands("win32") == [["shutdown", "/s", "/t", "0"]]


def test_linux_tries_systemd_first_and_the_classic_command_last():
    commands = power.shutdown_commands("linux")
    assert commands[0] == ["systemctl", "poweroff"] and commands[-1] == ["shutdown", "-h", "now"]


def test_macos_asks_the_system_events_application():
    assert power.shutdown_commands("darwin")[0][0] == "osascript"


def test_the_running_system_is_the_default(monkeypatch):
    monkeypatch.setattr(power.sys, "platform", "win32")
    assert power.shutdown_commands() == power.shutdown_commands("win32")


def test_an_unknown_system_cannot_be_turned_off():
    assert power.shutdown_commands("plan9") == [] and not power.can_shut_down("plan9")
    with pytest.raises(power.ShutdownFailed):
        power.shut_down("plan9", run=runner())


def test_known_systems_can_be_turned_off():
    assert all(power.can_shut_down(name) for name in ("linux", "win32", "darwin"))


def test_the_first_command_that_is_accepted_is_the_last_one_run():
    run = runner(done())
    power.shut_down("linux", run=run)
    assert run.asked == [["systemctl", "poweroff"]]


def test_a_missing_command_gives_way_to_the_next_one():
    run = runner(FileNotFoundError(), done())
    power.shut_down("linux", run=run)
    assert run.asked == [["systemctl", "poweroff"], ["loginctl", "poweroff"]]


def test_a_refused_command_gives_way_to_the_next_one():
    run = runner(done(1, "Access denied"), done())
    power.shut_down("linux", run=run)
    assert len(run.asked) == 2


def test_when_every_command_fails_the_reason_of_the_last_refusal_is_given():
    run = runner(done(1, "Access denied\nmore"), done(1, ""), done(1, "Not allowed"))
    with pytest.raises(power.ShutdownFailed, match="Not allowed"):
        power.shut_down("linux", run=run)


def test_a_reason_given_earlier_is_kept_when_a_later_command_says_nothing():
    run = runner(done(1, "Access denied"), done(1, ""), FileNotFoundError())
    with pytest.raises(power.ShutdownFailed, match="Access denied"):
        power.shut_down("linux", run=run)


def test_when_no_command_exists_the_error_still_says_something():
    run = runner(FileNotFoundError(), FileNotFoundError(), FileNotFoundError())
    with pytest.raises(power.ShutdownFailed, match="No shutdown command"):
        power.shut_down("linux", run=run)


def test_a_command_that_hangs_is_reported():
    run = runner(subprocess.TimeoutExpired("systemctl", 15), done())
    power.shut_down("linux", run=run)
    assert len(run.asked) == 2
