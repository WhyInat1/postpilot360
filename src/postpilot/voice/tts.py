"""Text-to-speech with pluggable backends, plus voice-over mixing with ducking.

Backends:

* ``piper``  - local, open source (https://github.com/OHF-Voice/piper1-gpl). Voice = path
  to a ``.onnx`` voice model, or a model name found in ``POSTPILOT_HOME/voices``.
* ``kokoro`` - local, open source (``pip install kokoro soundfile``). Voice = a Kokoro
  voice id such as ``af_heart`` or ``hf_alpha`` (Hindi).
* ``indic_parler`` - local, Apache-2.0 (https://huggingface.co/ai4bharat/indic-parler-tts),
  ``pip install 'postpilot360[indic]'``. Natural Hindi, Kannada, Tamil and Telugu (and more
  Indian languages). Voice = a language code (``hi``), ``lang:Speaker`` (``kn:Anu``), a
  speaker name, or a full voice description. The model is gated on Hugging Face: accept its
  terms once and log in (``hf auth login``) before the first download.
* ``elevenlabs`` - optional cloud service. Only used when chosen explicitly; the API key
  comes from the OS keychain (``postpilot.secrets``, namespace ``elevenlabs``, key ``api_key``).

``backend="auto"`` never picks a cloud service: it tries Piper, Kokoro, then Indic Parler-TTS.

Licences: :func:`synthesize` checks every voice against the commercial allowlist in
:mod:`postpilot.voice.licences` first. Non-commercial voices (several Piper voices, XTTS-v2,
F5-TTS) are refused unless ``allow_noncommercial=True`` is passed for personal use.

AI disclosure: a synthetic voice is synthetic media. Call :func:`mark_synthetic` on the
draft so YouTube's altered/synthetic flag is set and other platforms can label it.
"""

from __future__ import annotations

import shutil
import time
import wave
from abc import ABC, abstractmethod
from pathlib import Path

from postpilot import _ffmpeg, _net
from postpilot.errors import PostPilotError
from postpilot.models import AIUsage, PostDraft
from postpilot.vfx.effects import (
    DEFAULT_TIMEOUT_S,
    checked_input,
    checked_output,
    ffmpeg_bin,
    probe_clip,
    run_ffmpeg,
)
from postpilot.voice.licences import (
    MODEL_LICENCES,
    VoiceLicence,
    VoiceLicenceError,
    check_voice_licence,
    normalise_model,
)

MAX_TEXT_CHARS = 20_000
ELEVENLABS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"


class TTSError(PostPilotError, RuntimeError):
    """Raised when synthesis or mixing fails. Never contains API keys."""


class TTSLicenceError(TTSError, VoiceLicenceError):
    """Raised when a voice or model is not cleared for commercial use."""


def _mask(text: str, secret: str | None) -> str:
    return text.replace(secret, "***") if secret else text


def _home() -> Path:
    from postpilot.config import postpilot_home

    return postpilot_home()


def _clean_text(text: str) -> str:
    text = text.strip()
    if not text:
        raise TTSError("Nothing to say: text is empty")
    if len(text) > MAX_TEXT_CHARS:
        raise TTSError(f"Text is longer than {MAX_TEXT_CHARS} characters; split it into parts")
    return text


class TTSBackend(ABC):
    name: str = ""
    local: bool = True

    @abstractmethod
    def available(self) -> bool:
        """True if the backend can run on this machine right now."""

    @abstractmethod
    def synthesize(self, text: str, voice: str, out_path: Path) -> Path:
        """Write speech audio for ``text`` to ``out_path`` and return the path."""


