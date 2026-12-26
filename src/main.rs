use clap::Parser;
use std::{
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
};
use videoframesheet::*;
#[derive(Parser)]
#[command(
    version,
    about = "Local still-frame contact sheets from explicitly selected video"
)]
struct Cli {
    video: Option<PathBuf>,
    #[arg(long)]
    gui: bool,
    #[arg(long, conflicts_with = "timestamps")]
    count: Option<usize>,
    #[arg(long, conflicts_with = "timestamps")]
    start: Option<String>,
    #[arg(long, conflicts_with = "timestamps")]
    end: Option<String>,
    #[arg(long)]
    timestamps: Option<String>,
    #[arg(long, default_value_t = 3)]
    cols: usize,
    #[arg(long, default_value_t = 25)]
    timeout: u64,
    #[arg(long)]
    output: Option<PathBuf>,
}
fn run() -> Result<()> {
    let a = Cli::parse();
    if a.gui || a.video.is_none() {
        return gui(a.video);
    }
    let p = a.output.ok_or("Specify --output or --gui")?;
    if p.exists() || !p.extension().is_some_and(|x| x.eq_ignore_ascii_case("png")) {
        return Err("Choose new PNG output".into());
    }
    if !(1..=4).contains(&a.cols) || !(1..=90).contains(&a.timeout) {
        return Err("Columns 1–4, timeout 1–90".into());
    }
    let c = Arc::new(AtomicBool::new(false));
    let handler = c.clone();
    ctrlc::set_handler(move || {
        handler.store(true, Ordering::Relaxed);
    })
    .map_err(|_| "Cannot install cancellation handler")?;
    let info = probe(&a.video.unwrap(), a.timeout, &c)?;
    let t = if let Some(s) = a.timestamps {
        explicit_times(info.duration, &s)?
    } else {
        even_times(
            info.duration,
            a.count.unwrap_or(8),
            a.start
                .as_deref()
                .map(parse_time)
                .transpose()?
                .unwrap_or(0.),
            a.end.as_deref().map(parse_time).transpose()?,
        )?
    };
    let sheet = build_sheet(&info, &t, a.cols, a.timeout, &c)?;
    export_png(&sheet, &p)?;
    println!(
        "Created {} requested still frames ({}×{}). No audio extracted. Original unchanged.",
        t.len(),
        sheet.width(),
        sheet.height()
    );
    println!(
        "Requested times: {}",
        t.into_iter()
            .map(display_time)
            .collect::<Vec<_>>()
            .join(", ")
    );
    Ok(())
}
#[cfg(feature = "gui")]
mod native;
#[cfg(feature = "gui")]
fn gui(p: Option<PathBuf>) -> Result<()> {
    native::run(p)
}
#[cfg(not(feature = "gui"))]
fn gui(_: Option<PathBuf>) -> Result<()> {
    Err("GUI not compiled; use video and --output".into())
}
fn main() {
    if let Err(e) = run() {
        eprintln!("{e}");
        std::process::exit(if e == "Cancelled" { 130 } else { 2 })
    }
}
