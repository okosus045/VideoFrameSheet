use image::{GenericImage, ImageDecoder, ImageEncoder, Rgb, RgbImage};
use std::{
    fs::{self, Metadata, OpenOptions},
    io::{Cursor, Read},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};
pub type Result<T> = std::result::Result<T, String>;
const MAX_DURATION: f64 = 28800.;
const MAX_PIXELS: u64 = 24_000_000;
pub fn parse_time(s: &str) -> Result<f64> {
    let p: Vec<_> = s.trim().split(':').collect();
    if p.is_empty() || p.len() > 3 {
        return Err("Use seconds or MM:SS / HH:MM:SS".into());
    }
    let last = p[p.len() - 1];
    let digits = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit());
    let mut fractional = last.split('.');
    if !digits(fractional.next().unwrap_or(""))
        || fractional.next().is_some_and(|x| !digits(x))
        || fractional.next().is_some()
    {
        return Err("Invalid timestamp".into());
    }
    let sec = last.parse::<f64>().map_err(|_| "Invalid timestamp")?;
    let mut v = sec;
    if p.len() > 1 {
        if sec >= 60. {
            return Err("Invalid clock seconds".into());
        }
        for (i, s) in p[..p.len() - 1].iter().rev().enumerate() {
            if !digits(s) {
                return Err("Invalid timestamp".into());
            }
            let n = s.parse::<u64>().map_err(|_| "Invalid timestamp")?;
            if p.len() == 3 && i == 0 && n >= 60 {
                return Err("Invalid clock minutes".into());
            }
            v += n as f64 * 60f64.powi(i as i32 + 1);
        }
    }
    if !v.is_finite() || !(0. ..=MAX_DURATION).contains(&v) {
        return Err("Timestamp outside supported 0–8 hour range".into());
    }
    Ok(v)
}
pub fn display_time(v: f64) -> String {
    let ms = (v * 1000.).round_ties_even() as u64;
    format!(
        "{:02}:{:02}:{:02}.{:03}",
        ms / 3_600_000,
        ms / 60_000 % 60,
        ms / 1000 % 60,
        ms % 1000
    )
}
pub fn even_times(d: f64, n: usize, start: f64, end: Option<f64>) -> Result<Vec<f64>> {
    let end = end.unwrap_or(d);
    if n == 0
        || n > 12
        || !d.is_finite()
        || d > MAX_DURATION
        || !start.is_finite()
        || !end.is_finite()
        || start < 0.
        || start >= end
        || end > d
    {
        return Err("Choose 1–12 frames and nonempty interval within duration".into());
    }
    Ok((0..n)
        .map(|i| start + (i as f64 + 0.5) * (end - start) / n as f64)
        .collect())
}
pub fn explicit_times(d: f64, s: &str) -> Result<Vec<f64>> {
    let t: Vec<f64> = s.split(',').map(parse_time).collect::<Result<_>>()?;
    if t.is_empty()
        || t.len() > 12
        || !d.is_finite()
        || d <= 0.
        || d > MAX_DURATION
        || t.iter().any(|&v| v >= d)
    {
        return Err("Choose 1–12 timestamps below duration".into());
    }
    Ok(t)
}
fn real(m: &Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if m.file_attributes() & 0x400 != 0 {
            return false;
        }
    }
    !m.file_type().is_symlink()
}
fn identity(m: &Metadata) -> Vec<u64> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        vec![
            m.dev(),
            m.ino(),
            m.len(),
            m.mtime() as u64,
            m.mtime_nsec() as u64,
        ]
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        vec![
            m.file_size(),
            m.last_write_time(),
            m.creation_time(),
            m.file_attributes() as u64,
        ]
    }
    #[cfg(not(any(unix, windows)))]
    {
        vec![
            m.len(),
            m.modified()
                .ok()
                .and_then(|x| x.duration_since(std::time::UNIX_EPOCH).ok())
                .map(|x| x.as_nanos() as u64)
                .unwrap_or(0),
        ]
    }
}
fn network(p: &Path) -> bool {
    let s = p.to_string_lossy();
    if s.starts_with("//") || s.starts_with("\\\\") {
        return true;
    }
    #[cfg(windows)]
    {
        use std::os::windows::ffi::OsStrExt;
        #[link(name = "kernel32")]
        unsafe extern "system" {
            fn GetDriveTypeW(root: *const u16) -> u32;
        }
        let Some(root) = p.ancestors().last() else {
            return true;
        };
        let mut w: Vec<u16> = root.as_os_str().encode_wide().collect();
        w.push(0);
        if unsafe { GetDriveTypeW(w.as_ptr()) } == 4 {
            return true;
        }
    }
    false
}
pub fn local_file(path: &Path) -> Result<(PathBuf, &'static str, Vec<u64>)> {
    if network(path) {
        return Err("Network paths not supported".into());
    }
    let demuxer = match path
        .extension()
        .and_then(|x| x.to_str())
        .unwrap_or("")
        .to_ascii_lowercase()
        .as_str()
    {
        "mp4" | "mov" | "m4v" => "mov",
        "mkv" | "webm" => "matroska",
        "avi" => "avi",
        "mpg" | "mpeg" => "mpeg",
        "ts" | "m2ts" => "mpegts",
        _ => return Err("Use a supported self-contained local video container".into()),
    };
    let meta = fs::symlink_metadata(path).map_err(|_| "Cannot read selected local video")?;
    if !meta.is_file() || !real(&meta) || meta.len() > 2 * 1024u64.pow(3) || meta.len() == 0 {
        return Err("Select nonempty regular video up to 2 GiB".into());
    }
    let absolute = std::path::absolute(path).map_err(|_| "Invalid path")?;
    for a in absolute.ancestors() {
        if !fs::symlink_metadata(a).is_ok_and(|m| real(&m)) {
            return Err("Linked or changed path".into());
        }
    }
    let p = fs::canonicalize(path).map_err(|_| "Invalid path")?;
    #[cfg(windows)]
    let p = {
        let s = p.to_string_lossy();
        if let Some(rest) = s.strip_prefix(r"\\?\") {
            PathBuf::from(rest)
        } else {
            p
        }
    };
    if network(&p) {
        return Err("Network paths not supported".into());
    }
    let confirmed = fs::symlink_metadata(&p).map_err(|_| "Video changed")?;
    if !confirmed.is_file() || !real(&confirmed) || identity(&confirmed) != identity(&meta) {
        return Err("Video path changed since selection".into());
    }
    Ok((p, demuxer, identity(&meta)))
}
fn engine(name: &str) -> Result<PathBuf> {
    let path = std::env::var_os("PATH").ok_or("Install trusted FFmpeg and FFprobe on PATH")?;
    let executable = if cfg!(windows) {
        format!("{name}.exe")
    } else {
        name.into()
    };
    for dir in std::env::split_paths(&path) {
        if !dir.is_absolute() || network(&dir) {
            continue;
        }
        let p = dir.join(&executable);
        if p.is_file() {
            let p = fs::canonicalize(p).map_err(|_| "Cannot resolve installed engine")?;
            return Ok(p);
        }
    }
    Err("Install trusted FFmpeg and FFprobe on PATH (not bundled)".into())
}
pub fn engines() -> Result<(PathBuf, PathBuf)> {
    Ok((engine("ffmpeg")?, engine("ffprobe")?))
}
fn cancelled(c: &AtomicBool) -> Result<()> {
    if c.load(Ordering::Relaxed) {
        Err("Cancelled".into())
    } else {
        Ok(())
    }
}
pub fn run_pipe(mut command: Command, timeout: u64, c: &AtomicBool, cap: usize) -> Result<Vec<u8>> {
    if !(1..=90).contains(&timeout) || cap == 0 || cap > 8 * 1024 * 1024 {
        return Err("Invalid timeout/output bound".into());
    }
    cancelled(c)?;
    command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command
        .spawn()
        .map_err(|_| "Could not launch trusted local video tool")?;
    let mut pipe = child.stdout.take().ok_or("Missing stdout pipe")?;
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut b = Vec::new();
        let reply = pipe
            .by_ref()
            .take(cap as u64 + 1)
            .read_to_end(&mut b)
            .map_err(|_| "Could not read local tool output".to_string())
            .and_then(|_| {
                if b.len() > cap {
                    Err("Local video command exceeded bounded output limit".into())
                } else {
                    Ok(b)
                }
            });
        let _ = tx.send(reply);
    });
    let start = Instant::now();
    let mut data = None;
    let mut status = None;
    let r = loop {
        if c.load(Ordering::Relaxed) {
            break Err("Cancelled".into());
        }
        if start.elapsed() >= Duration::from_secs(timeout) {
            break Err("Local video command timed out".into());
        }
        if data.is_none() {
            match rx.try_recv() {
                Ok(Ok(b)) => data = Some(b),
                Ok(Err(e)) => break Err(e),
                Err(mpsc::TryRecvError::Disconnected) => break Err("Could not read output".into()),
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        if status.is_none() {
            match child.try_wait() {
                Ok(s) => status = s,
                Err(_) => break Err("Cannot check local tool".into()),
            }
        }
        if let (Some(s), Some(_)) = (status, data.as_ref()) {
            if s.success() {
                break Ok(data.take().unwrap());
            }
            break Err(format!("Local video command failed ({s})"));
        }
        std::thread::sleep(Duration::from_millis(20));
    };
    if status.is_none() {
        let _ = child.kill();
        let _ = child.wait();
    }
    r
}
fn input(c: &mut Command, demuxer: &str) {
    c.args([
        "-protocol_whitelist",
        "file,pipe",
        "-f",
        demuxer,
        "-probesize",
        "8388608",
        "-analyzeduration",
        "5000000",
    ]);
    if demuxer == "mov" {
        c.args(["-enable_drefs", "0", "-use_absolute_path", "0"]);
    }
}
#[derive(Debug, Clone)]
pub struct VideoInfo {
    pub path: PathBuf,
    pub demuxer: &'static str,
    ident: Vec<u64>,
    pub duration: f64,
    pub width: u32,
    pub height: u32,
    pub stream: u64,
}
impl VideoInfo {
    pub fn verify(&self) -> Result<()> {
        let (p, d, i) = local_file(&self.path)?;
        if p != self.path || d != self.demuxer || i != self.ident {
            return Err("Video changed during processing; reselect".into());
        }
        Ok(())
    }
}
pub fn probe(path: &Path, timeout: u64, c: &AtomicBool) -> Result<VideoInfo> {
    let (p, d, ident) = local_file(path)?;
    let (_, engine) = engines()?;
    let mut cmd = Command::new(engine);
    cmd.args(["-v", "error", "-max_alloc", "134217728"]);
    input(&mut cmd, d);
    cmd.args([
        "-select_streams",
        "V:0",
        "-show_entries",
        "stream=index,width,height,duration:format=duration",
        "-of",
        "json",
        "-i",
    ])
    .arg(&p);
    let b = run_pipe(cmd, timeout, c, 256 * 1024)?;
    let j: serde_json::Value = serde_json::from_slice(&b).map_err(|_| "Invalid probe result")?;
    let s = &j["streams"][0];
    let width = s["width"].as_u64().ok_or("Missing width")?;
    let height = s["height"].as_u64().ok_or("Missing height")?;
    let stream = s["index"].as_u64().ok_or("Missing video stream")?;
    let positive = |x: &serde_json::Value| {
        x.as_f64()
            .or_else(|| x.as_str().and_then(|s| s.parse().ok()))
            .filter(|v| v.is_finite() && *v > 0.)
    };
    let duration = [positive(&s["duration"]), positive(&j["format"]["duration"])]
        .into_iter()
        .flatten()
        .reduce(f64::min)
        .ok_or("No usable duration")?;
    if width == 0
        || height == 0
        || width > 8192
        || height > 8192
        || width * height > MAX_PIXELS
        || duration > MAX_DURATION
    {
        return Err("Video exceeds dimension/duration limits".into());
    }
    let info = VideoInfo {
        path: p,
        demuxer: d,
        ident,
        duration,
        width: width as u32,
        height: height as u32,
        stream,
    };
    info.verify()?;
    Ok(info)
}
pub fn extract(info: &VideoInfo, t: f64, timeout: u64, c: &AtomicBool) -> Result<RgbImage> {
    if !t.is_finite() || t < 0. || t >= info.duration {
        return Err("Timestamp must be below duration".into());
    }
    info.verify()?;
    cancelled(c)?;
    let (engine, _) = engines()?;
    let ratio = 1f64
        .min(960. / info.width as f64)
        .min(540. / info.height as f64);
    let w = (info.width as f64 * ratio).round().max(1.) as u32;
    let h = (info.height as f64 * ratio).round().max(1.) as u32;
    let mut cmd = Command::new(engine);
    cmd.args([
        "-hide_banner",
        "-v",
        "error",
        "-nostdin",
        "-max_alloc",
        "134217728",
        "-filter_threads",
        "1",
        "-filter_complex_threads",
        "1",
        "-threads",
        "1",
        "-max_pixels",
        "24000000",
    ]);
    input(&mut cmd, info.demuxer);
    cmd.args(["-ss", &format!("{t:.6}"), "-i"])
        .arg(&info.path)
        .args([
            "-map",
            &format!("0:{}", info.stream),
            "-frames:v",
            "1",
            "-an",
            "-sn",
            "-dn",
            "-vf",
            &format!("scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1"),
            "-threads",
            "1",
            "-f",
            "image2pipe",
            "-c:v",
            "png",
            "pipe:1",
        ]);
    let b = run_pipe(cmd, timeout, c, 8 * 1024 * 1024)?;
    info.verify()?;
    cancelled(c)?;
    let mut r = image::ImageReader::with_format(Cursor::new(b), image::ImageFormat::Png);
    let mut l = image::Limits::default();
    l.max_image_width = Some(960);
    l.max_image_height = Some(540);
    l.max_alloc = Some(8 * 1024 * 1024);
    r.limits(l);
    let d = r.into_decoder().map_err(|_| "Invalid PNG frame")?;
    let (w, h) = d.dimensions();
    if w == 0 || h == 0 || w > 960 || h > 540 {
        return Err("Unexpected frame dimensions".into());
    }
    Ok(image::DynamicImage::from_decoder(d)
        .map_err(|_| "Invalid PNG frame")?
        .to_rgb8())
}
fn glyph(c: char) -> [u8; 7] {
    match c {
        '0' => [14, 17, 19, 21, 25, 17, 14],
        '1' => [4, 12, 4, 4, 4, 4, 14],
        '2' => [14, 17, 1, 2, 4, 8, 31],
        '3' => [30, 1, 1, 14, 1, 1, 30],
        '4' => [2, 6, 10, 18, 31, 2, 2],
        '5' => [31, 16, 16, 30, 1, 1, 30],
        '6' => [14, 16, 16, 30, 17, 17, 14],
        '7' => [31, 1, 2, 4, 8, 8, 8],
        '8' => [14, 17, 17, 14, 17, 17, 14],
        '9' => [14, 17, 17, 15, 1, 1, 14],
        ':' => [0, 4, 4, 0, 4, 4, 0],
        '.' => [0, 0, 0, 0, 0, 6, 6],
        'R' => [30, 17, 17, 30, 20, 18, 17],
        'E' => [31, 16, 16, 30, 16, 16, 31],
        'Q' => [14, 17, 17, 17, 21, 18, 13],
        'U' => [17, 17, 17, 17, 17, 17, 14],
        'S' => [15, 16, 16, 14, 1, 1, 30],
        'T' => [31, 4, 4, 4, 4, 4, 4],
        'D' => [30, 17, 17, 17, 17, 17, 30],
        _ => [0; 7],
    }
}
fn label(im: &mut RgbImage, x: u32, y: u32, text: &str) {
    for (i, ch) in text.chars().enumerate() {
        for (row, b) in glyph(ch).into_iter().enumerate() {
            for col in 0..5 {
                if b & (1 << (4 - col)) != 0 {
                    for dy in 0..2 {
                        for dx in 0..2 {
                            im.put_pixel(
                                x + i as u32 * 12 + col * 2 + dx,
                                y + row as u32 * 2 + dy,
                                Rgb([39, 56, 68]),
                            );
                        }
                    }
                }
            }
        }
    }
}
pub fn contact_sheet(frames: &[RgbImage], times: &[f64], cols: usize) -> Result<RgbImage> {
    if frames.is_empty()
        || frames.len() > 12
        || frames.len() != times.len()
        || !(1..=4).contains(&cols)
        || times
            .iter()
            .any(|t| !t.is_finite() || !(0. ..=MAX_DURATION).contains(t))
    {
        return Err("Choose 1–12 frames/times and 1–4 columns".into());
    }
    let cols = cols.min(frames.len()) as u32;
    let rows = (frames.len() as u32).div_ceil(cols);
    let mut out = RgbImage::from_pixel(
        32 + cols * 360 + (cols - 1) * 10,
        32 + rows * 242 + (rows - 1) * 10,
        Rgb([255; 3]),
    );
    for (i, (frame, t)) in frames.iter().zip(times).enumerate() {
        if frame.width() == 0 || frame.height() == 0 || frame.width() > 960 || frame.height() > 540
        {
            return Err("Invalid frame dimensions".into());
        }
        let (x, y) = (16 + i as u32 % cols * 370, 16 + i as u32 / cols * 252);
        for yy in y..y + 210 {
            for xx in x..x + 360 {
                out.put_pixel(xx, yy, Rgb([238, 242, 244]));
            }
        }
        let fit = image::DynamicImage::ImageRgb8(frame.clone())
            .resize(360, 210, image::imageops::FilterType::Lanczos3)
            .to_rgb8();
        out.copy_from(
            &fit,
            x + (360 - fit.width()) / 2,
            y + (210 - fit.height()) / 2,
        )
        .map_err(|e| e.to_string())?;
        label(
            &mut out,
            x + 5,
            y + 217,
            &format!("REQUESTED {}", display_time(*t)),
        );
    }
    Ok(out)
}
pub fn build_sheet(
    info: &VideoInfo,
    times: &[f64],
    cols: usize,
    timeout: u64,
    c: &AtomicBool,
) -> Result<RgbImage> {
    if times.is_empty()
        || times.len() > 12
        || !(1..=4).contains(&cols)
        || times
            .iter()
            .any(|t| !t.is_finite() || *t < 0. || *t >= info.duration)
    {
        return Err("Invalid sample times/columns".into());
    }
    let mut frames = Vec::new();
    for &t in times {
        cancelled(c)?;
        frames.push(extract(info, t, timeout, c)?);
    }
    cancelled(c)?;
    contact_sheet(&frames, times, cols)
}
pub fn export_png(im: &RgbImage, p: &Path) -> Result<()> {
    if !p.extension().is_some_and(|x| x.eq_ignore_ascii_case("png"))
        || u64::from(im.width()) * u64::from(im.height()) > 6_000_000
    {
        return Err("Choose new bounded PNG".into());
    }
    let f = OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(p)
        .map_err(|e| e.to_string())?;
    image::codecs::png::PngEncoder::new(f)
        .write_image(
            im.as_raw(),
            im.width(),
            im.height(),
            image::ExtendedColorType::Rgb8,
        )
        .map_err(|e| e.to_string())
}
