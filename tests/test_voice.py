# ruff: noqa: S105, S603, S607  - tests run ffmpeg with fixed argv and use a fake key
import shutil
import subprocess
import sys
import types
from pathlib import Path

import httpx
import pytest
import respx

import postpilot
import postpilot.config as config
from postpilot import _ffmpeg
from postpilot.models import Platform, PostDraft
from postpilot.vfx.effects import probe_clip
from postpilot.voice import tts

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
SECRET = "sk_live_supersecret_123"


@pytest.fixture
def media(tmp_path, monkeypatch):
    settings = config.Settings(allowed_media_dirs=[tmp_path])
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    monkeypatch.setenv("POSTPILOT_HOME", str(tmp_path / "home"))
    return tmp_path


@pytest.fixture(params=["get_secret"])
def fake_secrets(monkeypatch, request):
    store = {("elevenlabs", "api_key"): SECRET}
    mod = types.ModuleType("postpilot.secrets")
    setattr(mod, request.param, lambda service, key: store.get((service, key)))
    monkeypatch.setitem(sys.modules, "postpilot.secrets", mod)
    monkeypatch.setattr(postpilot, "secrets", mod, raising=False)
    return store


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.fixture
def clips(media):
    ff(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=160x90:r=25:d=2",
        "-f",
        "lavfi",
        "-i",
        "sine=f=330:d=2",
        "-shortest",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        str(media / "music.mp4"),
    )
    ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=25:d=2", "-c:v", "libx264", str(media / "silent.mp4"))
    ff("-f", "lavfi", "-i", "sine=f=220:d=1", str(media / "vo.wav"))
    return media


def test_auto_prefers_local_engines(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/piper" if name == "piper" else None)
    assert tts.get_backend("auto").name == "piper"


def test_auto_never_picks_cloud(monkeypatch, fake_secrets):
    monkeypatch.setattr(tts.PiperBackend, "available", lambda self: False)
    monkeypatch.setattr(tts.KokoroBackend, "available", lambda self: False)
    with pytest.raises(tts.TTSError, match="No local TTS"):
        tts.get_backend("auto")
    assert tts.get_backend("elevenlabs").name == "elevenlabs"
    with pytest.raises(tts.TTSError):
        tts.get_backend("nope")


def test_piper_runs_with_argv_and_stdin(media, monkeypatch):
    model = media / "en_US-joe-medium.onnx"
    model.write_bytes(b"onnx")
    calls = {}

    def fake_run(cmd, **kw):
        calls["cmd"], calls["kw"] = cmd, kw
        Path(cmd[cmd.index("--output_file") + 1]).write_bytes(b"RIFF")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(_ffmpeg.subprocess, "run", fake_run)
    out = tts.synthesize(
        "Namaste, welcome to the build.",
        str(model),
        media / "v.wav",
        backend=tts.PiperBackend(executable="/opt/piper"),
    )
    assert out.read_bytes() == b"RIFF"
    assert calls["cmd"][:3] == ["/opt/piper", "--model", str(model.resolve())]
    assert calls["kw"]["input"] == b"Namaste, welcome to the build." and "shell" not in calls["kw"]


def test_piper_voice_lookup_in_home(media, monkeypatch):
    voices = media / "home" / "voices"
    voices.mkdir(parents=True)
    (voices / "hi_IN-priyamvada-medium.onnx").write_bytes(b"x")
    assert tts.PiperBackend().resolve_voice("hi_IN-priyamvada-medium").name.endswith(".onnx")
    with pytest.raises(tts.TTSError, match="not found"):
        tts.PiperBackend().resolve_voice("missing")


def test_piper_failure(media, monkeypatch):
    model = media / "m.onnx"
    model.write_bytes(b"x")
    monkeypatch.setattr(
        _ffmpeg.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, b"", b"boom")
    )
    with pytest.raises(tts.TTSError, match="boom"):
        tts.PiperBackend(executable="/opt/piper").synthesize("hi", str(model), media / "o.wav")


