"""Licence table for text-to-speech voices and models.

PostPilot 360 publishes to business accounts, so every voice must allow commercial use.
:func:`check_voice_licence` is called by :func:`postpilot.voice.tts.synthesize` before any
audio is made. A voice is allowed when it is on the commercial allowlist below, or when you
declare its licence yourself in ``POSTPILOT_HOME/voice_licences.toml``. Known non-commercial
voices and models are refused unless the caller passes ``allow_noncommercial=True`` for
personal, non-business use; every refusal says why.

The Piper table was checked against each voice's MODEL_CARD in
https://huggingface.co/rhasspy/piper-voices (December 2026). Licences can change: re-check
the model card before relying on a voice for paid work.

Declaring your own voice (for example one trained on your own recordings)::

    [voices."en_IN-yourbrand_studio"]
    licence = "Own recordings, all rights held by Your Brand"
    commercial = true
    source = "Recorded in-house, consent forms in /contracts/voice-2026.pdf"
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from postpilot.errors import PostPilotError

_QUALITY = re.compile(r"-(x_low|low|medium|high)$")


@dataclass(frozen=True)
class VoiceLicence:
    key: str
    licence: str
    commercial: bool
    source: str
    note: str = ""

    @property
    def share_alike(self) -> bool:
        """CC BY-SA (or another share-alike licence): credit the dataset, and work built on the
        voice model must be shared under the same licence. Same policy as BY-SA music."""
        text = f"{self.licence} {self.note}".lower()
        return "by-sa" in text or "share-alike" in text or "sharealike" in text

    def as_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "licence": self.licence,
            "commercial": self.commercial,
            "share_alike": self.share_alike,
            "source": self.source,
            "note": self.note,
        }


class VoiceLicenceError(PostPilotError, RuntimeError):
    """Raised when a voice or model is not cleared for the intended use. Always says why."""


def _v(key: str, licence: str, commercial: bool, source: str, note: str = "") -> VoiceLicence:
    return VoiceLicence(key, licence, commercial, source, note)


_CC_BY = "CC BY 4.0"
_CC_BY_SA = "CC BY-SA 4.0"
_PD = "Public domain"
_SA = "Share-alike: credit the dataset"
_SLR83 = "http://www.openslr.org/83/"
_ARU = "https://www.liverpool.ac.uk/architecture/research/acoustics-research-unit/speech-corpus/"

# Piper voices whose model card shows a licence that allows commercial use.
PIPER_COMMERCIAL: dict[str, VoiceLicence] = {
    v.key: v
    for v in (
        _v("en_GB-alba", _CC_BY, True, "https://datashare.ed.ac.uk/handle/10283/3270"),
        _v("en_GB-aru", _CC_BY, True, _ARU),
        _v("en_GB-cori", _CC_BY, True, "https://www.openslr.org/109/", "high: LibriVox, public domain"),
        _v("en_GB-northern_english_male", _CC_BY_SA, True, _SLR83, _SA),
        _v("en_GB-southern_english_female", _CC_BY_SA, True, _SLR83, _SA),
        _v("en_GB-vctk", _CC_BY, True, "https://datashare.ed.ac.uk/handle/10283/3443"),
        _v("en_US-bryce", _PD, True, "https://huggingface.co/rhasspy/piper-voices"),
        _v("en_US-hifi_tts_92", _CC_BY, True, "https://www.openslr.org/109/"),
        _v("en_US-joe", "CC0", True, "https://github.com/OHF-Voice/voice-datasets"),
        _v("en_US-john", _PD, True, "https://librivox.org"),
        _v("en_US-kathleen", "CC0", True, "https://github.com/rhasspy/dataset-voice-kathleen"),
        _v("en_US-kristin", _PD, True, "https://librivox.org"),
        _v("en_US-libritts", _CC_BY, True, "http://www.openslr.org/60/"),
        _v("en_US-libritts_r", _CC_BY, True, "http://www.openslr.org/141/"),
        _v("en_US-ljspeech", _PD, True, "https://keithito.com/LJ-Speech-Dataset/"),
        _v("en_US-mike", "CC0", True, "https://github.com/OHF-Voice/voice-datasets"),
        _v("en_US-norman", _PD, True, "https://librivox.org"),
        _v("en_US-sam", "Apache-2.0", True, "https://github.com/Sam-Accenture-Non-Binary-Voice/non-binary-voice-files"),
        _v("as_IN-rasa_female", _CC_BY, True, "https://huggingface.co/datasets/ai4bharat/Rasa"),
        _v("as_IN-rasa_male", _CC_BY, True, "https://huggingface.co/datasets/ai4bharat/Rasa"),
        _v("or_IN-rasa_female", _CC_BY, True, "https://huggingface.co/datasets/ai4bharat/Rasa"),
        _v("or_IN-rasa_male", _CC_BY, True, "https://huggingface.co/datasets/ai4bharat/Rasa"),
        _v("kn_IN-google", _CC_BY_SA, True, "https://openslr.org/79/", _SA),
        _v("ta_IN-google", _CC_BY_SA, True, "https://openslr.org/65/", _SA),
        _v("te_IN-google", _CC_BY_SA, True, "https://openslr.org/66/", _SA),
        _v("te_IN-padmavathi", _CC_BY, True, "https://huggingface.co/datasets/ai4bharat/indicvoices_r"),
        _v("te_IN-venkatesh", _CC_BY, True, "https://huggingface.co/datasets/ai4bharat/indicvoices_r"),
        _v("ml_IN-google", _CC_BY_SA, True, "https://openslr.org/63/", _SA),
        _v("mr_IN-google", _CC_BY_SA, True, "https://openslr.org/64/", _SA),
        _v("gu_IN-google", _CC_BY_SA, True, "https://openslr.org/78/", _SA),
        _v("ne_NP-google", _CC_BY_SA, True, "http://www.openslr.org/43/"),
        _v("ne_NP-chitwan", "CC0", True, "https://github.com/OHF-Voice/voice-datasets"),
        _v("si_LK-google", _CC_BY_SA, True, "https://openslr.org/30/"),
        _v("ar_JO-clartts", _CC_BY, True, "https://www.clartts.com/"),
        _v("ur_PK-fasih", "MIT", True, "https://huggingface.co/rhasspy/piper-voices"),
        _v("ur_PK-aegis_female", "MIT", True, "https://huggingface.co/rhasspy/piper-voices"),
    )
}

# Piper voices that must not be used for business posts.
PIPER_NONCOMMERCIAL: dict[str, VoiceLicence] = {
    v.key: v
    for v in (
        _v("hi_IN-pratham", "CC BY-NC-SA 4.0", False, "https://huggingface.co/rhasspy/piper-voices/tree/main/hi/hi_IN/pratham"),
        _v("hi_IN-priyamvada", "CC BY-NC-SA 4.0", False, "https://huggingface.co/rhasspy/piper-voices/tree/main/hi/hi_IN/priyamvada"),
        _v("hi_IN-rohan", "IIT Madras Indic TTS licence (commercial use needs a separate agreement)", False, "https://www.iitm.ac.in/donlab/indictts"),
        _v("te_IN-maya", "IIT Madras Indic TTS licence (commercial use needs a separate agreement)", False, "https://www.iitm.ac.in/donlab/indictts"),
        _v("en_US-ryan", "CC BY-NC-SA 4.0", False, "https://www.kaggle.com/datasets/roholazandie/ryanspeech"),
        _v("en_GB-alan", "All rights reserved (Mycroft AI); not licensed for commercial use", False, "https://github.com/MycroftAI/mimic3-voices"),
        _v("en_GB-semaine", "CC BY-NC-SA 4.0", False, "https://github.com/marytts/dfki-semaine-data"),
        _v("en_US-hfc_female", "CC BY-NC-SA 4.0", False, "https://ast-astrec.nict.go.jp/en/release/hi-fi-captain/"),
        _v("en_US-hfc_male", "CC BY-NC-SA 4.0", False, "https://ast-astrec.nict.go.jp/en/release/hi-fi-captain/"),
        _v("en_US-l2arctic", "CC BY-NC 4.0", False, "https://psi.engr.tamu.edu/l2-arctic-corpus/"),
        _v("en_US-lessac", "Blizzard 2013 Lessac licence (research use)", False, "https://www.cstr.ed.ac.uk/projects/blizzard/2013/lessac_blizzard2013/license.html"),
        _v("ja_JP-hi_fi_captain", "CC BY-NC-SA 4.0", False, "https://ast-astrec.nict.go.jp/en/release/hi-fi-captain/"),
    )
}

# Whole models and engines. Keys are lower-case names as users tend to write them.
MODEL_LICENCES: dict[str, VoiceLicence] = {
    v.key: v
    for v in (
        _v("kokoro", "Apache-2.0", True, "https://huggingface.co/hexgrad/Kokoro-82M"),
        _v("indic_parler", "Apache-2.0", True, "https://huggingface.co/ai4bharat/indic-parler-tts",
           "Gated on Hugging Face: accept the terms once and log in before the first download"),
        _v("elevenlabs", "ElevenLabs terms of service", True, "https://elevenlabs.io/terms-of-use",
           "Commercial use needs a paid plan; the free plan requires attribution and is non-commercial"),
        _v("xtts", "Coqui Public Model License 1.0.0 (non-commercial)", False, "https://coqui.ai/cpml"),
        _v("f5_tts", "CC BY-NC 4.0 (pretrained weights, trained on the Emilia dataset)", False,
           "https://huggingface.co/SWivid/F5-TTS"),
    )
}

_MODEL_ALIASES = {
    "xtts": "xtts",
    "xtts2": "xtts",
    "xtts_v2": "xtts",
    "xttsv2": "xtts",
    "coqui_xtts": "xtts",
    "f5": "f5_tts",
    "f5_tts": "f5_tts",
    "f5tts": "f5_tts",
    "e2_tts": "f5_tts",
    "kokoro": "kokoro",
    "kokoro_82m": "kokoro",
    "indic_parler": "indic_parler",
    "indic_parler_tts": "indic_parler",
    "parler": "indic_parler",
    "elevenlabs": "elevenlabs",
}


def normalise_model(name: str) -> str:
    """Map a free-form model or backend name to a key in :data:`MODEL_LICENCES`, or ''."""
    base = name.replace("\\", "/").rstrip("/").split("/")[-1]
    key = re.sub(r"[^a-z0-9]+", "_", base.lower()).strip("_")
    if key in _MODEL_ALIASES:
        return _MODEL_ALIASES[key]
    if "xtts" in key:
        return "xtts"
    if key.startswith(("f5_tts", "f5tts")) or key == "f5":
        return "f5_tts"
    return ""


def piper_keys(voice: str) -> list[str]:
    """Candidate table keys for a Piper voice name or ``.onnx`` path.

    The voice's ``.onnx.json`` config, when present next to the model, also names the
    language and dataset; that key is checked too so a renamed file cannot slip through.
    """
    path = Path(voice).expanduser()
    stem = path.name[: -len(".onnx")] if path.name.endswith(".onnx") else path.name
    keys = [_QUALITY.sub("", stem)]
    cfg = path.with_name(path.name + ".json") if path.suffix == ".onnx" else None
    if cfg is not None and cfg.is_file():
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
            lang = (data.get("language") or {}).get("code") or ""
            dataset = data.get("dataset") or ""
            if lang and dataset:
                keys.append(f"{lang}-{dataset}")
        except (OSError, ValueError, AttributeError):
            pass
    return list(dict.fromkeys(k for k in keys if k))


def declared_licences(home: Path) -> dict[str, VoiceLicence]:
    """Voices the user declared in ``POSTPILOT_HOME/voice_licences.toml``."""
    path = home / "voice_licences.toml"
    if not path.is_file():
        return {}
    try:
        import tomllib  # type: ignore[import-not-found]
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib  # type: ignore[no-redef]
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise VoiceLicenceError(f"Could not read {path.name}: {exc}") from None
    out: dict[str, VoiceLicence] = {}
    for key, entry in (data.get("voices") or {}).items():
        if not isinstance(entry, dict):
            continue
        licence = str(entry.get("licence") or entry.get("license") or "").strip()
        source = str(entry.get("source") or "").strip()
        commercial = entry.get("commercial") is True
        if commercial and not (licence and source):
            raise VoiceLicenceError(
                f"{path.name}: voice {key!r} is declared commercial but has no licence or source. "
                "Add both so the clearance can be checked later."
            )
        out[str(key)] = VoiceLicence(str(key), licence or "declared by user", commercial, source, "declared")
    return out


def _refuse(subject: str, lic: VoiceLicence) -> VoiceLicenceError:
    return VoiceLicenceError(
        f"{subject} is not cleared for commercial use: its licence is {lic.licence} ({lic.source}). "
        "Business posts need a voice whose licence allows commercial use. Pick a voice from the "
        "allowlist (postpilot voice licences), declare a licence you hold in "
        "POSTPILOT_HOME/voice_licences.toml, or pass allow_noncommercial=True only for personal, "
        "non-business use."
    )


def check_voice_licence(
    backend: str, voice: str, home: Path, allow_noncommercial: bool = False
) -> VoiceLicence:
    """Return the licence that clears ``voice`` on ``backend``, or raise with the reason."""
    declared = declared_licences(home)
    model_key = normalise_model(backend)
    voice_model = normalise_model(voice) if voice else ""
    for key in (model_key, voice_model):
        lic = MODEL_LICENCES.get(key)
        if lic is not None and not lic.commercial:
            if allow_noncommercial:
                return lic
            raise _refuse(f"The {key} model", lic)
    if backend == "piper":
        keys = piper_keys(voice)
        for k in keys:
            if k in declared and declared[k].commercial:
                return declared[k]
        for k in keys:
            if k in PIPER_NONCOMMERCIAL:
                if allow_noncommercial:
                    return PIPER_NONCOMMERCIAL[k]
                raise _refuse(f"Piper voice {k}", PIPER_NONCOMMERCIAL[k])
        for k in keys:
            if k in PIPER_COMMERCIAL:
                return PIPER_COMMERCIAL[k]
        name = keys[0] if keys else voice
        unknown = VoiceLicence(name, "unknown", False, "", "not in the allowlist")
        if allow_noncommercial:
            return unknown
        raise VoiceLicenceError(
            f"Piper voice {name} is not on the commercial allowlist, so its licence is unverified "
            "(some Piper voices are non-commercial or have no clear licence). Check its MODEL_CARD "
            "at https://huggingface.co/rhasspy/piper-voices, then declare the licence in "
            "POSTPILOT_HOME/voice_licences.toml, or pass allow_noncommercial=True only for personal use."
        )
    lic = MODEL_LICENCES.get(model_key)
    if lic is not None:
        return lic
    if backend in declared and declared[backend].commercial:
        return declared[backend]
    if allow_noncommercial:
        return VoiceLicence(backend, "unknown", False, "", "not in the allowlist")
    raise VoiceLicenceError(
        f"TTS engine {backend!r} is not on the commercial allowlist, so its licence is unverified. "
        "Declare it in POSTPILOT_HOME/voice_licences.toml with its licence and source, or pass "
        "allow_noncommercial=True only for personal use."
    )


def allowlist() -> list[VoiceLicence]:
    """Every voice and model cleared for commercial use by default."""
    models = [m for m in MODEL_LICENCES.values() if m.commercial]
    return [*models, *sorted(PIPER_COMMERCIAL.values(), key=lambda v: v.key)]


def blocklist() -> list[VoiceLicence]:
    """Known non-commercial voices and models."""
    models = [m for m in MODEL_LICENCES.values() if not m.commercial]
    return [*models, *sorted(PIPER_NONCOMMERCIAL.values(), key=lambda v: v.key)]
