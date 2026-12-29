from __future__ import annotations

import stat
from datetime import date, timedelta

import pytest
from _core_helpers import FakePublisher, install_fake_registry, make_home, media_file
from pydantic import ValidationError

from postpilot import config, queue
from postpilot.briefs.brief import Brief, BriefError, create_brief, list_briefs, load_brief, save_brief
from postpilot.design import brand as brand_mod
from postpilot.models import Platform, PostDraft
from postpilot.rights.ledger import RightsError, RightsLedger, check_rights, record


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = make_home(tmp_path, monkeypatch)
    monkeypatch.setattr(queue, "_probe", lambda draft: None)
    yield h
    config.get_settings.cache_clear()


@pytest.fixture
def pubs(monkeypatch):
    p = {plat: FakePublisher(plat) for plat in Platform}
    install_fake_registry(monkeypatch, p)
    return p


# ---------------------------------------------------------------- config


def test_brand_kit_table_parsed(home):
    (home / "config.toml").write_text(
        'brand_name = "Craftech 360"\n[brand_kit]\naccent = "#00A3FF"\nbanned_words = ["cheap"]\n'
        'competitors = ["@rivalco"]\nmax_emojis = 2\n'
    )
    s = config.reload_settings()
    assert s.brand_kit is not None
    assert s.brand_kit.accent == "#00A3FF"
    assert s.brand_kit.banned_words == ["cheap"] and s.brand_kit.require_full_name is True


def test_brand_kit_unknown_key_refused(home):
    (home / "config.toml").write_text('[brand_kit]\nacent = "#00A3FF"\n')
    with pytest.raises(config.ConfigError, match="acent"):
        config.reload_settings()


def test_top_level_unknown_key_still_refused(home):
    (home / "config.toml").write_text("auto_publish = true\n")
    with pytest.raises(config.ConfigError, match="auto_publish"):
        config.reload_settings()
    with pytest.raises(ValidationError):
        config.Settings(brand_kits={})


def test_brand_kit_roundtrips_to_toml(home):
    s = config.Settings(brand_kit={"name": "Craftech 360", "banned_words": ["cheap"]})
    again = config.Settings.model_validate(config.tomllib.loads(s.to_toml()))
    assert again.brand_kit == s.brand_kit


def test_load_brand_kit_merges_toml_and_settings(home, monkeypatch):
    (home / "brand.toml").write_text('accent = "#123456"\nheading_font = "Poppins"\n')
    settings = config.Settings(brand_name="Craftech 360", brand_kit={"accent": "#ABCDEF"})
    monkeypatch.setattr(brand_mod, "_settings", lambda: settings)
    kit = brand_mod.load_brand_kit()
    assert kit.accent == "#ABCDEF"  # config table wins
    assert kit.heading_font == "Poppins"  # brand.toml still used
    assert kit.name == "Craftech 360"


# ---------------------------------------------------------------- rights


def test_rights_record_and_check(home):
    ledger = RightsLedger()
    rec = ledger.record(
        "music/track.mp3",
        "Artlist subscription",
        kind="music",
        source_url="https://artlist.io/x",
        platforms=["youtube", "instagram"],
        expires=date.today() + timedelta(days=10),
    )
    assert rec.id.startswith("r-") and len(rec.id) == 10
    assert ledger.get(rec.id).licence == "Artlist subscription"
    assert ledger.check([rec.id], Platform.YOUTUBE) == []
    assert "covers youtube, instagram, not x" in ledger.check([rec.id], Platform.X)[0]
    assert "not in the ledger" in ledger.check(["r-deadbeef"], None)[0]
    mode = stat.S_IMODE((home / "rights.json").stat().st_mode)
    assert mode == 0o600


def test_rights_expired_revoked_noncommercial(home):
    ledger = RightsLedger()
    old = ledger.record("clip.mp4", "stock", expires=date.today() - timedelta(days=1))
    nc = ledger.record("font.otf", "CC BY-NC", kind="font", commercial_use=False)
    assert "expired" in ledger.check([old.id])[0]
    assert "commercial" in ledger.check([nc.id])[0]
    ledger.revoke(nc.id, notes="licence ended")
    assert any("revoked" in p for p in ledger.check([nc.id]))
    with pytest.raises(RightsError):
        ledger.revoke("r-00000000")
    with pytest.raises(RightsError):
        ledger.get("r-00000000")
    audit = ledger.audit(within_days=30)
    assert [r.id for r in audit["expired"]] == [old.id]
    assert [r.id for r in audit["revoked"]] == [nc.id]


def test_rights_validation(home):
    with pytest.raises(ValidationError):
        record("x", "  ")
    with pytest.raises(ValidationError):
        record("x", "CC0", source_url="javascript:alert(1)")
    assert check_rights([], Platform.X) == []


def test_publish_refuses_missing_or_expired_rights(home, pubs):
    video = media_file(home)
    old = RightsLedger().record("clip.mp4", "stock", expires=date.today() - timedelta(days=1))
    item = queue.submit(PostDraft(platform=Platform.X, text="hello", media_path=video, rights_ids=[old.id]))
    queue.approve(item.id, "Asha", override_reason="checking the publish gate")
    with pytest.raises(queue.QueueError, match="expired"):
        queue.publish(item.id)
    assert queue.get(item.id).status is queue.Status.FAILED
    assert pubs[Platform.X].published == []

    missing = queue.submit(PostDraft(platform=Platform.X, text="hi", rights_ids=["r-12345678"]))
    queue.approve(missing.id, "Asha", override_reason="testing")
    with pytest.raises(queue.QueueError, match="not in the ledger"):
        queue.publish(missing.id)


def test_publish_with_valid_rights(home, pubs):
    rec = RightsLedger().record("track.mp3", "own", kind="music")
    item = queue.submit(PostDraft(platform=Platform.X, text="hello", rights_ids=[rec.id]))
    queue.approve(item.id, "Asha")
    assert queue.publish(item.id).status is queue.Status.PUBLISHED


# ---------------------------------------------------------------- briefs


def test_brief_create_load_list(home):
    b = create_brief(
        "Get 20 enquiries for the kinetic wall",
        audience="Event agencies",
        platform=Platform.LINKEDIN,
        format="document_carousel",
        deliverables=["8 slides"],
        deadline=date(2027, 1, 10),
        references=["https://example.com/ref"],
    )
    assert (home / "briefs" / f"{b.id}.json").is_file()
    loaded = load_brief(b.id)
    assert loaded == b
    assert [x.id for x in list_briefs()] == [b.id]
    md = loaded.to_markdown()
    assert "Event agencies" in md and "8 slides" in md and "2027-01-10" in md


def test_brief_ids_cannot_escape(home):
    with pytest.raises(BriefError):
        load_brief("../config")
    with pytest.raises(BriefError):
        load_brief("b-00000000")
    with pytest.raises(ValidationError):
        Brief(id="../../x", objective="x")
    with pytest.raises(ValidationError):
        Brief(objective="   ")


def test_list_briefs_skips_bad_files(home):
    save_brief(Brief(objective="one"))
    (home / "briefs" / "b-zzzzzzzz.json").write_text("{not json")
    assert len(list_briefs()) == 1