def test_kokoro_writes_wav(media, monkeypatch):
    import wave

    np = pytest.importorskip("numpy")

    class FakePipeline:
        def __init__(self, lang_code):
            self.lang = lang_code

        def __call__(self, text, voice, speed):
            yield "g", "p", np.zeros(2400, dtype=np.float32)
            yield "g", "p", np.ones(2400, dtype=np.float32) * 0.5

    mod = types.ModuleType("kokoro")
    mod.KPipeline = FakePipeline
    monkeypatch.setitem(sys.modules, "kokoro", mod)
    out = tts.synthesize("Hello", "af_heart", media / "k.wav", backend="kokoro")
    with wave.open(str(out)) as w:
        assert w.getframerate() == 24_000 and w.getnframes() == 4800


def test_empty_and_huge_text(media):
    with pytest.raises(tts.TTSError):
        tts.PiperBackend(executable="/x").synthesize("   ", "v.onnx", media / "o.wav")
    with pytest.raises(tts.TTSError):
        tts._clean_text("a" * (tts.MAX_TEXT_CHARS + 1))


@respx.mock
def test_elevenlabs_success(media, fake_secrets):
    route = respx.post("https://api.elevenlabs.io/v1/text-to-speech/voice123").mock(
        return_value=httpx.Response(200, content=b"ID3mp3")
    )
    out = tts.synthesize("Hi", "voice123", media / "e.mp3", backend="elevenlabs")
    assert out.read_bytes() == b"ID3mp3"
    assert route.calls[0].request.headers["xi-api-key"] == SECRET


@respx.mock
def test_elevenlabs_retries_429(media, fake_secrets, monkeypatch):
    sleeps = []
    monkeypatch.setattr(tts.time, "sleep", sleeps.append)
    respx.post("https://api.elevenlabs.io/v1/text-to-speech/v1").mock(
        side_effect=[httpx.Response(429, headers={"retry-after": "3"}), httpx.Response(200, content=b"ok")]
    )
    assert tts.synthesize("Hi", "v1", media / "e.mp3", backend="elevenlabs").read_bytes() == b"ok"
    assert sleeps == [3.0]


@respx.mock
def test_elevenlabs_errors_never_leak_key(media, fake_secrets, monkeypatch):
    monkeypatch.setattr(tts.time, "sleep", lambda s: None)
    respx.post("https://api.elevenlabs.io/v1/text-to-speech/v1").mock(return_value=httpx.Response(401))
    with pytest.raises(tts.TTSError) as exc:
        tts.synthesize("Hi", "v1", media / "e.mp3", backend="elevenlabs")
    assert SECRET not in str(exc.value)
    respx.post("https://api.elevenlabs.io/v1/text-to-speech/v2").mock(
        side_effect=httpx.ConnectError(f"failed with key {SECRET}")
    )
    with pytest.raises(tts.TTSError) as exc:
        tts.ElevenLabsBackend(retries=1).synthesize("Hi", "v2", media / "e.mp3")
    assert SECRET not in str(exc.value)


def test_elevenlabs_rejects_bad_voice_and_missing_key(media, fake_secrets):
    with pytest.raises(tts.TTSError):
        tts.ElevenLabsBackend().synthesize("Hi", "../../admin", media / "e.mp3")
    fake_secrets.clear()
    assert not tts.ElevenLabsBackend().available()
    with pytest.raises(tts.TTSError, match="No ElevenLabs key"):
        tts.ElevenLabsBackend().synthesize("Hi", "v1", media / "e.mp3")


def test_output_must_be_allowed(media, tmp_path_factory):
    with pytest.raises(PermissionError):
        tts.synthesize("Hi", "v", tmp_path_factory.mktemp("x") / "o.wav", backend=tts.PiperBackend("/x"))


def test_mark_synthetic():
    d = tts.mark_synthetic(PostDraft(platform=Platform.YOUTUBE), "piper")
    assert d.contains_synthetic_media and d.extra["ai_voice"] and d.extra["ai_voice_engine"] == "piper"


def test_mix_args_ducking(tmp_path, monkeypatch):
    monkeypatch.setattr(tts, "ffmpeg_bin", lambda: "ffmpeg")
    args = tts.build_mix_args(tmp_path / "v.mp4", tmp_path / "a.wav", tmp_path / "o.mp4", True, 10.0, 0.5)
    graph = args[args.index("-filter_complex") + 1]
    assert "sidechaincompress" in graph and "adelay=500" in graph
    assert args[args.index("-c:v") + 1] == "copy" and "-t" in args
    plain = tts.build_mix_args(
        tmp_path / "v.mp4", tmp_path / "a.wav", tmp_path / "o.mp4", True, 10.0, duck=False
    )
    assert "sidechaincompress" not in plain[plain.index("-filter_complex") + 1]
    silent = tts.build_mix_args(tmp_path / "v.mp4", tmp_path / "a.wav", tmp_path / "o.mp4", False, 10.0)
    assert "apad" in silent[silent.index("-filter_complex") + 1]


