# ruff: noqa: S105, S106 - fake credentials
import sys
import types

import httpx
import pytest
import respx
from music_helpers import use_media

import postpilot
from postpilot.models import Platform
from postpilot.music import sources
from postpilot.music.sources import (
    MusicLibrary,
    MusicSourceError,
    OpenverseClient,
    Track,
    download_track,
    track_from_openverse,
)
from postpilot.rights.ledger import RightsLedger

API = "https://api.openverse.org/v1/audio/"


def ov_item(i, licence, **extra):
    item = {
        "id": f"id-{i}",
        "title": f"Track {i}",
        "creator": "Artist",
        "license": licence,
        "license_version": "4.0",
        "license_url": f"https://creativecommons.org/licenses/{licence}/4.0/",
        "foreign_landing_url": f"https://www.jamendo.com/track/{i}",
        "url": f"https://prod-1.storage.jamendo.com/{i}.mp3",
        "attribution": f'"Track {i}" by Artist is licensed under CC {licence.upper()} 4.0.',
        "duration": 95000,
        "genres": ["electronic"],
        "tags": [{"name": "cinematic"}, {"name": "uplifting"}],
        "source": "jamendo",
        "provider": "jamendo",
    }
    item.update(extra)
    return item


@pytest.fixture
def media(tmp_path, monkeypatch):
    return use_media(tmp_path, monkeypatch)


@pytest.fixture
def no_secrets(monkeypatch):
    mod = types.ModuleType("postpilot.secrets")
    mod.get_secret = lambda ns, key, default=None: None
    monkeypatch.setitem(sys.modules, "postpilot.secrets", mod)
    monkeypatch.setattr(postpilot, "secrets", mod, raising=False)


def client():
    return OpenverseClient(client=httpx.Client(), sleep=lambda s: None)


@respx.mock
def test_openverse_filters_nc_and_nd(no_secrets):
    route = respx.get(API).mock(return_value=httpx.Response(200, json={"results": [
        ov_item(1, "by"), ov_item(2, "by-nc"), ov_item(3, "by-nd"), ov_item(4, "cc0"),
        ov_item(5, "by-nc-sa"), ov_item(6, "by-sa"), ov_item(7, "pdm"), ov_item(8, "sampling+"),
        ov_item(9, "by-nc-nd"), ov_item(10, "by", url="http://insecure.example/x.mp3"),
    ]}))
    tracks = client().search_audio("cinematic uplifting")
    assert [t.licence for t in tracks] == ["by", "cc0", "by-sa", "pdm"]
    req = route.calls.last.request
    assert req.url.params["license_type"] == "commercial,modification"
    assert set(req.url.params["license"].split(",")) == {"cc0", "pdm", "by", "by-sa"}
    assert req.url.params["category"] == "music"
    assert "PostPilot360" in req.headers["user-agent"]
    assert "authorization" not in req.headers
    first = tracks[0]
    assert first.duration == 95.0 and first.attribution_required
    assert first.tags == ["cinematic", "uplifting"] and first.genre == ["electronic"]
    assert "Jamendo" in first.content_id_risk
    assert first.credit_line().startswith('Music: "Track 1" by Artist is licensed')
    assert "CC BY 4.0" in first.credit_line(short=True)


@respx.mock
def test_openverse_retries_short_wait_and_explains_long_throttle(no_secrets):
    waits = []
    respx.get(API).mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": "2"}),
        httpx.Response(200, json={"results": [ov_item(1, "cc0")]}),
    ])
    c = OpenverseClient(client=httpx.Client(), sleep=waits.append)
    assert len(c.search_audio("tech")) == 1
    assert waits == [2.0]

    respx.get(API).mock(return_value=httpx.Response(429, headers={"Retry-After": "72000"}))
    with pytest.raises(MusicSourceError, match="rate limit"):
        client().search_audio("tech")
    respx.get(API).mock(return_value=httpx.Response(503))
    with pytest.raises(MusicSourceError, match="unavailable"):
        client().search_audio("tech")


@respx.mock
def test_openverse_uses_stored_app_credentials(monkeypatch):
    mod = types.ModuleType("postpilot.secrets")
    store = {("openverse", "client_id"): "cid", ("openverse", "client_secret"): "very-secret-value"}
    mod.get_secret = lambda ns, key, default=None: store.get((ns, key))
    monkeypatch.setitem(sys.modules, "postpilot.secrets", mod)
    monkeypatch.setattr(postpilot, "secrets", mod, raising=False)
    token = respx.post("https://api.openverse.org/v1/auth_tokens/token/").mock(
        return_value=httpx.Response(200, json={"access_token": "tok123", "expires_in": 3600}))
    search = respx.get(API).mock(return_value=httpx.Response(200, json={"results": []}))
    client().search_audio("calm")
    assert b"grant_type=client_credentials" in token.calls.last.request.content
    assert search.calls.last.request.headers["authorization"] == "Bearer tok123"

    respx.post("https://api.openverse.org/v1/auth_tokens/token/").mock(return_value=httpx.Response(401))
    with pytest.raises(MusicSourceError) as exc:
        client().search_audio("calm")
    assert "very-secret-value" not in str(exc.value)


def test_track_from_openverse_rejects_unsafe():
    assert track_from_openverse(ov_item(1, "by-nc")) is None
    assert track_from_openverse(ov_item(1, "BY_ND")) is None
    assert track_from_openverse(ov_item(1, "cc0")).licence == "cc0"
    with pytest.raises(MusicSourceError):
        client().search_audio("   ")


