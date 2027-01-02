# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The video history store (core/video_history.py): what it keeps, finds and forgets.

It is also kept apart from the translation history."""

import os
import sqlite3
import stat
import sys

import pytest

from linguvate.core import paths
from linguvate.core.history import HistoryStore
from linguvate.core.video_history import VIDEO_HISTORY_KEEP, VideoHistoryStore, VideoJobEntry


@pytest.fixture
def store(tmp_path):
    opened = VideoHistoryStore(tmp_path / "data" / "video_history.db")
    yield opened
    opened.close()


def add(store, path="/videos/lecture.mp4", **kwargs):
    kwargs.setdefault("is_folder", False)
    kwargs.setdefault("files", 1)
    kwargs.setdefault("mode", "translate")
    kwargs.setdefault("source_language", "English")
    kwargs.setdefault("target_languages", ["Arabic"])
    return store.add(path, **kwargs)


# --- Where it lives and when it exists ---

def test_the_database_has_a_file_of_its_own_next_to_the_translation_history(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert VideoHistoryStore().path == paths.data_dir() / "video_history.db"
    assert VideoHistoryStore().path != HistoryStore().path


def test_nothing_is_created_until_something_is_added(store):
    assert store.find() == [] and store.count() == 0 and store.get(1) is None
    assert store.delete(1) is False and store.clear() == 0
    assert not store.path.exists() and not store.path.parent.exists()
    add(store)
    assert store.path.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no permission bits")
def test_the_database_is_private_to_the_user(store):
    add(store)
    assert stat.S_IMODE(os.stat(store.path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(store.path.parent).st_mode) == 0o700


# --- Adding ---

def test_an_added_job_comes_back_whole(store):
    entry = add(
        store, "/courses/python", is_folder=True, files=12, mode="translate", source_language="Auto-detect",
        target_languages=["Arabic", "French"], output_dir="/out", seconds=3600.5, now=1234.5,
    )
    assert entry == VideoJobEntry(
        id=entry.id, created_at=1234.5, input_path="/courses/python", is_folder=True, files=12, mode="translate",
        source_language="Auto-detect", target_languages=("Arabic", "French"), output_dir="/out", seconds=3600.5,
    )
    assert store.get(entry.id) == entry


def test_a_job_that_only_transcribed_has_no_target_languages(store):
    entry = add(store, mode="transcribe", target_languages=[])
    assert entry.mode == "transcribe" and entry.target_languages == ()


def test_the_same_job_twice_is_two_entries(store):
    add(store)
    add(store)
    assert store.count() == 2


def test_a_job_without_a_path_or_with_an_unknown_mode_is_not_kept(store):
    assert add(store, "  ") is None and add(store, mode="dub") is None
    assert store.count() == 0


def test_language_names_in_any_script_survive(store):
    entry = add(store, source_language="العربية", target_languages=["日本語", "Français"])
    assert store.get(entry.id).target_languages == ("日本語", "Français")
    assert store.get(entry.id).source_language == "العربية"


def test_only_the_newest_entries_are_kept(store):
    for number in range(5):
        add(store, f"/videos/{number}.mp4", keep=3)
    assert [entry.input_path for entry in store.find()] == ["/videos/4.mp4", "/videos/3.mp4", "/videos/2.mp4"]


def test_a_thousand_jobs_are_kept_by_default(store):
    assert VIDEO_HISTORY_KEEP == 1000


# --- Reading ---

def test_entries_come_newest_first_and_page_by_id(store):
    for number in range(5):
        add(store, f"/videos/{number}.mp4")
    first = store.find(limit=2)
    assert [entry.input_path for entry in first] == ["/videos/4.mp4", "/videos/3.mp4"]
    second = store.find(limit=2, before_id=first[-1].id)
    assert [entry.input_path for entry in second] == ["/videos/2.mp4", "/videos/1.mp4"]


def test_a_search_needs_every_word_in_any_order(store):
    add(store, "/courses/python/week1.mp4", target_languages=["Arabic"])
    add(store, "/courses/rust/week1.mp4", target_languages=["French"])
    assert [e.input_path for e in store.find("python arabic")] == ["/courses/python/week1.mp4"]
    assert [e.input_path for e in store.find("week1 french")] == ["/courses/rust/week1.mp4"]
    assert store.find("python french") == [] and store.count("week1") == 2


def test_a_search_ignores_case_accents_and_arabic_vowel_marks(store):
    add(store, "/vidéos/Cours.mp4", target_languages=["Français"])
    add(store, "/videos/درس.mp4", target_languages=["العربية"])
    assert store.count("COURS francais") == 1
    assert store.count("درس") == 1


def test_wildcard_characters_in_a_search_are_taken_literally(store):
    add(store, "/videos/100%_done.mp4")
    add(store, "/videos/other.mp4")
    assert [e.input_path for e in store.find("100%_")] == ["/videos/100%_done.mp4"]


# --- Forgetting ---

def test_a_deleted_entry_can_be_put_back_in_its_place(store):
    first, second = add(store, "/a.mp4"), add(store, "/b.mp4")
    assert store.delete(first.id) is True and store.delete(first.id) is False
    assert store.restore(first) is True and store.restore(first) is False
    assert [e.id for e in store.find()] == [second.id, first.id]


def test_clearing_forgets_everything_and_wipes_the_text(store):
    secret = "/home/me/a-single-secret-folder/video.mp4"
    add(store, secret)
    add(store, "/other.mp4")
    assert store.clear() == 2 and store.count() == 0
    store.close()
    assert secret.encode() not in store.path.read_bytes()


# --- Apart from the translation history ---

def test_clearing_one_history_leaves_the_other_alone(tmp_path):
    texts = HistoryStore(tmp_path / "history.db")
    videos = VideoHistoryStore(tmp_path / "video_history.db")
    try:
        texts.add("English", "Spanish", "Hello", "Hola")
        add(videos)
        assert videos.clear() == 1
        assert texts.count() == 1
        add(videos)
        assert texts.clear() == 1
        assert videos.count() == 1
    finally:
        texts.close()
        videos.close()


# --- The database across sessions and damage ---

def test_entries_survive_closing_and_opening_again(store):
    entry = add(store, now=99.5)
    store.close()
    assert VideoHistoryStore(store.path).get(entry.id) == entry


def test_a_new_database_records_its_schema_version(store):
    add(store)
    store.close()
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1


def test_a_database_from_a_newer_release_is_left_strictly_alone(store):
    add(store)
    store.close()
    with sqlite3.connect(store.path) as connection:
        connection.execute("PRAGMA user_version = 4")
    before = store.path.read_bytes()
    newer = VideoHistoryStore(store.path)
    assert newer.find() == [] and newer.count() == 0
    assert add(newer) is None and newer.delete(1) is False and newer.clear() == 0
    assert store.path.read_bytes() == before
    assert not store.path.with_name("video_history.db.broken").exists()


@pytest.mark.parametrize("content", [b"this is not a database at all, just some text", b"\x00" * 200])
def test_a_file_that_is_not_a_database_is_set_aside_and_replaced(store, content):
    store.path.parent.mkdir(parents=True)
    store.path.write_bytes(content)
    entry = add(store)
    assert entry is not None and store.get(entry.id) == entry
    assert store.path.with_name("video_history.db.broken").read_bytes() == content


def test_a_stored_list_of_languages_that_is_not_a_list_gives_none(store):
    entry = add(store)
    store.close()
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE video_jobs SET target_languages = ?", ('{"not": "a list"}',))
    assert VideoHistoryStore(store.path).get(entry.id).target_languages == ()
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE video_jobs SET target_languages = ?", ("garbage",))
    assert VideoHistoryStore(store.path).get(entry.id).target_languages == ()
