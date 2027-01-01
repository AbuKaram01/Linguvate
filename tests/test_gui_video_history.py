# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The video history driven through the real interface (see gui_support.py).

Covers jobs being recorded, the Video History dialog with its own menu entry, and its settings in Preferences. It is
a list of its own, apart from the history of translated text. The pipeline is a stand-in.
"""

# Fixtures are imported so that pytest finds them by name; used as arguments, they look unused (F401) and
# redefined (F811) to ruff.
# ruff: noqa: F401, F811

import time
from types import SimpleNamespace

import pytest
from gui_support import (
    Adw, AppConfig, Gtk, capture_toasts, downloader, env, fake_translation, open_preferences, pump, ready_models,
    run_text_job, toast_text, walk,
)

from linguvate.core.cancel import OperationCancelled
from linguvate.core.video_history import VideoJobRecord
from linguvate.gui.tabs import video_tab
from linguvate.gui.video_history_dialog import PAGE_SIZE, VideoHistoryDialog

LONG_AGO = 1_700_000_000.0


# --- Helpers ---

def fill(app, count, *, start=0, target="Arabic"):
    """``count`` saved jobs, numbered, the last one the newest."""
    for number in range(start, start + count):
        app.video_history.add(
            f"/videos/lesson {number}.mp4", is_folder=False, files=1, mode="translate", source_language="English",
            target_languages=[target], seconds=61.0, now=LONG_AGO + number,
        )


def open_video_history(app, window) -> VideoHistoryDialog:
    app.activate_action("video-history", None)
    pump(0.2)
    assert isinstance(window._video_history_dialog, VideoHistoryDialog)
    return window._video_history_dialog


def rows_of(dialog) -> list:
    rows, child = [], dialog._list.get_first_child()
    while child is not None:
        rows.append(child)
        child = child.get_next_sibling()
    return rows


def titles_of(dialog) -> list[str]:
    return [row.get_title() for row in rows_of(dialog)]


def open_row(row):
    """Open a row so that its details are built."""
    row.set_expanded(True)
    pump(0.1)
    return row


def button(widget, label=None, tooltip=None):
    return next((w for w in walk(widget) if isinstance(w, Gtk.Button)
                 and (label is None or w.get_label() == label)
                 and (tooltip is None or w.get_tooltip_text() == tooltip)), None)


def search(dialog, text):
    dialog._search.set_text(text)
    assert pump(2.0, until=lambda: dialog._query == text)


def shown_page(dialog) -> str:
    return dialog._pages.get_visible_child_name()


def clipboard_text(widget) -> str:
    got = []
    clipboard = widget.get_clipboard()
    clipboard.read_text_async(None, lambda source, result: got.append(source.read_text_finish(result)))
    assert pump(2.0, until=lambda: bool(got))
    return got[0]


def set_config(**changes) -> None:
    config = AppConfig.load()
    for name, value in changes.items():
        setattr(config, name, value)
    config.save()


def record(path="/videos/talk.mp4", **kwargs) -> VideoJobRecord:
    fields = dict(
        input_path=path, is_folder=False, files=1, mode="translate", source_language="English",
        target_languages=("Arabic",), output_dir="", seconds=3.0,
    )
    fields.update(kwargs)
    return VideoJobRecord(**fields)


@pytest.fixture
def pipelines(monkeypatch):
    """Stands in for BatchPipeline: whatever the test puts in ``run`` is what the job does."""
    stand_in = SimpleNamespace(run=lambda: None)

    class FakePipeline:
        def __init__(self, *_args, **_kwargs):
            pass

        def run(self):
            stand_in.run()

    monkeypatch.setattr(video_tab, "BatchPipeline", FakePipeline)
    return stand_in


def run_video_job(tab):
    tab._on_start_clicked(None)
    assert pump(3.0, until=lambda: tab._worker is not None and not tab.is_busy)
    pump(0.1)


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "lecture.mp4"
    path.write_bytes(b"x")
    return path


# --- Recording ---

def test_a_finished_job_is_recorded_with_everything_about_it(env, tmp_path, video, pipelines):
    app, window = env
    ready_models(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    tab = window._video_tab
    tab._show_file(str(video))
    tab._mode_row.set_selected(1)
    tab._source_picker.set_selected("English")
    tab._target_picker.set_selected(["Arabic", "French"])
    tab._show_output_dir(str(out))
    run_video_job(tab)
    [entry] = app.video_history.find()
    assert (entry.input_path, entry.is_folder, entry.files, entry.mode) == (str(video), False, 1, "translate")
    assert entry.source_language == "English" and entry.target_languages == ("Arabic", "French")
    assert entry.output_dir == str(out)
    assert 0 <= entry.seconds < 5 and abs(entry.created_at - time.time()) < 30


def test_a_folder_is_one_entry_with_the_number_of_its_files(env, tmp_path, pipelines):
    app, window = env
    ready_models(tmp_path)
    window._video_tab._mode_row.set_selected(0)
    course = tmp_path / "course"
    course.mkdir()
    for name in ("a.mp4", "b.mkv", "c.srt"):
        (course / name).write_bytes(b"x")
    tab = window._video_tab
    tab._show_folder(str(course))
    run_video_job(tab)
    [entry] = app.video_history.find()
    assert entry.is_folder and entry.files == 3 and entry.input_path == str(course)
    assert entry.mode == "transcribe" and entry.target_languages == ()
    assert entry.source_language == "Auto-detect" and entry.output_dir == ""


def test_a_job_that_failed_or_was_stopped_is_not_recorded(env, tmp_path, video, pipelines):
    app, window = env
    ready_models(tmp_path)
    window._video_tab._mode_row.set_selected(0)
    tab = window._video_tab
    tab._show_file(str(video))

    def fail():
        raise ValueError("no speech detected")

    pipelines.run = fail
    run_video_job(tab)

    def stop():
        raise OperationCancelled

    pipelines.run = stop
    run_video_job(tab)
    assert app.video_history.count() == 0 and not app.video_history.path.exists()


def test_nothing_is_recorded_while_the_video_history_is_turned_off(env, tmp_path, video, pipelines):
    app, window = env
    ready_models(tmp_path)
    window._video_tab._mode_row.set_selected(0)
    set_config(video_history_enabled=False)
    window._video_tab._show_file(str(video))
    run_video_job(window._video_tab)
    assert app.video_history.count() == 0 and not app.video_history.path.exists()


def test_the_two_histories_are_kept_apart(env, tmp_path, video, pipelines, monkeypatch):
    app, window = env
    ready_models(tmp_path)
    window._video_tab._mode_row.set_selected(0)
    fake_translation(monkeypatch)
    window._video_tab._show_file(str(video))
    run_video_job(window._video_tab)
    assert app.video_history.count() == 1 and app.history.count() == 0
    run_text_job(window._text_tab, text="Hello")
    assert app.video_history.count() == 1 and app.history.count() == 1
    assert app.video_history.path != app.history.path


def test_turning_one_history_off_leaves_the_other_on(env, tmp_path, video, pipelines, monkeypatch):
    app, window = env
    ready_models(tmp_path)
    window._video_tab._mode_row.set_selected(0)
    fake_translation(monkeypatch)
    set_config(history_enabled=False)
    window._video_tab._show_file(str(video))
    run_video_job(window._video_tab)
    run_text_job(window._text_tab, text="Hello")
    assert app.video_history.count() == 1 and app.history.count() == 0
    set_config(history_enabled=True, video_history_enabled=False)
    run_video_job(window._video_tab)
    run_text_job(window._text_tab, text="Again")
    assert app.video_history.count() == 1 and app.history.count() == 1


# --- The menu entry and the dialog ---

def test_the_video_history_opens_from_its_own_menu_action_and_only_once(env):
    app, window = env
    dialog = open_video_history(app, window)
    app.activate_action("video-history", None)
    pump(0.2)
    assert window._video_history_dialog is dialog and window._history_dialog is None


def test_the_two_histories_can_be_open_together(env):
    from linguvate.gui.history_dialog import HistoryDialog

    app, window = env
    videos = open_video_history(app, window)
    app.activate_action("history", None)
    pump(0.2)
    assert isinstance(window._history_dialog, HistoryDialog) and window._video_history_dialog is videos
    assert videos.get_title() == "Video History" and window._history_dialog.get_title() == "Text History"


def test_closing_it_lets_it_be_opened_again_fresh(env):
    app, window = env
    first = open_video_history(app, window)
    first.close()
    pump(0.3)
    assert window._video_history_dialog is None
    assert open_video_history(app, window) is not first


def test_an_empty_history_says_so(env):
    app, window = env
    dialog = open_video_history(app, window)
    assert shown_page(dialog) == "empty" and dialog._empty.get_title() == "No Video Jobs Yet"
    assert dialog._title.get_subtitle() == "" and not dialog._clear_button.get_sensitive()


def test_the_newest_job_is_on_top_and_the_title_counts_them(env):
    app, window = env
    fill(app, 3)
    dialog = open_video_history(app, window)
    assert titles_of(dialog) == ["lesson 2.mp4", "lesson 1.mp4", "lesson 0.mp4"]
    assert dialog._title.get_subtitle() == "3 jobs" and shown_page(dialog) == "list"


def test_a_row_names_what_was_covered_and_how(env):
    app, window = env
    app.video_history.add(
        "/courses/python", is_folder=True, files=12, mode="translate", source_language="Auto-detect",
        target_languages=["Arabic", "French"], now=LONG_AGO,
    )
    app.video_history.add(
        "/videos/talk.mp4", is_folder=False, files=1, mode="transcribe", source_language="English", now=LONG_AGO + 1,
    )
    app.video_history.add(
        "/videos/talk.en.vtt", is_folder=False, files=1, mode="translate", source_language="English",
        target_languages=["Spanish"], now=LONG_AGO + 2,
    )
    rows = rows_of(open_video_history(app, window))
    assert [(row.get_title(), row.get_subtitle()) for row in rows] == [
        ("talk.en.vtt", "Subtitle file · English → Spanish"),
        ("talk.mp4", "Video · Transcribed (English)"),
        ("python", "Folder, 12 files · Auto-detect → Arabic, French"),
    ]


def test_an_opened_row_shows_the_location_the_languages_and_the_output_folder(env):
    app, window = env
    app.video_history.add(
        "/videos/talk.mp4", is_folder=False, files=1, mode="translate", source_language="English",
        target_languages=["Arabic"], output_dir="/subs", seconds=125.0, now=LONG_AGO,
    )
    app.video_history.add(
        "/videos/other.mp4", is_folder=False, files=1, mode="translate", source_language="English",
        target_languages=["Arabic"], now=LONG_AGO + 1,
    )
    other, talk = [open_row(row) for row in rows_of(open_video_history(app, window))]
    texts = [w.get_label() for w in walk(talk) if isinstance(w, Gtk.Label)]
    assert "/videos/talk.mp4" in texts and "English → Arabic" in texts and "/subs" in texts
    assert any("2 min 5 s" in text for text in texts)
    assert "Next to each input file" in [w.get_label() for w in walk(other) if isinstance(w, Gtk.Label)]


def test_a_job_finishing_while_the_history_is_open_shows_up_at_once(env):
    app, window = env
    dialog = open_video_history(app, window)
    assert shown_page(dialog) == "empty"
    window._video_tab.emit("job-done", record("/videos/new.mp4"))
    pump(0.1)
    assert titles_of(dialog) == ["new.mp4"] and shown_page(dialog) == "list"
    assert dialog._title.get_subtitle() == "1 job"


def test_the_history_can_be_read_while_new_jobs_are_not_being_kept(env):
    app, window = env
    fill(app, 2)
    set_config(video_history_enabled=False)
    dialog = open_video_history(app, window)
    assert len(rows_of(dialog)) == 2 and dialog._banner.get_revealed()
    assert dialog._banner.get_title() == "Video history is turned off: new jobs are not being saved."
    assert dialog._banner.get_action_name() == "app.preferences"
    set_config(video_history_enabled=True)
    dialog.refresh()
    assert not dialog._banner.get_revealed()


# --- Paging and search ---

def test_long_histories_are_shown_a_page_at_a_time(env):
    app, window = env
    fill(app, PAGE_SIZE + 5)
    dialog = open_video_history(app, window)
    assert len(rows_of(dialog)) == PAGE_SIZE and dialog._more.get_visible()
    dialog._more.emit("clicked")
    assert len(rows_of(dialog)) == PAGE_SIZE + 5 and not dialog._more.get_visible()
    assert dialog._title.get_subtitle() == f"{PAGE_SIZE + 5} jobs"


def test_searching_narrows_the_list_and_the_title_says_how_many_match(env):
    app, window = env
    fill(app, 2, target="Arabic")
    fill(app, 1, start=10, target="French")
    dialog = open_video_history(app, window)
    search(dialog, "french")
    assert titles_of(dialog) == ["lesson 10.mp4"] and dialog._title.get_subtitle() == "1 of 3 jobs"
    search(dialog, "")
    assert len(rows_of(dialog)) == 3 and dialog._title.get_subtitle() == "3 jobs"


def test_a_search_with_no_match_says_so(env):
    app, window = env
    fill(app, 2)
    dialog = open_video_history(app, window)
    search(dialog, "zebra")
    assert shown_page(dialog) == "no-match" and "zebra" in dialog._no_match.get_description()
    assert dialog._title.get_subtitle() == "0 of 2 jobs"


# --- Copy, delete, use again ---

def test_copy_path_puts_the_location_on_the_clipboard(env):
    app, window = env
    fill(app, 1)
    dialog = open_video_history(app, window)
    toasts = capture_toasts(dialog._toasts)
    row = open_row(rows_of(dialog)[0])
    button(row, "Copy Path").emit("clicked")
    assert clipboard_text(dialog) == "/videos/lesson 0.mp4"
    assert [toast_text(toast) for toast in toasts] == ["Copied to clipboard."]


def test_deleting_a_job_removes_it_and_can_be_undone(env):
    app, window = env
    fill(app, 3)
    dialog = open_video_history(app, window)
    toasts = capture_toasts(dialog._toasts)
    row = open_row(rows_of(dialog)[1])
    button(row, tooltip="Delete").emit("clicked")
    assert titles_of(dialog) == ["lesson 2.mp4", "lesson 0.mp4"] and app.video_history.count() == 2
    assert dialog._title.get_subtitle() == "2 jobs"
    undo = toasts[-1]
    assert toast_text(undo) == "Job deleted" and undo.get_button_label() == "Undo"
    undo.emit("button-clicked")
    pump(0.1)
    assert titles_of(dialog) == ["lesson 2.mp4", "lesson 1.mp4", "lesson 0.mp4"]


def test_deleting_the_last_job_shows_the_empty_page(env):
    app, window = env
    fill(app, 1)
    dialog = open_video_history(app, window)
    button(open_row(rows_of(dialog)[0]), tooltip="Delete").emit("clicked")
    assert shown_page(dialog) == "empty" and not dialog._clear_button.get_sensitive()


def test_clearing_asks_first_and_keeps_the_text_history(env):
    app, window = env
    fill(app, 3)
    app.history.add("English", "Spanish", "Hello", "Hola")
    dialog = open_video_history(app, window)
    dialog._clear_button.emit("clicked")
    pump(0.2)
    alert = window.get_visible_dialog()
    assert isinstance(alert, Adw.AlertDialog) and "All 3 saved jobs" in alert.get_body()
    assert "subtitle files are not touched" in alert.get_body()
    alert.emit("response", "cancel")
    pump(0.2)
    assert app.video_history.count() == 3

    dialog._clear_button.emit("clicked")
    pump(0.2)
    window.get_visible_dialog().emit("response", "confirm")
    pump(0.2)
    assert app.video_history.count() == 0 and app.history.count() == 1 and shown_page(dialog) == "empty"


def test_use_again_puts_the_job_back_in_the_video_tab_and_closes_the_history(env, tmp_path, video):
    app, window = env
    out = tmp_path / "out"
    out.mkdir()
    app.video_history.add(
        str(video), is_folder=False, files=1, mode="translate", source_language="English",
        target_languages=["Arabic", "French"], output_dir=str(out), now=LONG_AGO,
    )
    window._view_stack.set_visible_child_name("text")
    dialog = open_video_history(app, window)
    button(open_row(rows_of(dialog)[0]), "Use Again").emit("clicked")
    pump(0.3)
    tab = window._video_tab
    assert window._view_stack.get_visible_child_name() == "video"
    assert tab._selected_path == str(video) and not tab._batch
    assert tab._mode_row.get_selected() == 1 and tab._source_picker.get_selected() == "English"
    assert tab._target_picker.get_selected() == ["Arabic", "French"] and tab._output_dir_path == str(out)
    assert window._video_history_dialog is None


def test_use_again_on_a_folder_and_without_an_output_folder(env, tmp_path):
    app, window = env
    course = tmp_path / "course"
    course.mkdir()
    tab = window._video_tab
    tab._show_output_dir(str(tmp_path))
    app.video_history.add(str(course), is_folder=True, files=4, mode="transcribe", source_language="Auto-detect")
    dialog = open_video_history(app, window)
    button(open_row(rows_of(dialog)[0]), "Use Again").emit("clicked")
    pump(0.3)
    assert tab._selected_path == str(course) and tab._batch
    assert tab._mode_row.get_selected() == 0 and tab._output_dir_path is None


def test_use_again_says_so_when_what_was_covered_is_gone(env, tmp_path):
    app, window = env
    app.video_history.add(
        str(tmp_path / "gone.mp4"), is_folder=False, files=1, mode="transcribe", source_language="English",
    )
    heard = []
    window._video_tab.connect("toast-requested", lambda _tab, message: heard.append(message))
    dialog = open_video_history(app, window)
    button(open_row(rows_of(dialog)[0]), "Use Again").emit("clicked")
    pump(0.2)
    assert heard == ["“gone.mp4” is not there any more."]
    assert window._video_history_dialog is dialog and window._video_tab._selected_path is None


def test_use_again_is_refused_while_a_job_runs(env, video):
    app, window = env
    app.video_history.add(str(video), is_folder=False, files=1, mode="transcribe", source_language="English")
    heard = []
    window._video_tab.connect("toast-requested", lambda _tab, message: heard.append(message))
    window._video_tab.is_busy = True
    dialog = open_video_history(app, window)
    button(open_row(rows_of(dialog)[0]), "Use Again").emit("clicked")
    pump(0.2)
    window._video_tab.is_busy = False
    assert heard == ["Wait for the current video job to finish first."]
    assert window._video_tab._selected_path is None and window._video_history_dialog is dialog


# --- Preferences ---

def test_preferences_has_the_video_history_settings_with_the_defaults(env):
    app, window = env
    prefs = open_preferences(app, window)
    assert prefs._video_history_row.get_title() == "Save video history" and prefs._video_history_row.get_active()
    assert prefs._saved_jobs_row.get_subtitle() == "Nothing saved yet"
    assert not prefs._clear_video_history_button.get_sensitive()


def test_the_video_history_switch_is_saved_and_does_not_touch_the_text_history_switch(env):
    app, window = env
    prefs = open_preferences(app, window)
    prefs._video_history_row.set_active(False)
    saved = AppConfig.load()
    assert saved.video_history_enabled is False and saved.history_enabled is True
    prefs._video_history_row.set_active(True)
    assert AppConfig.load().video_history_enabled is True


def test_preferences_counts_the_saved_jobs_and_keeps_up_with_a_job_that_finishes(env):
    app, window = env
    fill(app, 4)
    prefs = open_preferences(app, window)
    assert prefs._saved_jobs_row.get_subtitle() == "4 saved on this computer"
    assert prefs._clear_video_history_button.get_sensitive()
    window._video_tab.emit("job-done", record("/videos/one more.mp4"))
    pump(0.1)
    assert prefs._saved_jobs_row.get_subtitle() == "5 saved on this computer"


def test_clearing_from_preferences_asks_first_and_leaves_the_text_history(env):
    app, window = env
    fill(app, 4)
    app.history.add("English", "Spanish", "Hello", "Hola")
    prefs = open_preferences(app, window)
    toasts = capture_toasts(prefs)
    prefs._clear_video_history_button.emit("clicked")
    pump(0.2)
    alert = window.get_visible_dialog()
    assert isinstance(alert, Adw.AlertDialog) and "All 4 saved jobs" in alert.get_body()
    alert.emit("response", "cancel")
    pump(0.2)
    assert app.video_history.count() == 4

    prefs._clear_video_history_button.emit("clicked")
    pump(0.2)
    window.get_visible_dialog().emit("response", "confirm")
    pump(0.2)
    assert app.video_history.count() == 0 and app.history.count() == 1
    assert prefs._saved_jobs_row.get_subtitle() == "Nothing saved yet"
    assert [toast_text(toast) for toast in toasts] == ["Video history cleared"]


def test_preferences_opened_without_a_video_history_has_the_switch_but_no_saved_row(env):
    from linguvate.gui.preferences import PreferencesDialog

    app, window = env
    prefs = PreferencesDialog()
    assert prefs._video_history_row.get_active() and not hasattr(prefs, "_saved_jobs_row")
    prefs.refresh_video_history()
