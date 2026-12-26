# SPDX-FileCopyrightText: 2026 AbuKaram01
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The product name and tagline are the same everywhere a person can read them.

``PRODUCT_NAME`` and ``TAGLINE`` in ``linguvate/__init__.py`` are the source. The files that cannot import them carry a
copy; if you change the tagline, these tests tell you which copy you forgot.
"""

import re
import tomllib

from packaging_support import APP_ID, ROOT, WINDOWS

import linguvate


def test_the_name_and_the_tagline_are_what_the_product_is_called():
    assert linguvate.PRODUCT_NAME == "Linguvate"
    assert linguvate.TAGLINE == "Every Course. Your Language."


def test_the_application_id_is_built_from_the_product_name():
    assert linguvate.APP_ID == APP_ID == f"io.github.AbuKaram01.{linguvate.PRODUCT_NAME}"


def test_the_readme_opens_with_the_name_and_the_tagline():
    lines = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
    assert lines[0] == f"# {linguvate.PRODUCT_NAME}"
    assert lines[2] == f"*{linguvate.TAGLINE}*"


def test_the_windows_installer_shows_the_name_and_the_tagline():
    script = (WINDOWS / "linguvate.iss").read_text(encoding="utf-8")
    assert f'#define AppName "{linguvate.PRODUCT_NAME}"' in script
    assert f"AppComments={linguvate.TAGLINE}\n" in script


def test_the_desktop_entry_carries_the_product_name():
    entry = (ROOT / "data" / f"{APP_ID}.desktop").read_text(encoding="utf-8")
    assert f"\nName={linguvate.PRODUCT_NAME}\n" in entry
    assert f"\nIcon={APP_ID}\n" in entry
    assert (ROOT / "data" / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg").is_file()


def test_the_package_metadata_uses_the_product_name():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["name"] == linguvate.PRODUCT_NAME
    assert project["scripts"] == {"linguvate-gui": "linguvate.gui.application:main"}


def test_the_version_in_the_package_and_the_installer_script_agree():
    script = (WINDOWS / "linguvate.iss").read_text(encoding="utf-8")
    assert re.search(rf'#define AppVersion "{re.escape(linguvate.__version__)}"', script)