class PiperBackend(TTSBackend):
    name = "piper"

    def __init__(self, executable: str | None = None, timeout: float = 600) -> None:
        self.executable = executable
        self.timeout = timeout

    def _exe(self) -> str | None:
        return self.executable or shutil.which("piper")

    def available(self) -> bool:
        return self._exe() is not None

    def resolve_voice(self, voice: str) -> Path:
        """Path of a Piper voice model. Only POSTPILOT_HOME/voices and the allowed media folders
        are searched, so a voice name can never point the engine at an arbitrary file."""
        from postpilot.config import PathNotAllowedError, allowed_roots, check_inside

        voices_dir = _home() / "voices"
        p = Path(voice).expanduser()
        if p.suffix != ".onnx":
            if not voice or any(c in voice for c in "/\\") or voice.startswith("."):
                raise TTSError("A Piper voice is a model name such as en_US-lessac-medium, or an .onnx path.")
            p = voices_dir / f"{voice}.onnx"
        try:
            resolved = check_inside(
                p, [voices_dir, *allowed_roots()], must_exist=True, home_exceptions=(voices_dir,)
            )
        except PathNotAllowedError:
            raise TTSError(
                f"Piper voices must be in {voices_dir} or an allowed media folder; {p} is not."
            ) from None
        except FileNotFoundError:
            raise TTSError(
                f"Piper voice model not found: {p}. Download a voice (.onnx + .onnx.json) "
                "from https://huggingface.co/rhasspy/piper-voices into POSTPILOT_HOME/voices."
            ) from None
        return resolved

    def synthesize(self, text: str, voice: str, out_path: Path) -> Path:
        exe = self._exe()
        if exe is None:
            raise TTSError("piper is not installed (pip install piper-tts)")
        model = self.resolve_voice(voice)
        cmd = [exe, "--model", str(model), "--output_file", str(out_path)]
        res = _ffmpeg.run(
            cmd, self.timeout, check=False, stdin=_clean_text(text).encode("utf-8"), label="piper",
            error=TTSError,
        )
        if res.returncode != 0 or not out_path.is_file():
            raise TTSError(f"piper failed: {res.stderr.strip()[-400:]}")
        return out_path


