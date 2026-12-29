# ruff: noqa: S603, S607 - tests run ffprobe/ffmpeg with fixed argv
import json
import subprocess
import wave

import pytest
from music_helpers import make_clicks, make_cut_video, needs_ffmpeg, use_media

from postpilot.models import Platform, PostDraft
from postpilot.music import match, mix, score
from postpilot.music._ff import MusicError
from postpilot.music.analyze_audio import AudioRhythm, analyze_audio, decode_mono
from postpilot.music.analyze_video import VideoRhythm
from postpilot.music.sources import MusicLibrary, Track
from postpilot.rights.ledger import RightsLedger

np = pytest.importorskip("numpy")


@pytest.fixture
def media(tmp_path, monkeypatch):
    return use_media(tmp_path, monkeypatch)


def rhythm(duration=10.0, cuts=(2.0, 4.0, 6.0, 8.0), climax=6.0, end_card=8.0, fps=25.0, speech=()):
    energy = [0.2] * int(duration / 0.5)
    i = int(climax / 0.5)
    energy[max(0, i - 2):i + 2] = [0.9, 1.0, 1.0, 0.9][: len(energy[max(0, i - 2):i + 2])]
    return VideoRhythm(
        duration=duration, fps=fps, width=320, height=180, has_audio=bool(speech), scene_threshold=0.3,
        cuts=list(cuts), cuts_per_minute=len(cuts) / duration * 60, avg_shot_length=2.0, energy=energy,
        brightness=[0.5] * len(energy), climax=climax, end_card=end_card, speech_regions=list(speech),
    )


@pytest.fixture
def clicks120(media):
    truth = make_clicks(media / "c120.wav", 120, seconds=20.0)
    return truth, analyze_audio(media / "c120.wav")


# ---------------------------------------------------------------- alignment


@needs_ffmpeg
@pytest.mark.parametrize("climax", [6.0, 3.37, 7.92])
def test_alignment_puts_a_downbeat_on_the_climax(clicks120, climax):
    truth, audio = clicks120
    video = rhythm(climax=climax, end_card=9.0)
    al = match.align(audio, video)
    frame = 1.0 / video.fps
    assert al.error_frames <= 1.0
    true_down = min(truth[0::4], key=lambda d: abs(d - al.anchor_track_time))
    assert abs(true_down - al.offset - climax) <= frame
    beats = match.video_beats(audio, al)
    downs = [t for t, d in beats if d]
    assert min(abs(d - climax) for d in downs) <= frame
    # music enters on a bar line, ends on a downbeat at or before the end card, then fades
    assert any(abs(al.segments[0][0] - d) < 1e-3 for d in audio.downbeats)
    assert al.end_hit <= 9.0 + 1e-6
    assert min(abs(al.end_hit - d) for d in downs + [al.music_end]) <= frame
    assert al.music_end <= video.duration and al.fade_out > 0


def test_alignment_loops_short_track_on_bar_lines():
    bar = 2.0
    audio = AudioRhythm(duration=6.5, tempo=120.0, beats=[0.5 * k for k in range(13)],
                        beat_strength=[1.0] * 13, downbeats=[0.0, 2.0, 4.0, 6.0], energy=[0.5] * 13)
    video = rhythm(duration=20.0, climax=13.0, end_card=18.0, cuts=(5.0, 13.0, 18.0))
    al = match.align(audio, video)
    assert al.loops >= 2 and al.error_frames <= 1.0
    assert al.music_start <= bar + 1e-6
    for a, b in al.segments[:-1]:
        assert a in audio.downbeats and b in audio.downbeats
    downs = [t for t, d in match.video_beats(audio, al) if d]
    assert min(abs(d - 13.0) for d in downs) < 1e-3
    assert al.end_hit <= 18.0 and al.music_end <= 20.0
    with pytest.raises(MusicError):
        match.align(AudioRhythm(duration=3, tempo=120, downbeats=[0.0]), video)


