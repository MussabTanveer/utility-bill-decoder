"""The theme file used locally (source/) and on Streamlit Community Cloud (repo root) must be the same."""

import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SOURCE_CONFIG = REPO / "source" / ".streamlit" / "config.toml"
ROOT_CONFIG = REPO / ".streamlit" / "config.toml"


def test_root_config_matches_source_config():
    assert ROOT_CONFIG.exists(), "repo-root .streamlit/config.toml is missing"
    assert ROOT_CONFIG.read_bytes() == SOURCE_CONFIG.read_bytes()


def test_theme_defines_light_and_dark_and_keeps_theme_menu():
    config = tomllib.loads(SOURCE_CONFIG.read_text())
    assert config["client"]["toolbarMode"] == "viewer"  # theme picker kept, developer options (Deploy) hidden
    for mode in ("light", "dark"):
        theme = config["theme"][mode]
        assert {"primaryColor", "backgroundColor", "secondaryBackgroundColor", "textColor"} <= theme.keys()
    assert config["theme"]["font"].startswith("Noto Sans:")
