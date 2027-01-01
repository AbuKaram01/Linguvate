# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Forgetting the last choices (Preferences → Remembered Choices), driven through the real interface."""

# Fixtures are imported so that pytest finds them by name; used as arguments, they look unused (F401) and
# redefined (F811) to ruff.
# ruff: noqa: F401, F811

import pytest
from gui_support import Adw, Gtk, capture_toasts, downloader, env, open_preferences, pump, toast_text, walk

from linguvate.core.ui_state import StateStore, UiState
from linguvate.gui.window import MainWindow


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "courses" / "lecture.mp4"
    path.parent.mkdir()
    path.write_bytes(b"x")
    return path


def make_choices(window, tmp_path, video):
    """Choose something on every part of both tabs."""
    tab = window._video_tab
    out = tmp_path / "subs"
    out.mkdir()
    tab._mode_row.set_selected(0)
    tab._source_picker.set_selected("English")
    tab._target_picker.set_selected(["Arabic", "French"])
    tab._show_file(str(video))
    tab._show_output_dir(str(out))
    text = window._text_tab
    text._source_picker.set_selected("French")
    text._target_picker.set_selected("Italian")
    text._image_dir = str(tmp_path)
    text._input_buffer.set_text("Hello")
    text._output_buffer.set_text("Ciao")
    window._view_stack.set_visible_child_name("text")


def press_forget(prefs, window, answer):
    prefs._forget_choices_button.emit("clicked")
    pump(0.2)
    alert = window.get_visible_dialog()
    assert isinstance(alert, Adw.AlertDialog)
    alert.emit("response", answer)
    pump(0.2)
    return alert


def test_preferences_has_a_row_that_forgets_the_last_choices(env):
    app, window = env
    prefs = open_preferences(app, window)
    assert prefs._forget_choices_row.get_title() == "Forget last choices"
    assert prefs._forget_choices_button.get_label() == "Forget…"
    titles = [w.get_title() for w in walk(prefs) if isinstance(w, Adw.PreferencesGroup)]
    assert "Remembered Choices" in titles


def test_it_asks_first_and_cancelling_changes_nothing(env, tmp_path, video):
    app, window = env
    make_choices(window, tmp_path, video)
    prefs = open_preferences(app, window)
    alert = press_forget(prefs, window, "cancel")
    assert alert.get_heading() == "Forget the last choices?"
    assert "text in the Text tab are not touched" in alert.get_body()
    assert window._video_tab._selected_path == str(video) and window._video_tab._mode_row.get_selected() == 0
    assert window._text_tab._target_picker.get_selected() == "Italian"


def test_the_video_tab_goes_back_to_its_defaults(env, tmp_path, video):
    app, window = env
    tab = window._video_tab
    default_targets = tab._target_picker.get_selected()
    make_choices(window, tmp_path, video)
    prefs = open_preferences(app, window)
    toasts = capture_toasts(prefs)
    press_forget(prefs, window, "confirm")
    assert tab._selected_path is None and not tab._batch and tab._start_box.get_visible()
    assert not tab._options_group.get_visible()
    assert tab._mode_row.get_selected() == 1 and tab._target_row.get_visible()
    assert tab._source_picker.get_selected() == "Auto-detect"
    assert tab._target_picker.get_selected() == default_targets
    assert tab._output_dir_path is None and not tab._output_dir_clear_button.get_visible()
    assert tab._input_dir == ""
    assert [toast_text(toast) for toast in toasts] == ["Last choices forgotten"]


def test_the_text_tab_goes_back_to_its_default_languages_but_keeps_its_text(env, tmp_path, video):
    app, window = env
    text = window._text_tab
    defaults = (text._source_picker.get_selected(), text._target_picker.get_selected())
    make_choices(window, tmp_path, video)
    prefs = open_preferences(app, window)
    press_forget(prefs, window, "confirm")
    assert (text._source_picker.get_selected(), text._target_picker.get_selected()) == defaults
    assert text._image_dir == ""
    assert text._get_buffer_text(text._input_buffer) == "Hello"
    assert text._get_buffer_text(text._output_buffer) == "Ciao"


