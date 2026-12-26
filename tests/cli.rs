use std::{path::Path, process::Command, sync::atomic::AtomicBool};
use videoframesheet::*;
fn demo() -> &'static Path {
    Path::new(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/examples/synthetic-silent.mp4"
    ))
}
#[test]
fn times() {
    assert_eq!(parse_time("1:02.5").unwrap(), 62.5);
    assert_eq!(parse_time("1:02:03.250").unwrap(), 3723.25);
    assert_eq!(display_time(3723.25), "01:02:03.250");
    for s in [
        "-1",
        "1:60",
        "1:60:00",
        "NaN",
        "",
        "inf",
        "http://example.invalid",
        "1e3",
        "1.",
    ] {
        assert!(parse_time(s).is_err(), "{s}");
    }
}
#[test]
fn sampling() {
    assert_eq!(even_times(3., 3, 0., None).unwrap(), vec![0.5, 1.5, 2.5]);
    assert_eq!(even_times(10., 1, 2., Some(6.)).unwrap(), vec![4.]);
    assert_eq!(
        explicit_times(3., "2.5,0.25,1.5").unwrap(),
        vec![2.5, 0.25, 1.5]
    );
    assert!(explicit_times(3., "3").is_err());
    assert!(even_times(3., 13, 0., None).is_err());
    assert!(even_times(3., 2, 2., Some(1.)).is_err());
}
#[test]
fn local_constraints() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("fixture.mp4");
    std::fs::write(&p, b"fixture").unwrap();
    assert_eq!(local_file(&p).unwrap().1, "mov");
    let h = d.path().join("manifest.m3u8");
    std::fs::write(&h, b"#EXTM3U").unwrap();
    assert!(local_file(&h).is_err());
    assert!(local_file(Path::new("https://example.invalid/file.mp4")).is_err());
}
#[cfg(unix)]
#[test]
fn symlink_refused() {
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("linked.mp4");
    std::os::unix::fs::symlink(demo(), &p).unwrap();
    assert!(local_file(&p).is_err());
}
#[test]
fn sheet_geometry() {
    let frames = [[255, 0, 0], [0, 0, 255], [0, 255, 0]]
        .into_iter()
        .map(|c| image::RgbImage::from_pixel(320, 200, image::Rgb(c)))
        .collect::<Vec<_>>();
    let im = contact_sheet(&frames, &[0.5, 1.5, 2.5], 2).unwrap();
    assert_eq!(im.dimensions(), (762, 526));
    assert_eq!(im.get_pixel(196, 120).0, [255, 0, 0]);
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("new.png");
    export_png(&im, &p).unwrap();
    let before = std::fs::read(&p).unwrap();
    assert!(export_png(&im, &p).is_err());
    assert_eq!(before, std::fs::read(&p).unwrap());
}
#[test]
fn cancelled_before_process() {
    let c = AtomicBool::new(true);
    assert_eq!(
        run_pipe(Command::new("nonexistent"), 2, &c, 512).unwrap_err(),
        "Cancelled"
    );
}
#[cfg(unix)]
#[test]
fn bounded_child() {
    let c = AtomicBool::new(false);
    let mut cmd = Command::new("/bin/sleep");
    cmd.arg("20");
    let start = std::time::Instant::now();
    assert!(run_pipe(cmd, 1, &c, 512).unwrap_err().contains("timed out"));
    assert!(start.elapsed().as_secs() < 5);
    let mut cmd = Command::new("/usr/bin/yes");
    cmd.arg("synthetic");
    assert!(run_pipe(cmd, 5, &c, 512)
        .unwrap_err()
        .contains("bounded output"));
}
#[test]
fn real_synthetic_silent() {
    if engines().is_err() {
        eprintln!("FFmpeg unavailable; optional actual media test skipped");
        return;
    }
    let c = AtomicBool::new(false);
    let before = std::fs::read(demo()).unwrap();
    let i = probe(demo(), 20, &c).unwrap();
    assert_eq!((i.width, i.height), (320, 200));
    assert!((i.duration - 3.).abs() < 0.1);
    let a = extract(&i, 0.2, 25, &c).unwrap();
    let b = extract(&i, 2.5, 25, &c).unwrap();
    assert_ne!(a, b);
    let sheet = build_sheet(&i, &[0.25, 1.75, 2.5], 3, 25, &c).unwrap();
    assert_eq!(sheet.dimensions(), (1132, 274));
    assert_eq!(before, std::fs::read(demo()).unwrap());
}
#[test]
fn actual_cli() {
    if engines().is_err() {
        eprintln!("FFmpeg unavailable; optional real CLI skipped");
        return;
    }
    let d = tempfile::tempdir().unwrap();
    let p = d.path().join("result.png");
    let before = std::fs::read(demo()).unwrap();
    let cmd = || {
        Command::new(env!("CARGO_BIN_EXE_videoframesheet"))
            .args([
                demo().to_str().unwrap(),
                "--timestamps",
                "0.3,1.5",
                "--output",
                p.to_str().unwrap(),
            ])
            .output()
            .unwrap()
    };
    let o = cmd();
    assert!(o.status.success(), "{:?}", o.stderr);
    let s = String::from_utf8(o.stdout).unwrap();
    assert!(s.contains("2 requested still frames"));
    assert!(s.contains("No audio extracted"));
    assert!(!cmd().status.success());
    assert_eq!(before, std::fs::read(demo()).unwrap());
}