class KokoroBackend(TTSBackend):
    name = "kokoro"
    sample_rate = 24_000

    def __init__(self, lang_code: str | None = None, speed: float = 1.0) -> None:
        self.lang_code = lang_code
        self.speed = speed

    def available(self) -> bool:
        try:
            import kokoro  # noqa: F401
        except ImportError:
            return False
        return True

    def synthesize(self, text: str, voice: str, out_path: Path) -> Path:
        try:
            import numpy as np
            from kokoro import KPipeline
        except ImportError as exc:
            raise TTSError("kokoro is not installed (pip install kokoro soundfile)") from exc
        lang = self.lang_code or (voice[0] if voice else "a")
        pipeline = KPipeline(lang_code=lang)
        chunks = [
            np.asarray(audio, dtype=np.float32)
            for _, _, audio in pipeline(_clean_text(text), voice=voice, speed=self.speed)
        ]
        if not chunks:
            raise TTSError("kokoro returned no audio")
        pcm = (np.clip(np.concatenate(chunks), -1.0, 1.0) * 32767).astype("<i2")
        with wave.open(str(out_path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.sample_rate)
            w.writeframes(pcm.tobytes())
        return out_path


class ElevenLabsBackend(TTSBackend):
    name = "elevenlabs"
    local = False

    def __init__(
        self, model_id: str = "eleven_multilingual_v2", timeout: float = 120, retries: int = 4
    ) -> None:
        self.model_id = model_id
        self.timeout = timeout
        self.retries = retries

    @staticmethod
    def _key() -> str | None:
        from postpilot import secrets

        value = secrets.get_secret("elevenlabs", "api_key")
        return str(value) if value else None

    def available(self) -> bool:
        try:
            return bool(self._key())
        except Exception:  # noqa: BLE001 - keychain unavailable counts as not configured
            return False

    def synthesize(self, text: str, voice: str, out_path: Path) -> Path:
        import httpx

        key = self._key()
        if not key:
            raise TTSError("No ElevenLabs key. Store one with: postpilot connect elevenlabs")
        if not voice or not voice.replace("_", "").replace("-", "").isalnum():
            raise TTSError("ElevenLabs voice must be a voice id")
        url = ELEVENLABS_URL.format(voice_id=voice)
        body = {"text": _clean_text(text), "model_id": self.model_id}
        headers = {"xi-api-key": key, "accept": "audio/mpeg", "content-type": "application/json"}
        with httpx.Client(timeout=httpx.Timeout(self.timeout, connect=10)) as client:
            resp = _net.send_with_retry(
                lambda: client.post(
                    url, json=body, headers=headers, params={"output_format": "mp3_44100_128"}
                ),
                retries=self.retries,
                sleep=lambda seconds: time.sleep(seconds),
                max_delay=30.0,
                max_wait=30.0,
                on_transport_error=lambda exc, _n: TTSError(
                    f"ElevenLabs failed after retries ({_mask(str(exc), key)})"
                ),
            )
        if resp.status_code == 200:
            out_path.write_bytes(resp.content)
            return out_path
        if resp.status_code != 429 and resp.status_code < 500:
            raise TTSError(f"ElevenLabs refused the request (HTTP {resp.status_code})")
        raise TTSError(f"ElevenLabs failed after retries (HTTP {resp.status_code})")


INDIC_PARLER_REPO = "ai4bharat/indic-parler-tts"
# Downloads are pinned to reviewed commits, so a changed upstream repo cannot swap the model.
INDIC_PARLER_REVISION = "660bc53c64ae83150613264111708a0465211237"
TEXT_ENCODER_REVISIONS = {"google/flan-t5-large": "0613663d0d48ea86ba8cb3d7a44f0f65dc596a2a"}
# Speakers recommended on the model card for each language (first one is the default).
INDIC_SPEAKERS: dict[str, tuple[str, ...]] = {
    "hi": ("Divya", "Rohit"),
    "kn": ("Anu", "Suresh"),
    "ta": ("Jaya",),
    "te": ("Lalitha", "Prakash"),
    "en": ("Mary", "Thoma"),
}
INDIC_STYLE = (
    "{speaker} speaks at a moderate pace with a clear, confident and warm tone. "
    "The recording is very clear and close, with no background noise."
)


class IndicParlerBackend(TTSBackend):
    """ai4bharat/indic-parler-tts through the ``parler-tts`` library (Apache-2.0)."""

    name = "indic_parler"

    def __init__(
        self,
        repo: str = INDIC_PARLER_REPO,
        device: str | None = None,
        revision: str = INDIC_PARLER_REVISION,
        text_encoder_revision: str | None = None,
    ) -> None:
        self.repo = repo
        self.device = device
        self.revision = revision
        self.text_encoder_revision = text_encoder_revision
        self._loaded: tuple[object, object, object] | None = None

    def available(self) -> bool:
        try:
            import parler_tts  # noqa: F401
            import soundfile  # noqa: F401
        except ImportError:
            return False
        return True

    @staticmethod
    def describe(voice: str) -> str:
        """Turn ``hi``, ``kn:Anu``, ``Divya`` or a full description into a voice description."""
        voice = (voice or "").strip()
        if len(voice.split()) >= 4:
            return voice
        lang, _, speaker = voice.partition(":")
        if lang.lower() in INDIC_SPEAKERS:
            options = INDIC_SPEAKERS[lang.lower()]
            if speaker and speaker.strip().title() not in options:
                raise TTSError(
                    f"Speaker {speaker!r} is not a recommended {lang} voice; choose from {', '.join(options)}"
                )
            return INDIC_STYLE.format(speaker=(speaker.strip().title() or options[0]))
        names = {s for group in INDIC_SPEAKERS.values() for s in group}
        if voice.title() in names:
            return INDIC_STYLE.format(speaker=voice.title())
        raise TTSError(
            "Indic Parler-TTS voice must be a language (hi, kn, ta, te, en), lang:Speaker "
            "(for example kn:Anu), a speaker name, or a full voice description."
        )

    def _load(self) -> tuple[object, object, object]:
        if self._loaded is None:
            try:
                from parler_tts import ParlerTTSForConditionalGeneration
                from transformers import AutoTokenizer
            except ImportError as exc:
                raise TTSError(
                    "Indic Parler-TTS needs the indic extra: pip install 'postpilot360[indic]'"
                ) from exc
            try:
                model = ParlerTTSForConditionalGeneration.from_pretrained(
                    self.repo, revision=self.revision
                ).to(self._device())
                tokenizer = AutoTokenizer.from_pretrained(self.repo, revision=self.revision)
                encoder = model.config.text_encoder._name_or_path
                encoder_rev = self.text_encoder_revision or TEXT_ENCODER_REVISIONS.get(encoder)
                if not encoder_rev:
                    raise TTSError(
                        f"The text encoder {encoder} has no pinned revision; pass text_encoder_revision."
                    )
                desc_tok = AutoTokenizer.from_pretrained(encoder, revision=encoder_rev)
            except OSError as exc:
                raise TTSError(
                    f"Could not load {self.repo} at revision {self.revision[:12]}. It is gated: accept its "
                    f"terms at https://huggingface.co/{self.repo} and run 'hf auth login' once. If the "
                    f"revision no longer exists, pass a reviewed one as revision=. ({exc})"
                ) from None
            self._loaded = (model, tokenizer, desc_tok)
        return self._loaded

    def _device(self) -> str:
        if self.device:
            return self.device
        try:
            import torch

            return "cuda:0" if torch.cuda.is_available() else "cpu"
        except ImportError:
            return "cpu"

    def synthesize(self, text: str, voice: str, out_path: Path) -> Path:
        description = self.describe(voice)
        prompt = _clean_text(text)
        model, tokenizer, desc_tok = self._load()
        device = self._device()
        try:
            import soundfile as sf
        except ImportError as exc:
            raise TTSError("soundfile is missing: pip install 'postpilot360[indic]'") from exc
        d = desc_tok(description, return_tensors="pt").to(device)  # type: ignore[operator]
        p = tokenizer(prompt, return_tensors="pt").to(device)  # type: ignore[operator]
        generation = model.generate(  # type: ignore[attr-defined]
            input_ids=d.input_ids,
            attention_mask=d.attention_mask,
            prompt_input_ids=p.input_ids,
            prompt_attention_mask=p.attention_mask,
        )
        audio = generation.cpu().numpy().squeeze()
        if getattr(audio, "size", 0) == 0:
            raise TTSError("Indic Parler-TTS returned no audio")
        sf.write(str(out_path), audio, model.config.sampling_rate)  # type: ignore[attr-defined]
        return out_path


BACKENDS: dict[str, type[TTSBackend]] = {
    "piper": PiperBackend,
    "kokoro": KokoroBackend,
    "indic_parler": IndicParlerBackend,
    "elevenlabs": ElevenLabsBackend,
}
_LOCAL_ORDER: tuple[type[TTSBackend], ...] = (PiperBackend, KokoroBackend, IndicParlerBackend)


def get_backend(name: str = "auto") -> TTSBackend:
    """Return a ready backend. ``auto`` tries local engines only (Piper, Kokoro, Indic Parler)."""
    if name == "auto":
        for cls in _LOCAL_ORDER:
            backend = cls()
            if backend.available():
                return backend
        raise TTSError(
            "No local TTS engine found. Install piper-tts, kokoro or the indic extra, or pick elevenlabs."
        )
    if name not in BACKENDS:
        model = MODEL_LICENCES.get(normalise_model(name))
        if model is not None and not model.commercial:
            raise TTSLicenceError(
                f"{name} is not built in: its licence is {model.licence} ({model.source}), which does "
                "not allow commercial use, so PostPilot 360 does not ship it. For Indian languages use "
                "indic_parler (Apache-2.0); for English use kokoro or an allowlisted Piper voice."
            )
        raise TTSError(f"Unknown TTS backend {name!r}; choose from {sorted(BACKENDS)}")
    return BACKENDS[name]()


def voice_licence(
    voice: str, backend: str | TTSBackend = "piper", allow_noncommercial: bool = False
) -> VoiceLicence:
    """The licence that clears ``voice`` on ``backend``; raises :class:`TTSLicenceError` if none."""
    name = backend.name if isinstance(backend, TTSBackend) else backend
    try:
        return check_voice_licence(name, voice, _home(), allow_noncommercial)
    except VoiceLicenceError as exc:
        raise TTSLicenceError(str(exc)) from None


def synthesize(
    text: str,
    voice: str,
    out_path: Path | str,
    backend: str | TTSBackend = "auto",
    allow_noncommercial: bool = False,
) -> Path:
    """Speak ``text`` with ``voice`` into ``out_path`` (inside an allowed folder).

    The voice must be cleared for commercial use (see :mod:`postpilot.voice.licences`).
    ``allow_noncommercial=True`` lifts that for personal, non-business use only.
    """
    out = checked_output(out_path)
    engine = backend if isinstance(backend, TTSBackend) else get_backend(backend)
    voice_licence(voice, engine, allow_noncommercial)
    return engine.synthesize(text, voice, out)


def mark_synthetic(draft: PostDraft, engine: str = "") -> PostDraft:
    """Set the AI-disclosure flags on a draft that carries a synthetic voice.

    Sets ``contains_synthetic_media`` and raises ``ai_usage`` to ``synthetic_realistic``, so
    the publishers ask for the matching disclosure on each platform (see
    ``postpilot.disclosure.apply_disclosure``). Call this before submitting to the approval
    queue (it changes the fingerprint).
    """
    draft.contains_synthetic_media = True
    draft.extra = {**draft.extra, "ai_voice": True, "ai_voice_engine": engine or "tts"}
    if draft.ai_usage in (AIUsage.NONE, AIUsage.ASSISTIVE):
        draft.ai_usage = AIUsage.SYNTHETIC_REALISTIC
    return draft


def build_mix_args(
    video: Path,
    voice: Path,
    out: Path,
    has_audio: bool,
    duration: float,
    voice_delay_s: float = 0.0,
    voice_gain_db: float = 0.0,
    bed_gain_db: float = -3.0,
    duck: bool = True,
    duck_ratio: float = 8.0,
) -> list[str]:
    """ffmpeg argv that lays ``voice`` over ``video``; the original audio ducks under speech."""
    delay_ms = max(0, int(voice_delay_s * 1000))
    vo = f"[1:a]adelay={delay_ms}:all=1,volume={voice_gain_db}dB,aresample=48000"
    if has_audio:
        if duck:
            graph = (
                f"{vo},asplit=2[vo][sc];"
                f"[0:a]aresample=48000,volume={bed_gain_db}dB[bed];"
                f"[bed][sc]sidechaincompress=threshold=0.03:ratio={duck_ratio}:attack=20:release=400[ducked];"
                "[ducked][vo]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
            )
        else:
            graph = (
                f"{vo}[vo];[0:a]aresample=48000,volume={bed_gain_db}dB[bed];"
                "[bed][vo]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
            )
    else:
        graph = f"{vo},apad[aout]"
    args = [ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-i", str(voice)]
    args += ["-filter_complex", graph, "-map", "0:v:0", "-map", "[aout]"]
    args += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
    if duration > 0:
        args += ["-t", f"{duration:.3f}"]
    args += ["-movflags", "+faststart", str(out)]
    return args


def mix_voiceover(
    video: Path | str,
    voice: Path | str,
    out: Path | str,
    voice_delay_s: float = 0.0,
    voice_gain_db: float = 0.0,
    bed_gain_db: float = -3.0,
    duck: bool = True,
    timeout: float | None = DEFAULT_TIMEOUT_S,
) -> Path:
    """Mix a voice-over into a video. Music/ambience is sidechain-ducked while the voice speaks.

    The video stream is copied untouched; the output keeps the video's length.
    """
    v, a, o = checked_input(video), checked_input(voice), checked_output(out)
    if o in (v, a):
        raise TTSError("Output must differ from the inputs")
    info = probe_clip(v)
    run_ffmpeg(
        build_mix_args(
            v, a, o, info.has_audio, info.duration, voice_delay_s, voice_gain_db, bed_gain_db, duck
        ),
        timeout,
    )
    return o