@needs_ffmpeg
@pytest.mark.parametrize("src", ["music.mp4", "silent.mp4"])
def test_mix_voiceover_real(clips, src):
    out = tts.mix_voiceover(clips / src, clips / "vo.wav", clips / f"mixed_{src}", voice_delay_s=0.2)
    info = probe_clip(out)
    assert info.has_audio and info.duration == pytest.approx(2.0, abs=0.15)


@needs_ffmpeg
def test_mix_refuses_overwrite(clips):
    with pytest.raises(tts.TTSError):
        tts.mix_voiceover(clips / "music.mp4", clips / "vo.wav", clips / "music.mp4")


# ---------------------------------------------------------------- licences


def _fake_piper(monkeypatch):
    def fake_run(cmd, **kw):
        Path(cmd[cmd.index("--output_file") + 1]).write_bytes(b"RIFF")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(_ffmpeg.subprocess, "run", fake_run)
    return tts.PiperBackend(executable="/opt/piper")


@pytest.mark.parametrize(
    "voice",
    [
        "hi_IN-pratham-medium",
        "hi_IN-priyamvada-medium",
        "en_US-ryan-high",
        "en_GB-alan-low",
        "en_US-lessac-medium",
        "en_US-hfc_female-medium",
    ],
)
def test_noncommercial_piper_voices_are_refused_with_reason(media, monkeypatch, voice):
    voices = media / "home" / "voices"
    voices.mkdir(parents=True, exist_ok=True)
    (voices / f"{voice}.onnx").write_bytes(b"x")
    engine = _fake_piper(monkeypatch)
    with pytest.raises(tts.TTSLicenceError) as exc:
        tts.synthesize("Namaste", voice, media / "o.wav", backend=engine)
    msg = str(exc.value)
    assert "not cleared for commercial use" in msg and "licence is" in msg and "http" in msg
    assert not (media / "o.wav").exists()
    out = tts.synthesize("Namaste", voice, media / "p.wav", backend=engine, allow_noncommercial=True)
    assert out.read_bytes() == b"RIFF"


def test_commercial_piper_voices_pass(media, monkeypatch):
    lic = tts.voice_licence("te_IN-venkatesh-medium", "piper")
    assert lic.commercial and lic.licence == "CC BY 4.0"
    assert tts.voice_licence("/models/kn_IN-google-medium.onnx").commercial
    assert tts.voice_licence("en_US-libritts_r-medium").commercial


def test_unknown_piper_voice_is_refused_as_unverified(media):
    with pytest.raises(tts.TTSLicenceError, match="not on the commercial allowlist"):
        tts.voice_licence("en_US-amy-medium", "piper")  # model card says only "See URL"
    lic = tts.voice_licence("en_US-amy-medium", "piper", allow_noncommercial=True)
    assert not lic.commercial and lic.licence == "unknown"


def test_renamed_piper_file_is_caught_by_its_config(media):
    model = media / "nice_voice.onnx"
    model.write_bytes(b"x")
    (media / "nice_voice.onnx.json").write_text(
        '{"dataset": "priyamvada", "language": {"code": "hi_IN"}}', encoding="utf-8"
    )
    with pytest.raises(tts.TTSLicenceError, match="hi_IN-priyamvada"):
        tts.voice_licence(str(model), "piper")


def test_declared_voice_licence_file(media):
    home = media / "home"
    home.mkdir(parents=True, exist_ok=True)
    (home / "voice_licences.toml").write_text(
        '[voices."en_IN-studio"]\nlicence = "Own recordings"\ncommercial = true\n'
        'source = "consent forms 2026"\n',
        encoding="utf-8",
    )
    lic = tts.voice_licence("en_IN-studio-medium", "piper")
    assert lic.commercial and lic.note == "declared"
    (home / "voice_licences.toml").write_text(
        '[voices."en_IN-studio"]\ncommercial = true\n', encoding="utf-8"
    )
    with pytest.raises(tts.TTSLicenceError, match="no licence or source"):
        tts.voice_licence("en_IN-studio", "piper")


