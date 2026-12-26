# VideoFrameSheet

[Русский](README.ru.md)

Build a contact sheet from an explicitly selected local video, using trusted installed FFmpeg and FFprobe on absolute PATH entries (not bundled). No shell, download, audio extraction/playback, uploads, media retrieval or original file changes. Self-contained MP4/MOV/M4V/MKV/WebM/AVI/MPEG/TS/M2TS demuxers only, no playlists; local file/pipe protocol whitelist, MOV external references off; symlinks/reparse points and Windows network paths rejected, file identity rechecked before/after commands. Use only trusted media from a local drive. Limits: 2 GiB source, 8 hours, 24 MP/8192px, 1–12 frames, 1–4 columns, 1–90s per command, bounded pipe output/allocation, single decode/filter thread. Cancel kills the active owned child; no other processes are signalled. Requested timestamps are not verified frame timecodes. Contact sheet caption uses built-in pixel glyphs, no fonts required. Export new-only RGB PNG.

Example: `cargo run --locked --no-default-features -- examples/synthetic-silent.mp4 --timestamps 0.3,1.5 --output new.png` or `--count 8 --start 0 --end 2.9 --cols 3` instead of explicit times. FFmpeg and FFprobe optional for GUI launch but required for actual extraction.

## Build

Stable Rust: `cargo build --release --locked`. Default native egui GUI opens with no arguments. CLI-only: `cargo build --release --locked --no-default-features`. Tests: `cargo test --locked --no-default-features`; fixtures are synthetic and silent where applicable. No source media is overwritten. MIT.

**Native 0.2.0 migration**: the prior Python 0.1.0 implementation remains available for rollback. The new build does not use Python at runtime. Windows runtime and visual GUI testing remain unverified.

[Native 0.2.0 source archive](VideoFrameSheet-0.2.0-native-source.zip)
