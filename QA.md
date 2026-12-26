# QA — v0.1.0

Verified on Linux, Python 3.12.16, Pillow 13.0.0, installed FFmpeg/FFprobe 7.1.6:

- 13/13 unittest checks passed, including timestamp parsing and bounds, midpoint sampling, explicit order/count, local file constraints, missing tools, symlink rejection, forced demuxer/protocol whitelist/no-audio command assertions, probe dimensions/duration errors, source-change rejection, sheet pixel geometry and metadata-free collision-safe output, cancellation kill/reap, real bounded subprocess timeout, and real synthetic FFmpeg/FFprobe and CLI tests.
- Generated an artificial silent 3-second MP4 with FFmpeg `testsrc2`, verified FFprobe reports exactly one `video` stream and no audio stream. Actual 320×200 frames at distinct requested times differ; source SHA-256 unchanged. Actual contact-sheet CLI: 3 requested stills at .500, 1.500, 2.500 s, 1132×274 RGB PNG. No third-party video, music, audio extraction or personal data used.
- Pure-Python wheel built and installed in isolated temporary target; installed CLI created a two-frame RGB contact sheet using actual FFmpeg/FFprobe.
- Native Tk GUI includes explicit file select/re-probe, even interval or ordered timestamp input, frame/column controls, cancellable local worker, contact-sheet preview and new-only PNG export. Source compile check passed. Headless cloud display unavailable: **live GUI interaction and actual Windows runtime not yet tested**. No standalone EXE claim; `.pyw` opens via an installed Python.

Manual desktop acceptance (with trusted installed FFmpeg/FFprobe):

1. Open synthetic-silent.mp4; verify duration 3 s, dimensions 320×200, no playback. Choose three even frames and verify requested times.
2. Switch to custom timestamps, enter `2.5,0.3,1.5`; check visual order/captions. Try impossible duration and confirm validation.
3. Export PNG, inspect metadata and original checksum; existing destinations must remain unchanged.
4. Start bounded extraction, cancel/close, verify no new output or orphaned child process. Confirm absence of audio in every delivered sheet; source fixture is silent.