@respx.mock
def test_download_is_capped_and_stays_in_allowed_folder(media, tmp_path_factory):
    track = track_from_openverse(ov_item(1, "by"))
    respx.get(track.audio_url).mock(return_value=httpx.Response(200, content=b"ID3" + b"\0" * 100))
    path = download_track(track, media / "music", client=httpx.Client())
    assert path.parent == media / "music" and path.suffix == ".mp3" and path.stat().st_size == 103

    respx.get(track.audio_url).mock(return_value=httpx.Response(200, content=b"x" * 5000))
    with pytest.raises(MusicSourceError, match="larger"):
        download_track(track, media / "music2", max_bytes=1000, client=httpx.Client())
    assert not list((media / "music2").glob("*.mp3"))
    with pytest.raises(PermissionError):
        download_track(track, tmp_path_factory.mktemp("elsewhere"), client=httpx.Client())
    bad = track.model_copy(update={"licence": "by-nc"})
    with pytest.raises(MusicSourceError):
        download_track(bad, media / "music", client=httpx.Client())


def write_track(folder, name, sidecar: str | None):
    folder.mkdir(parents=True, exist_ok=True)
    audio = folder / f"{name}.mp3"
    audio.write_bytes(b"fake mp3 " + name.encode())
    if sidecar is not None:
        (folder / f"{name}.licence.toml").write_text(sidecar, encoding="utf-8")
    return audio


def test_local_import_writes_ledger_entries(media):
    lib = media / "library"
    write_track(lib, "pixabay_bright", """
title = "Bright Horizons"
artist = "Someone"
source = "pixabay"
licence = "Pixabay Content License"
licence_url = "https://pixabay.com/service/license-summary/"
source_url = "https://pixabay.com/music/bright-horizons-123/"
commercial_use = true
tags = ["uplifting", "corporate"]
bpm = 118
content_id_registered = true
consent_doc = "pixabay-certificate.txt"
""")
    write_track(lib, "yt_lib", """
title = "Library Pulse"
source = "youtube_audio_library"
licence = "YouTube Audio Library"
commercial_use = true
attribution_required = true
attribution = "Library Pulse by Example Artist"
""")
    write_track(lib, "nc_song", """
title = "NC"
source = "other"
licence = "CC BY-NC 4.0"
commercial_use = true
""")
    write_track(lib, "no_commercial",
                'title = "X"\nsource = "other"\nlicence = "Custom"\ncommercial_use = false\n')
    write_track(lib, "missing", None)

    library = MusicLibrary()
    report = library.import_folder(lib)
    names = sorted(t.title for t in report.imported)
    assert names == ["Bright Horizons", "Library Pulse"]
    reasons = " ".join(r for _, r in report.skipped)
    assert "commercial" in reasons and "no licence sidecar" in reasons and "(nc)" in reasons

    ledger = RightsLedger()
    records = {r.id: r for r in ledger.list()}
    pix = next(t for t in report.imported if t.source == "pixabay")
    yt = next(t for t in report.imported if t.source == "youtube_audio_library")
    assert records[pix.rights_id].kind == "music" and records[pix.rights_id].commercial_use
    assert records[pix.rights_id].consent_doc == "pixabay-certificate.txt"
    assert "Content ID" in pix.content_id_risk and pix.bpm == 118
    assert yt.platforms == [Platform.YOUTUBE] and records[yt.rights_id].platforms == [Platform.YOUTUBE]
    assert "attribution_required=yes" in records[yt.rights_id].notes
    assert ledger.check([yt.rights_id], "instagram") and not ledger.check([yt.rights_id], "youtube")

    again = library.import_folder(lib)
    assert {t.rights_id for t in again.imported} == {pix.rights_id, yt.rights_id}
    assert len(ledger.list()) == 2
    assert {t.id for t in library.tracks()} == {pix.id, yt.id}


def test_register_writes_sidecar_and_imports(media):
    audio = write_track(media / "lib", "own_take", None)
    track = MusicLibrary().register(audio, title="Own take", source="own", licence="Own recording",
                                    commercial_use=True, tags=["calm"], platforms=["youtube", "linkedin"])
    assert (media / "lib" / "own_take.licence.toml").is_file()
    assert track.rights_id and track.platforms == [Platform.YOUTUBE, Platform.LINKEDIN]
    with pytest.raises(MusicSourceError, match="attribution"):
        MusicLibrary().register(audio, source="other", licence="Some licence", commercial_use=True,
                                attribution_required=True)


def test_import_refuses_outside_allowed(media, tmp_path_factory):
    other = tmp_path_factory.mktemp("outside")
    audio = write_track(other, "x", 'title = "x"\nsource = "own"\nlicence = "own"\ncommercial_use = true\n')
    with pytest.raises(PermissionError):
        MusicLibrary().import_file(audio)


def test_add_openverse_records_attribution(media):
    track = track_from_openverse(ov_item(7, "by-sa"))
    path = media / "ov.mp3"
    path.write_bytes(b"x")
    stored = MusicLibrary().add_openverse(track, path)
    rec = RightsLedger().get(stored.rights_id)
    assert rec.licence == "CC BY-SA 4.0" and rec.source_url == "https://www.jamendo.com/track/7"
    assert "ShareAlike" in rec.notes and "attribution=" in rec.notes
    with pytest.raises(MusicSourceError):
        MusicLibrary().add_openverse(Track(id="x", title="x", licence="by-nd"), path)


def test_licence_text_refused():
    assert sources.licence_text_refused("CC BY-NC-SA 4.0")
    assert sources.licence_text_refused("Non-commercial use only")
    assert sources.licence_text_refused("CC BY-ND")
    assert sources.licence_text_refused("Pixabay Content License") is None
    assert sources.licence_text_refused("YouTube Audio Library") is None
