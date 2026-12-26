# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The (i) button of every model says what the model is and when to choose it."""

# Fixtures are imported so that pytest finds them by name; used as arguments, they look unused (F401) and
# redefined (F811) to ruff.
# ruff: noqa: F401, F811

import pytest
from gui_support import Gtk, downloader, env, open_preferences, rows_of, walk

from linguvate.core.catalog import LLMS, WHISPERS, all_options
from linguvate.gui.formatting import size_label
from linguvate.gui.model_downloads import ModelRow, info_button, model_info

EVERY_OPTION = [pytest.param(option, id=option.key) for option in all_options()]


def labels_of(widget) -> list[str]:
    return [w.get_label() for w in walk(widget) if isinstance(w, Gtk.Label)]


@pytest.mark.parametrize("option", EVERY_OPTION)
def test_every_model_has_a_title_a_description_and_a_reason_to_choose_it(option):
    info = model_info(option)
    assert info.title and len(info.what) > 40 and len(info.when) > 40
    assert "{" not in info.what + info.when + info.title          # no placeholder was left unfilled


@pytest.mark.parametrize("option", EVERY_OPTION)
def test_the_size_in_the_description_is_the_size_in_the_catalog(option):
    assert size_label(option.approx_bytes) in model_info(option).what


@pytest.mark.parametrize("option", EVERY_OPTION)
def test_a_recommended_model_says_so_in_its_description(option):
    text = (model_info(option).what + model_info(option).when).lower()
    assert ("recommended" in text) == option.recommended or option.quant == "Q6_K_XL"   # Q6 names the one to prefer


def test_the_two_speech_models_are_told_apart_by_speed_and_by_accuracy():
    turbo, large = (model_info(option) for option in WHISPERS)
    assert "faster" in turbo.what and "start with" in turbo.when
    assert "most accurate" in large.what and "accuracy matters more than time" in large.when


def test_the_translation_models_say_which_family_and_which_build_they_are():
    seen = {}
    for option in LLMS:
        info = model_info(option)
        assert option.family in info.when and option.quant in info.when and option.quant in info.what
        seen[(option.family, option.quant)] = info
    assert len(seen) == 6 and len({info.what for info in seen.values()}) == 6      # no two say the same thing


def test_the_larger_family_and_the_larger_build_say_what_they_cost():
    e2b = model_info(next(o for o in LLMS if o.family == "E2B" and o.quant == "Q4_K_XL"))
    e4b = model_info(next(o for o in LLMS if o.family == "E4B" and o.quant == "Q4_K_XL"))
    q8 = model_info(next(o for o in LLMS if o.quant == "Q8_K_XL"))
    assert "less memory" in e2b.what and "more memory" in e4b.what
    assert "largest file" in q8.what


def test_the_button_is_a_circled_i_that_opens_a_popover_with_the_whole_text():
    info = model_info(WHISPERS[0])
    button = info_button(info)
    assert isinstance(button, Gtk.MenuButton) and button.get_icon_name() == "help-about-symbolic"
    assert button.get_tooltip_text() == "About this model"
    texts = labels_of(button.get_popover())
    assert texts == [info.title, info.what, "When to choose it", info.when]


def test_the_button_stands_before_the_recommended_label_and_the_download_button(env):
    rows = rows_of(open_preferences(*env))
    assert len(rows) == 8
    for key, row in rows.items():
        assert isinstance(row, ModelRow)
        buttons = [w for w in walk(row) if isinstance(w, Gtk.MenuButton) and w.get_icon_name() == "help-about-symbolic"]
        assert len(buttons) == 1, key
        order = [type(w).__name__ for w in walk(row) if isinstance(w, (Gtk.MenuButton, Gtk.Button))
                 and (w is buttons[0] or w.get_label() in ("Download",))]
        assert order == ["MenuButton", "Button"], key
