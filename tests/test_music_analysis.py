import pytest
from music_helpers import CUT_TIMES, SPEECH, make_clicks, make_cut_video, needs_ffmpeg, use_media

from postpilot.music import analyze_audio as aa
from postpilot.music import analyze_video as av
from postpilot.music._ff import MusicError

np = pytest.importorskip("numpy")


@pytest.fixture
def media(tmp_path, monkeypatch):
    return use_media(tmp_path, monkeypatch)


@needs_ffmpeg
def test_cuts_pacing_climax_and_speech(media):
    video = make_cut_video(media / "cuts.mp4")
    r = av.analyze_video(video)
    assert len(r.cuts) == len(CUT_TIMES)
    for found, true in zip(r.cuts, CUT_TIMES, strict=True):
        assert abs(found - true) <= 0.1
    assert r.cuts_per_minute == pytest.approx(24.0, abs=0.5)
    assert r.avg_shot_length == pytest.approx(2.0, abs=0.1)
    assert len(r.shot_lengths) == 5 and r.pacing_label() == "brisk"
    assert r.end_card == pytest.approx(8.0, abs=0.1)
    assert 1.5 <= r.climax < r.end_card
    assert len(r.energy) == 20 and all(0.0 <= e <= 1.0 for e in r.energy)
    assert len(r.brightness) == 20 and max(r.brightness) > 0.1
    assert len(r.speech_regions) == 1
    a, b = r.speech_regions[0]
    assert abs(a - SPEECH[0]) <= 0.1 and abs(b - SPEECH[1]) <= 0.1


@needs_ffmpeg
def test_overrides_and_silent_video(media):
    video = make_cut_video(media / "silent.mp4", with_speech=False)
    r = av.analyze_video(video, climax=5.5, end_card=9.0)
    assert r.climax == 5.5 and r.climax_reason == "set by the editor" and r.end_card == 9.0
    assert r.speech_regions == [] and not r.has_audio
    with pytest.raises(MusicError):
        av.analyze_video(video, climax=99.0)
    with pytest.raises(MusicError):
        av.detect_cuts(video, threshold=1.5)


def test_speech_from_silences():
    assert av.speech_from_silences([(0.0, 3.0), (5.0, 10.0)], 10.0) == [(3.0, 5.0)]
    assert av.speech_from_silences([], 4.0) == [(0.0, 4.0)]
    assert av.speech_from_silences([(1.0, 1.1), (2.0, 4.0)], 4.0) == [(0.0, 2.0)]


def test_find_climax_snaps_to_cut_before_end_card():
    energy = [0.1] * 10 + [0.9, 1.0, 0.8] + [0.2] * 7
    climax, peak, _, reason = av.find_climax(energy, [5.8, 9.0], 10.0, before=9.0)
    assert climax == 5.8 and "snapped" in reason and peak == pytest.approx(5.75, abs=0.5)


def test_paths_outside_allowed_are_refused(media, tmp_path_factory):
    with pytest.raises(PermissionError):
        av.analyze_video(tmp_path_factory.mktemp("x") / "v.mp4")


@needs_ffmpeg
@pytest.mark.parametrize("bpm", [90, 100, 120, 128, 140])
def test_tempo_and_beats_on_click_tracks(media, bpm):
    truth = make_clicks(media / f"c{bpm}.wav", bpm)
    r = aa.analyze_audio(media / f"c{bpm}.wav", backend="numpy")
    assert r.backend == "numpy"
    assert abs(r.tempo - bpm) <= 2.0
    assert len(r.beats) == len(truth)
    assert max(min(abs(b - t) for t in truth) for b in r.beats) < 0.01
    true_downbeats = truth[0::4]
    assert max(min(abs(d - t) for t in true_downbeats) for d in r.downbeats) < 0.01
    assert r.bar_length == pytest.approx(4 * 60.0 / bpm, rel=0.02)


def test_numpy_backend_on_samples_with_tempo_change_in_octave():
    sr = aa.SR
    y = np.zeros(sr * 12)
    period = 60.0 / 75.0
    t = 0.5
    while t < 11.5:
        n = int(t * sr)
        y[n:n + 300] += np.hanning(600)[300:] * 0.8
        t += period
    r = aa.analyze_samples(y, sr, backend="numpy")
    assert abs(r.tempo - 75.0) <= 2.0


def test_librosa_backend_requires_librosa(monkeypatch):
    monkeypatch.setattr(aa, "_librosa", lambda: None)
    with pytest.raises(ImportError):
        aa.analyze_samples(np.zeros(aa.SR * 2), aa.SR, backend="librosa")


def test_drops_found_on_loudness_jump():
    sr = aa.SR
    y = np.zeros(sr * 16)
    period = 0.5
    for k in range(32):
        n = int((k * period) * sr)
        amp = 0.15 if k < 16 else 0.9
        y[n:n + 400] += amp * np.hanning(800)[400:]
        if k >= 16:
            y[n:n + 4000] += 0.2 * np.sin(2 * np.pi * 60 * np.arange(4000) / sr)
    r = aa.analyze_samples(y, sr, backend="numpy")
    assert r.drops and abs(r.drops[0] - 8.0) < 0.05
    assert any(abs(d - 8.0) < 0.05 for d in r.downbeats)
