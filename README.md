# VideoFrameSheet

**Preview 0.1.0** — [Download the complete source tree (ZIP)](VideoFrameSheet-0.1.0-source.zip). Extract the archive before running the instructions below. The package includes tests and all nested files.


[Русский README](README.ru.md)

Create a compact PNG contact sheet of still frames from a video file you explicitly select on your own computer. Choose an interval or enter requested timestamps (1–12 frames). Native desktop preview; no video player, no audio playback or audio extraction, no network download, no uploads, no account, no telemetry. The source video is never changed.

## Run

Python 3.10+ and Pillow. Desktop mode uses native Tkinter (typically included with Windows Python; Linux may require Tk separately).

```powershell
python -m pip install -r requirements.txt
python videoframesheet_gui.py
```

Windows users with working Python file associations can also double-click `VideoFrameSheet.pyw` after installing the requirements. Or `python -m pip install .` exposes `videoframesheet` and `videoframesheet-gui`. On Linux/macOS, substitute `python3` if needed.

FFmpeg and FFprobe are **not bundled**. They are required only to inspect/extract frames; install trusted versions from [FFmpeg's official download information](https://ffmpeg.org/download.html) separately and make both available on PATH. The app reports missing tools without installing anything. Tested with FFmpeg/FFprobe 7.1.6. Installing dependencies may require a package source; probing and frame extraction operate locally.

## Create a frame sheet

1. Click **Choose video** and choose a regular self-contained local video file. FFprobe reads selected video stream dimensions and duration; no viewer opens.
2. Select **Evenly spaced interval**, enter optional start/end (empty end uses probed duration), and 1–12 frames. Times are the midpoint of each equal-sized interval so the end-of-file timestamp is avoided. Or select **Custom timestamps** and enter 1–12 comma-separated times. Values may be seconds (`2.5`), `MM:SS` or `HH:MM:SS`. Requested times must be below the probed duration.
3. Choose 1–4 columns and click **Create still sheet**. Each frame is extracted as a still PNG through a local process pipe, then placed into the sheet without cropping. Captions label **requested** seek times, not exact decoded presentation timestamps; frame sampling depends on the container, rotation and decoder.
4. Click **Export new PNG** to save the generated sheet. It creates a new file, never overwriting an existing file or the original video. Changing time settings clears an old sheet. Cancel stops local commands; a file operation already writing may finish first.

## CLI

```powershell
python videoframesheet.py local-video.mp4 --count 6 --start 0 --end 00:01:00 --cols 3 --output preview.png
python videoframesheet.py local-video.mp4 --timestamps "0.25,1.5,00:00:02.500" --output selected-stills.png
python videoframesheet.py local-video.mp4 --count 8 --timeout 25 --output sheet.png
python videoframesheet.py --gui local-video.mp4
```

Use either `--timestamps` or `--count`/`--start`/`--end`, not both. `--count` defaults to 8, start to 0, end to the probed duration. `--timeout` is 1–90 seconds per FFprobe/FFmpeg command, default 25. Output contains exactly the requested number of stills if successful; an unavailable frame fails the operation rather than silently presenting a wrong frame. Only new `.png` output.

## Limits and safety

- Supported file extensions: MP4/MOV/M4V (MOV demuxer), MKV/WebM (Matroska), AVI, MPG/MPEG, TS/M2TS. Must be a regular selected file, not a symlink/junction/device, and not a URL, playlist or manifest. Windows UNC/mapped network drives are refused; select files on local storage (OS-level remote mounts cannot universally be detected by the app).
- The video file is limited to 2 GiB and 8 hours, probed dimensions to 24 megapixels / 8192 px per side. Unknown duration, dimensions or usable non-cover-art video stream fail clearly. Sampling is capped at 12 frames, each output frame at 960×540 pixels, contact sheet at 6 megapixels. The decoder uses bounded single-thread options and one video frame per invocation, subprocess timeouts, a limited probe budget and cooperative cancellation. This is not a strict OS resource sandbox or malicious-file parser.
- FFprobe selects `V:0` (video stream excluding attached cover art) and only the specified dimensions/duration/index fields are requested. FFmpeg explicitly maps that video stream with `-frames:v 1 -an -sn -dn`, no audio extraction, playback, subtitles, or external players. Container parsing may still inspect internal container structures.
- Calls pass argv directly, with no shell. Expected self-contained demuxer is forced, FFmpeg protocol whitelist allows local `file,pipe` only; MOV external data references and absolute aliases are explicitly disabled. No network URL is fetched. Use trusted modern installed FFmpeg/FFprobe and stable media files; files changing during operations are rejected. The app is not a malicious-media sandbox; keep dependencies updated.
- Full metadata from the video is not copied. The exported sheet is new RGB pixels only, with requested timestamp captions (not the source filename). Visible personal details in frames remain visible; inspect before sharing. No secure deletion or redaction. Source video is read-only. Export errors may leave an incomplete PNG at the newly requested destination; do not share after an export error.
- Seeking is approximate; variable-frame-rate content, keyframes, metadata duration and method can influence the returned still. The app does not claim exact source PTS or forensic video analysis. No audio is copied into any output.

## Synthetic demo and tests

`examples/synthetic-silent.mp4` is a three-second procedural test pattern generated locally by `examples/generate_demo.py` using FFmpeg's `testsrc2` source. The fixture has exactly one video stream and no audio stream, no third-party media or personal data. The generator requires local FFmpeg and refuses overwrite.

```sh
python videoframesheet.py examples/synthetic-silent.mp4 --count 3 --output demo.png
python -m unittest discover -s tests -v
```

Expected: three requested times 0.500, 1.500 and 2.500 seconds, 1132×274 sheet. Real integration tests are skipped if optional engines are absent. GUI source compile-checked, but live Tk and Windows runtime still require independent display verification. MIT license; Pillow and optional FFmpeg/FFprobe are separately licensed.
