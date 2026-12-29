from pathlib import Path

import pytest
from pydantic import ValidationError

import postpilot.config as config
from postpilot.design import brand as brand_mod
from postpilot.design.brand import BrandKit, contrast_ratio, load_brand_kit, passes_aa, readable_on


@pytest.fixture
def home(tmp_path, monkeypatch):
    settings = config.Settings(allowed_media_dirs=[tmp_path], brand_name="Craftech 360")
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setenv("POSTPILOT_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    return tmp_path / "home"


def test_contrast_extremes():
    assert contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21.0, rel=1e-3)
    assert contrast_ratio("#777", "#777") == pytest.approx(1.0)


def test_aa_thresholds():
    assert passes_aa("#767676", "#FFFFFF")  # 4.54:1, the classic AA grey
    assert not passes_aa("#999999", "#FFFFFF")
    assert passes_aa("#999999", "#FFFFFF", large=False) is False
    assert passes_aa("#949494", "#FFFFFF", large=True)


def test_readable_on_falls_back():
    assert readable_on("#FFFFFF", "#FFFF00") == "#111111"
    assert readable_on("#000000", "#222222") == "#FFFFFF"
    assert readable_on("#0E0E10", "#F5F5F5") == "#F5F5F5"


def test_brandkit_validation():
    kit = BrandKit(primary="#abc")
    assert kit.primary == "#AABBCC"
    with pytest.raises(ValidationError):
        BrandKit(accent="red")
    with pytest.raises(ValidationError):
        BrandKit(heading_font='Inter"; } body { x')
    assert BrandKit(heading_font="Inter", body_font="Inter").fonts == ["Inter"]


def test_load_brand_kit_defaults_use_brand_name(home):
    kit = load_brand_kit()
    assert kit.name == "Craftech 360"


def test_load_brand_kit_from_toml(home):
    (home / "brand.toml").write_text('accent = "#00A3FF"\nheading_font = "Poppins"\nhandle = "@c360"\n')
    kit = load_brand_kit()
    assert kit.accent == "#00A3FF" and kit.heading_font == "Poppins" and kit.handle == "@c360"


def test_load_brand_kit_from_settings_attr(home, monkeypatch):
    class S:
        brand_name = "X"
        brand_kit = {"accent": "#123456", "logo_path": "~/logo.png"}

    monkeypatch.setattr(brand_mod, "_settings", lambda: S())
    kit = load_brand_kit()
    assert kit.accent == "#123456"
    assert kit.logo_path == Path("~/logo.png").expanduser()


def test_brand_toml_first_then_config_table_overrides(home, monkeypatch):
    (home / "brand.toml").write_text(
        '[brand_kit]\nname = "Craftech 360"\naccent = "#00A3FF"\nprimary = "#101010"\nhandle = "@file"\n'
    )

    class S:
        brand_name = "Craftech 360"
        brand_kit = {"accent": "#FF5500", "handle": "", "primary": None}

    monkeypatch.setattr(brand_mod, "_settings", lambda: S())
    kit = load_brand_kit()
    assert kit.accent == "#FF5500"  # set in config.toml: wins
    assert kit.primary == "#101010" and kit.handle == "@file"  # unset there: brand.toml stays


def test_example_brand_toml_is_read_as_is(home):
    example = Path(__file__).resolve().parents[1] / "brand-kit.example" / "brand.toml"
    (home / "brand.toml").write_text(example.read_text())
    kit = load_brand_kit()
    assert kit.name == "Your Brand" and kit.handle == "@yourbrand"