@pytest.mark.parametrize("name", ["xtts", "xtts_v2", "coqui/XTTS-v2", "f5-tts", "SWivid/F5-TTS"])
def test_xtts_and_f5_are_not_built_in_and_explain_why(name):
    with pytest.raises(tts.TTSLicenceError) as exc:
        tts.get_backend(name)
    assert "does not allow commercial use" in str(exc.value) and "indic_parler" in str(exc.value)


def test_custom_noncommercial_engine_needs_personal_flag(media):
    class XTTS(tts.TTSBackend):
        name = "xtts_v2"

        def available(self):
            return True

        def synthesize(self, text, voice, out_path):
            out_path.write_bytes(b"wav")
            return out_path

    with pytest.raises(tts.TTSLicenceError, match="Coqui Public Model License"):
        tts.synthesize("Hi", "speaker", media / "x.wav", backend=XTTS())
    assert tts.synthesize("Hi", "speaker", media / "x.wav", backend=XTTS(), allow_noncommercial=True)


def test_unknown_engine_and_kokoro_and_elevenlabs(media):
    class Mystery(tts.TTSBackend):
        name = "mystery"

        def available(self):
            return True

        def synthesize(self, text, voice, out_path):
            return out_path

    with pytest.raises(tts.TTSLicenceError, match="unverified"):
        tts.synthesize("Hi", "v", media / "m.wav", backend=Mystery())
    assert tts.voice_licence("hf_alpha", "kokoro").licence == "Apache-2.0"
    assert "paid plan" in tts.voice_licence("v1", "elevenlabs").note


def test_allowlist_and_blocklist_are_disjoint():
    from postpilot.voice import licences

    allowed = {v.key for v in licences.allowlist()}
    blocked = {v.key for v in licences.blocklist()}
    assert not allowed & blocked
    assert {"hi_IN-pratham", "hi_IN-priyamvada", "en_US-ryan", "en_GB-alan", "xtts", "f5_tts"} <= blocked
    assert {"indic_parler", "kokoro", "te_IN-venkatesh"} <= allowed


# ---------------------------------------------------------------- Indic Parler-TTS


@pytest.fixture
def fake_parler(monkeypatch):
    np = pytest.importorskip("numpy")
    calls: dict = {}

    class Tensor:
        def __init__(self, arr):
            self.arr = arr

        def cpu(self):
            return self

        def numpy(self):
            return self.arr

    class Enc(types.SimpleNamespace):
        def to(self, device):
            calls.setdefault("devices", []).append(device)
            return self

    class Tok:
        def __init__(self, name, revision=None):
            self.name = name
            calls.setdefault("tok_revisions", []).append(revision)

        def __call__(self, text, return_tensors):
            calls.setdefault("texts", []).append((self.name, text))
            return Enc(input_ids=[1, 2], attention_mask=[1, 1])

    class Model:
        config = types.SimpleNamespace(
            sampling_rate=44_100, text_encoder=types.SimpleNamespace(_name_or_path="google/flan-t5-large")
        )

        @classmethod
        def from_pretrained(cls, repo, revision=None):
            calls["repo"], calls["revision"] = repo, revision
            return cls()

        def to(self, device):
            return self

        def generate(self, **kw):
            calls["generate"] = kw
            return Tensor(np.zeros((1, 4410), dtype=np.float32))

    parler = types.ModuleType("parler_tts")
    parler.ParlerTTSForConditionalGeneration = Model
    transformers = types.ModuleType("transformers")
    transformers.AutoTokenizer = types.SimpleNamespace(from_pretrained=Tok)
    sf = types.ModuleType("soundfile")

    def write(path, audio, rate):
        calls["write"] = (path, len(audio), rate)
        Path(path).write_bytes(b"RIFFwav")

    sf.write = write
    torch = types.ModuleType("torch")
    torch.cuda = types.SimpleNamespace(is_available=lambda: False)
    mods = {"parler_tts": parler, "transformers": transformers, "soundfile": sf, "torch": torch}
    for name, mod in mods.items():
        monkeypatch.setitem(sys.modules, name, mod)
    return calls