def test_the_first_tab_is_shown_again(env, tmp_path, video):
    app, window = env
    make_choices(window, tmp_path, video)
    assert window._view_stack.get_visible_child_name() == "text"
    prefs = open_preferences(app, window)
    press_forget(prefs, window, "confirm")
    assert window._view_stack.get_visible_child_name() == UiState().tab


def test_what_is_saved_on_disk_is_forgotten_too(env, tmp_path, video):
    app, window = env
    make_choices(window, tmp_path, video)
    window.save_state()
    assert StateStore(app.state_store.path).load().video.input_path == str(video)
    prefs = open_preferences(app, window)
    press_forget(prefs, window, "confirm")
    saved = StateStore(app.state_store.path).load()
    assert saved.video.input_path == "" and saved.video.output_dir == "" and saved.video.target_languages == []
    assert saved.video.mode == "translate" and saved.tab == "video"
    assert saved.text.image_dir == "" and saved.text.input_text == "Hello"


def test_the_next_launch_opens_with_the_defaults(env, tmp_path, video):
    app, window = env
    make_choices(window, tmp_path, video)
    prefs = open_preferences(app, window)
    press_forget(prefs, window, "confirm")
    prefs.force_close()
    window.close()
    pump(0.1)
    window.destroy()
    pump(0.1)
    fresh = MainWindow(application=app)
    fresh.present()
    pump(0.1)
    tab = fresh._video_tab
    assert tab._selected_path is None and tab._mode_row.get_selected() == 1
    assert tab._source_picker.get_selected() == "Auto-detect" and tab._output_dir_path is None
    assert fresh._view_stack.get_visible_child_name() == "video"


def test_choices_made_after_forgetting_are_remembered_again(env, tmp_path, video):
    app, window = env
    make_choices(window, tmp_path, video)
    prefs = open_preferences(app, window)
    press_forget(prefs, window, "confirm")
    window._video_tab._mode_row.set_selected(0)
    window.save_state()
    assert StateStore(app.state_store.path).load().video.mode == "transcribe"


def test_nothing_is_forgotten_while_a_video_job_runs(env, tmp_path, video):
    app, window = env
    make_choices(window, tmp_path, video)
    window._video_tab.is_busy = True
    prefs = open_preferences(app, window)
    toasts = capture_toasts(prefs)
    prefs._forget_choices_button.emit("clicked")
    pump(0.2)
    window._video_tab.is_busy = False
    assert not isinstance(window.get_visible_dialog(), Adw.AlertDialog)
    assert [toast_text(toast) for toast in toasts] == ["Can’t forget the last choices while a job is running."]
    assert window._video_tab._selected_path == str(video)


def test_nothing_is_forgotten_while_a_text_job_runs(env, tmp_path, video):
    app, window = env
    make_choices(window, tmp_path, video)
    window._text_tab.is_busy = True
    assert window.reset_remembered_choices() is False
    window._text_tab.is_busy = False
    assert window._video_tab._selected_path == str(video)
    assert window._text_tab._target_picker.get_selected() == "Italian"


def test_the_window_can_be_reset_without_preferences(env, tmp_path, video):
    app, window = env
    make_choices(window, tmp_path, video)
    assert window.reset_remembered_choices() is True
    assert window._video_tab._selected_path is None


def test_the_window_size_and_the_settings_are_not_forgotten(env, tmp_path, video):
    from linguvate.config import AppConfig

    app, window = env
    AppConfig(cpu_threads=7, welcome_done=True, history_enabled=False).save()
    window.set_default_size(910, 650)
    make_choices(window, tmp_path, video)
    window.reset_remembered_choices()
    saved = StateStore(app.state_store.path).load().window
    assert (saved.width, saved.height) == (910, 650)
    config = AppConfig.load()
    assert config.cpu_threads == 7 and config.welcome_done and config.history_enabled is False
