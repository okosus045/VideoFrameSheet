# Verification — Rust 0.2.0

- Actual CLI-only locked tests: 9/9 passed, including installed trusted FFmpeg/FFprobe on synthetic silent local video, genuine frame extraction, PNG export and no-overwrite, subprocess timeout and output overflow bounds.
- Actual default-feature locked cargo check and cargo build passed. Linked binary reports 0.2.0 and produces real local synthetic sheet. Original Python CLI and native Rust CLI stdout exactly match for the explicit two-frame sample; sheet dimensions match, Rust PNG has no metadata. Captions and resampling intentionally differ visually.
- Actual GUI entrypoint clean exit 2 due to absent DISPLAY/Wayland socket. No visual or Windows runtime verification claimed.
- No audio extraction or playback, external media, originals modified, network or publication.