def test_indic_parler_synthesizes_kannada(media, fake_parler):
    out = tts.synthesize("ನಮಸ್ಕಾರ, ಕ್ರಾಫ್ಟೆಕ್ 360", "kn:Anu", media / "kn.wav", backend="indic_parler")
    assert out.read_bytes() == b"RIFFwav"
    assert fake_parler["repo"] == "ai4bharat/indic-parler-tts"
    assert fake_parler["write"][2] == 44_100 and set(fake_parler["devices"]) == {"cpu"}
    desc = [t for n, t in fake_parler["texts"] if n == "google/flan-t5-large"][0]
    assert fake_parler["revision"] == tts.INDIC_PARLER_REVISION
    assert all(r and len(r) == 40 for r in fake_parler["tok_revisions"])  # every download is pinned
    assert desc.startswith("Anu speaks")
    assert set(fake_parler["generate"]) == {
        "input_ids",
        "attention_mask",
        "prompt_input_ids",
        "prompt_attention_mask",
    }


def test_indic_parler_voice_forms():
    d = tts.IndicParlerBackend.describe
    assert d("hi").startswith("Divya speaks") and d("te").startswith("Lalitha speaks")
    assert d("Rohit").startswith("Rohit speaks")
    custom = "A calm male voice with a slow pace and studio quality audio."
    assert d(custom) == custom
    with pytest.raises(tts.TTSError, match="not a recommended"):
        d("ta:Bob")
    with pytest.raises(tts.TTSError, match="language"):
        d("zz")


def test_indic_parler_missing_extra(media, monkeypatch):
    monkeypatch.setitem(sys.modules, "parler_tts", None)
    assert not tts.IndicParlerBackend().available()
    with pytest.raises(tts.TTSError, match="indic extra"):
        tts.IndicParlerBackend().synthesize("नमस्ते", "hi", media / "h.wav")


def test_indic_parler_gated_download_message(media, fake_parler, monkeypatch):
    def denied(repo, revision=None):
        raise OSError("401 gated repo")

    model_cls = sys.modules["parler_tts"].ParlerTTSForConditionalGeneration
    monkeypatch.setattr(model_cls, "from_pretrained", denied)
    with pytest.raises(tts.TTSError, match="hf auth login"):
        tts.IndicParlerBackend().synthesize("नमस्ते", "hi", media / "h.wav")


def test_auto_falls_back_to_indic_parler(monkeypatch, fake_parler):
    monkeypatch.setattr(tts.PiperBackend, "available", lambda self: False)
    monkeypatch.setattr(tts.KokoroBackend, "available", lambda self: False)
    assert tts.get_backend("auto").name == "indic_parler"


def test_voice_cli_and_mcp_licence_guard(media, monkeypatch):
    from typer.testing import CliRunner

    from postpilot import cli, mcp_server

    voices = media / "home" / "voices"
    voices.mkdir(parents=True, exist_ok=True)
    (voices / "en_US-ryan-high.onnx").write_bytes(b"x")
    monkeypatch.setattr(tts.PiperBackend, "available", lambda self: True)
    monkeypatch.setattr(shutil, "which", lambda name: "/opt/piper")
    _fake_piper(monkeypatch)
    runner = CliRunner()
    say = ["voice", "say", "Hi", "-o", str(media / "c.wav"), "--voice", "en_US-ryan-high"]
    res = runner.invoke(cli.app, say)
    assert res.exit_code == 1 and "commercial" in res.output
    res = runner.invoke(cli.app, [*say, "--allow-noncommercial"])
    assert res.exit_code == 0 and "Personal use only" in res.output
    res = runner.invoke(cli.app, ["voice", "licences"])
    assert res.exit_code == 0 and "hi_IN-pratham" in res.output and "indic_parler" in res.output
    with pytest.raises(mcp_server.ToolFailure, match="commercial"):
        mcp_server.voice_synthesize("Hi", "en_US-ryan-high", backend="piper", out_path=str(media / "m.wav"))
    ok = mcp_server.voice_synthesize(
        "Hi", "en_US-ryan-high", backend="piper", allow_noncommercial=True, out_path=str(media / "m.wav")
    )
    assert ok["licence"]["commercial"] is False and "warning" in ok
