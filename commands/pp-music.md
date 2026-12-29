---
description: "Find rights-safe background music for a video, fit it to the cuts, climax and end card, or write an original score, then mix it at -14 LUFS with a beat map for the editor."
argument-hint: "<video path> [mood words, e.g. premium, cinematic, tech, uplifting] [platforms]"
allowed-tools: Read, Glob, Grep, mcp__plugin_postpilot360_postpilot__music_search, mcp__plugin_postpilot360_postpilot__music_fetch, mcp__plugin_postpilot360_postpilot__music_import, mcp__plugin_postpilot360_postpilot__music_library, mcp__plugin_postpilot360_postpilot__music_analyze_video, mcp__plugin_postpilot360_postpilot__music_analyze_audio, mcp__plugin_postpilot360_postpilot__music_match, mcp__plugin_postpilot360_postpilot__music_score, mcp__plugin_postpilot360_postpilot__music_mix, mcp__plugin_postpilot360_postpilot__music_credit, mcp__plugin_postpilot360_postpilot__music_montage, mcp__plugin_postpilot360_postpilot__qa_check
---
# Music for a video

Target: $ARGUMENTS

Use agent `postpilot360:music-supervisor` with skills `postpilot360:music-selection` and `postpilot360:beat-sync-edit`.

1. **Read the edit**: `music_analyze_video(video)`. Show the cut times, cuts per minute, climax and end card, and ask the user to confirm the climax if it looks wrong.
2. **Shortlist**: `music_search(brief)`; library tracks first. `music_fetch` three to five Openverse tracks (CC0, PDM, CC BY; CC BY-SA only if the user accepts that the video becomes BY-SA).
3. **Match**: `music_match(video, brief, platform)` for the strictest target platform. Show the pick, its reasons, refused tracks with reasons, and the beat map.
4. **Fallback**: if nothing scores 0.45 or more, or the item is for a client channel or a paid ad, run `music_score(video_path=video, brief=..., out_path=...)` instead.
5. **Mix**: `music_mix(video, track_id=..., out_path=...)`. Report the alignment (`error_frames` 0 or 1), ducking mode and loudness (-14 LUFS plus or minus 1 LU).
6. **Paperwork**: `music_credit(track_id, platform)` for each platform; hand the credit line and `rights_id` to `publishing-manager` for `queue_submit`. Note the Content ID risk.
7. Hand the beat map to `video-editor`; if cuts move, run steps 1, 3 and 5 again.

Files are written inside the allowed media folders. This command queues nothing and publishes nothing.