def test_alignment_prefers_drop():
    audio = AudioRhythm(duration=60.0, tempo=120.0, beats=[0.5 * k for k in range(120)],
                        beat_strength=[0.5] * 120, downbeats=[2.0 * k for k in range(30)],
                        drops=[32.0], energy=[0.5] * 120)
    al = match.align(audio, rhythm(duration=30.0, climax=21.0, end_card=27.0, cuts=(21.0,)))
    assert al.anchor_kind == "drop" and al.anchor_track_time == 32.0 and al.offset == pytest.approx(11.0)


def test_beat_map_snaps_cuts_to_beats():
    audio = AudioRhythm(duration=30.0, tempo=120.0, beats=[0.5 * k for k in range(60)],
                        beat_strength=[1.0] * 60, downbeats=[2.0 * k for k in range(15)], energy=[0.5] * 60)
    video = rhythm(cuts=(2.04, 3.3, 6.0), climax=6.0, end_card=9.0)
    al = match.align(audio, video)
    entries = match.beat_map(video, audio, al)
    by_cut = {e.cut: e for e in entries}
    assert by_cut[6.0].frames == 0 and by_cut[6.0].on_downbeat
    assert by_cut[2.04].frames == -1 and "earlier" in by_cut[2.04].suggestion
    assert abs(by_cut[3.3].delta) <= 0.25


# ---------------------------------------------------------------- scoring and licence gate


def test_tempo_and_mood_scores():
    assert match.tempo_score(115, 24)[0] == pytest.approx(1.0)
    assert match.tempo_score(58, 24)[0] == pytest.approx(0.9)  # double time fits
    assert match.tempo_score(95, 45)[0] < 0.5
    t = Track(id="a", title="Rise", licence="cc0", tags=["epic", "electronic", "happy"])
    s, hits = match.mood_score(t, "premium, cinematic, tech, uplifting")
    assert hits == ["cinematic", "tech", "uplifting"] and s == pytest.approx(0.75)


def test_licence_gate(media):
    ok, warn, sign = match.licence_gate(Track(id="a", title="a", licence="by", artist="X"), "youtube")
    assert not ok and not sign
    _, warn, sign = match.licence_gate(Track(id="b", title="b", licence="by-sa", artist="X"))
    assert sign and "BY-SA" in warn[0]
    bad, _, _ = match.licence_gate(Track(id="c", title="c", licence="by-nc"))
    assert bad
    local = Track(id="d", title="d", licence="YouTube Audio Library", origin="local",
                  platforms=[Platform.YOUTUBE], source="youtube_audio_library")
    problems, _, _ = match.licence_gate(local, "instagram")
    assert any("ledger" in p for p in problems) and any("youtube only" in p for p in problems)
    rid = RightsLedger().record("d.mp3", "YouTube Audio Library", kind="music", platforms=["youtube"]).id
    local.rights_id = rid
    assert match.licence_gate(local, "youtube")[0] == []
    assert match.licence_gate(local, "instagram")[0]
    RightsLedger().revoke(rid)
    assert any("revoked" in p for p in match.licence_gate(local, "youtube")[0])


def test_choose_best_explains_and_falls_back(media):
    audio = AudioRhythm(duration=40.0, tempo=116.0, beats=[60 / 116 * k for k in range(77)],
                        beat_strength=[1.0] * 77, downbeats=[4 * 60 / 116 * k for k in range(19)],
                        energy=[0.3] * 20 + [1.0] * 10 + [0.3] * 50)
    good = Track(id="g", title="Good", licence="cc0", tags=["cinematic", "electronic", "inspiring"],
                 duration=40.0)
    share = Track(id="s", title="Share", licence="by-sa", artist="A", tags=["cinematic", "tech", "uplifting",
                                                                            "premium"], duration=40.0)
    nc = Track(id="n", title="NC", licence="by-nc", tags=["cinematic"])
    video = rhythm()
    res = match.choose_best([(good, audio), (share, audio), (nc, None)], video, "cinematic, tech, uplifting")
    assert res.best is not None and res.best.track.id == "g"
    assert "Picked 'Good'" in res.explanation and "lands on the climax" in res.explanation
    assert [s.track.id for s in res.refused] == ["n"]
    assert res.best.alignment is not None and res.best.alignment.error_frames <= 1.0
    only_share = match.choose_best([(share, audio)], video, "cinematic")
    assert only_share.best is None and only_share.use_original_score
    assert "original score" in only_share.explanation
    assert match.choose_best([(share, audio)], video, "cinematic", allow_share_alike=True).best is not None
    assert match.choose_best([], video, "x").use_original_score


