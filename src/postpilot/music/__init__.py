"""Rights-safe background music: search, analysis, matching to the edit, original scores and mixing.

* :mod:`postpilot.music.sources` - Openverse search (CC0, PDM, CC BY, CC BY-SA only) and a local
  library of tracks you licensed yourself (YouTube Audio Library, Pixabay Music...), each one
  written to the rights ledger.
* :mod:`postpilot.music.analyze_video` - cuts, pacing, motion energy, brightness, climax and
  speech regions of a video.
* :mod:`postpilot.music.analyze_audio` - tempo, beats, bars, onsets, energy and drops of a track.
* :mod:`postpilot.music.match` - scores tracks against a video and a brief, aligns a downbeat or
  drop with the climax, and builds a beat map for the editor.
* :mod:`postpilot.music.score` - a procedurally generated original score (zero licence risk).
* :mod:`postpilot.music.mix` - lays the music under the video with ducking and -14 LUFS loudness.
"""