# ---------------------------------------------------------------- original score


@needs_ffmpeg
def test_score_has_downbeat_on_climax_and_rights_record(media):
    res = score.generate_score(media / "score.wav", duration=20.0, bpm=100, key="D", mood="cinematic",
                               hit_points=[3.0, 7.5], climax=12.4, close=17.0)
    with wave.open(str(res.path)) as w:
        assert w.getnchannels() == 2 and w.getframerate() == 48000
        assert w.getnframes() / w.getframerate() == pytest.approx(20.0, abs=0.01)
    assert any(abs(d - 12.4) < 1e-6 for d in res.downbeats)
    assert res.track.rights_id and RightsLedger().get(res.track.rights_id).kind == "music"
    assert MusicLibrary().get(res.track.id).origin == "score"
    detected = analyze_audio(res.path)
    assert abs(detected.tempo - 100) <= 2
    assert min(abs(d - 12.4) for d in detected.downbeats) < 0.02
    assert detected.drops and abs(detected.drops[0] - 12.4) < 0.02
    with pytest.raises(MusicError):
        score.generate_score(media / "x.wav", duration=0.5)
    with pytest.raises(MusicError):
        score.generate_score(media / "x.wav", duration=5, key="H")
    assert score.mood_from_brief("premium, cinematic, tech, uplifting") == "cinematic"
    assert score.mood_from_brief("calm ambient") == "calm"


# ---------------------------------------------------------------- mixing


def test_duck_expression_and_filtergraph():
    expr = mix.duck_expression([(3.0, 5.0), (5.2, 6.0), (9.0, 9.5)], duck_db=-12.0)
    assert expr.startswith("1-0.7488*max(") and "(t-2.75)/0.25" in expr and "(6.25-t)" in expr
    assert mix.duck_expression([]) == "1"
    al = match.Alignment(offset=10.0, anchor_track_time=16.0, anchor_kind="downbeat", climax=6.0,
                         music_start=0.5, trim_start=10.5, segments=[(10.5, 14.5), (12.5, 14.5)], loops=1,
                         end_hit=8.0, fade_in=0.02, fade_out_start=8.0, fade_out=1.0, music_end=9.0, fps=25.0,
                         error_frames=0.0)
    graph, mode = mix.build_filtergraph(10.0, True, al, [(3.0, 5.0)], duck_db=-12)
    assert mode == "regions"
    assert "volume='1-0.7488*clip(" in graph and ":eval=frame" in graph
    assert "asplit=2" in graph and "concat=n=2:v=0:a=1" in graph and "adelay=500:all=1" in graph
    assert "loudnorm=I=-14.0" in graph and "amix=inputs=2" in graph
    graph2, mode2 = mix.build_filtergraph(10.0, True, None, [], duck="auto")
    assert mode2 == "sidechain" and "sidechaincompress" in graph2
    graph3, mode3 = mix.build_filtergraph(10.0, False, None, [], duck="auto")
    assert mode3 == "none" and "apad" in graph3


def _codec(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=codec_name,nb_frames", "-of", "json", str(path)], capture_output=True,
                         text=True, check=True)
    return json.loads(out.stdout)["streams"][0]


@needs_ffmpeg
def test_mix_aligns_ducks_levels_and_copies_video(media):
    video = make_cut_video(media / "cuts.mp4")
    truth = make_clicks(media / "c120.wav", 120, seconds=24.0)
    sc = score.generate_score(media / "bed.wav", duration=24.0, bpm=120, mood="uplifting", climax=14.0,
                              record_rights=False)
    from postpilot.music.analyze_video import analyze_video

    vr = analyze_video(video, climax=6.0)
    audio = analyze_audio(media / "c120.wav")
    al = match.align(audio, vr)
    out = mix.mix_music(video, media / "c120.wav", media / "mixed.mp4", alignment=al,
                        speech_regions=vr.speech_regions)
    assert out.duck_mode == "regions" and out.ducked_regions == [vr.speech_regions[0]]
    assert out.video_copied and _codec(out.path)["codec_name"] == "h264"
    # A click must sound at the climax, within one frame.
    y = decode_mono(out.path)
    sr = 22050
    env = np.abs(y)
    window = env[int(5.8 * sr):int(6.2 * sr)]
    first = np.flatnonzero(window > 0.5 * window.max())[0] / sr + 5.8
    assert abs(first - 6.0) <= 1.0 / 25.0
    assert truth  # click track used as the music
    # Loudness of a musical bed lands near -14 LUFS.
    leveled = mix.mix_music(video, sc.path, media / "leveled.mp4", speech_regions=[])
    assert leveled.measured_lufs is not None and abs(leveled.measured_lufs - (-14.0)) <= 1.0
    with pytest.raises(MusicError):
        mix.mix_music(video, sc.path, video)


def test_attach_music_credits_and_rights(media):
    t = Track(id="ov-1", title="Rise", artist="Ann", licence="by", licence_version="4.0",
              licence_url="https://creativecommons.org/licenses/by/4.0/",
              attribution_text='"Rise" by Ann is licensed under CC BY 4.0.', attribution_required=True,
              rights_id="r-1234abcd", content_id_risk="Medium: something")
    yt = mix.attach_music(PostDraft(platform=Platform.YOUTUBE, text="Our new install."), t)
    assert yt.text.endswith('Music: "Rise" by Ann is licensed under CC BY 4.0.')
    assert yt.rights_ids == ["r-1234abcd"] and yt.extra["music"]["track_id"] == "ov-1"
    assert any("Content ID" in s for s in yt.manual_steps)
    again = mix.attach_music(yt, t)
    assert again.text.count("Music:") == 1 and again.rights_ids == ["r-1234abcd"]
    x = mix.attach_music(PostDraft(platform=Platform.X, text="Hi"), t)
    assert 'Music: "Rise" by Ann (CC BY 4.0) https://creativecommons.org/licenses/by/4.0/' in x.text
    cc0 = Track(id="c", title="Free", licence="cc0", rights_id="r-1")
    assert mix.attach_music(PostDraft(platform=Platform.YOUTUBE, text="A"), cc0).text == "A"
    with pytest.raises(MusicError):
        mix.attach_music(PostDraft(platform=Platform.YOUTUBE), Track(id="z", title="z", licence="cc0"))


# ---------------------------------------------------------------- montage


def test_montage_cut_times_are_frame_exact():
    beats = [0.3 + 0.5 * k for k in range(20)]
    cuts = match.montage_cut_times(beats, 3, 2, 30.0)
    assert cuts == [0.0, 1.0, 2.0, 3.0]
    odd = match.montage_cut_times([0.513 * k for k in range(20)], 2, 3, 25.0)
    assert all(abs(c * 25 - round(c * 25)) < 1e-6 for c in odd)
    with pytest.raises(MusicError):
        match.montage_cut_times(beats, 15, 2, 30.0)


@needs_ffmpeg
def test_beat_sync_montage_renders(media):
    clip = make_cut_video(media / "clip.mp4", with_speech=False)
    make_clicks(media / "m.wav", 100, seconds=20.0)
    res = match.beat_sync_montage([clip, clip, clip], media / "m.wav", media / "montage.mp4",
                                  beats_per_clip=2)
    assert res.cut_times[-1] == pytest.approx(3 * 2 * 0.6, abs=0.05)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(res.path)], capture_output=True, text=True, check=True)
    assert float(out.stdout) == pytest.approx(res.cut_times[-1], abs=0.08)
