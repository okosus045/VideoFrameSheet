use eframe::egui;
use std::{
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc::{self, Receiver},
        Arc,
    },
};
use videoframesheet::*;
struct App {
    path: Option<PathBuf>,
    count: usize,
    cols: usize,
    start: String,
    end: String,
    timestamps: String,
    explicit: bool,
    timeout: u64,
    job: Option<Receiver<Result<(image::RgbImage, String)>>>,
    cancel: Arc<AtomicBool>,
    worker: Option<std::thread::JoinHandle<()>>,
    sheet: Option<image::RgbImage>,
    tex: Option<egui::TextureHandle>,
    status: String,
}
impl Default for App {
    fn default() -> Self {
        Self {
            path: None,
            count: 8,
            cols: 3,
            start: "0".into(),
            end: String::new(),
            timestamps: "0.5, 1.5".into(),
            explicit: false,
            timeout: 25,
            job: None,
            cancel: Arc::new(AtomicBool::new(false)),
            worker: None,
            sheet: None,
            tex: None,
            status: "Requires trusted installed FFmpeg and FFprobe on PATH.".into(),
        }
    }
}
impl Drop for App {
    fn drop(&mut self) {
        self.cancel.store(true, Ordering::Relaxed);
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
    }
}
impl eframe::App for App {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        if let Some(j) = &self.job {
            if let Ok(r) = j.try_recv() {
                match r {
                    Ok((im, s)) => {
                        self.status = s;
                        let thumb = image::DynamicImage::ImageRgb8(im.clone())
                            .thumbnail(1200, 1200)
                            .to_rgb8();
                        self.tex = Some(ctx.load_texture(
                            "sheet",
                            egui::ColorImage::from_rgb(
                                [thumb.width() as usize, thumb.height() as usize],
                                thumb.as_raw(),
                            ),
                            Default::default(),
                        ));
                        self.sheet = Some(im)
                    }
                    Err(e) => self.status = e,
                }
                self.job = None;
                if let Some(worker) = self.worker.take() {
                    let _ = worker.join();
                }
            }
        }
        egui::TopBottomPanel::top("top").show(ctx, |ui| {
            ui.heading("VideoFrameSheet");
            ui.label("Local still-frame contact sheets • No audio extracted or played");
            ui.horizontal(|ui| {
                if ui
                    .add_enabled(self.job.is_none(), egui::Button::new("Choose local video…"))
                    .clicked()
                {
                    if let Some(p) = rfd::FileDialog::new()
                        .add_filter(
                            "Local video",
                            &[
                                "mp4", "mov", "m4v", "mkv", "webm", "avi", "mpg", "mpeg", "ts",
                                "m2ts",
                            ],
                        )
                        .pick_file()
                    {
                        self.path = Some(p);
                        self.sheet = None;
                        self.tex = None;
                    }
                }
                ui.label(
                    self.path
                        .as_ref()
                        .map(|p| p.display().to_string())
                        .unwrap_or("No video selected".into()),
                );
            });
            ui.separator();
            ui.horizontal(|ui| {
                ui.radio_value(&mut self.explicit, false, "Even midpoint samples");
                ui.radio_value(&mut self.explicit, true, "Explicit timestamps");
                ui.add(egui::Slider::new(&mut self.cols, 1..=4).text("Columns"));
                ui.add(
                    egui::DragValue::new(&mut self.timeout)
                        .range(1..=90)
                        .suffix(" sec timeout"),
                );
            });
            ui.horizontal(|ui| {
                if self.explicit {
                    ui.label("Requested times");
                    ui.text_edit_singleline(&mut self.timestamps);
                } else {
                    ui.add(egui::Slider::new(&mut self.count, 1..=12).text("Count"));
                    ui.label("Start");
                    ui.text_edit_singleline(&mut self.start);
                    ui.label("End (blank = duration)");
                    ui.text_edit_singleline(&mut self.end);
                }
            });
            ui.horizontal(|ui| {
                if ui
                    .add_enabled(
                        self.path.is_some() && self.job.is_none(),
                        egui::Button::new("Build contact sheet"),
                    )
                    .clicked()
                {
                    let path = self.path.clone().unwrap();
                    let (count, cols, timeout, explicit) =
                        (self.count, self.cols, self.timeout, self.explicit);
                    let (start, end, timestamps) = (
                        self.start.clone(),
                        self.end.clone(),
                        self.timestamps.clone(),
                    );
                    let c = Arc::new(AtomicBool::new(false));
                    self.cancel = c.clone();
                    let (tx, rx) = mpsc::channel();
                    self.job = Some(rx);
                    self.sheet = None;
                    self.tex = None;
                    self.status = "Reading selected local video…".into();
                    let ctx = ctx.clone();
                    self.worker = Some(std::thread::spawn(move || {
                        let r = (|| {
                            let info = probe(&path, timeout, &c)?;
                            let t = if explicit {
                                explicit_times(info.duration, &timestamps)?
                            } else {
                                even_times(
                                    info.duration,
                                    count,
                                    parse_time(&start)?,
                                    if end.trim().is_empty() {
                                        None
                                    } else {
                                        Some(parse_time(&end)?)
                                    },
                                )?
                            };
                            let sheet = build_sheet(&info, &t, cols, timeout, &c)?;
                            Ok((
                                sheet,
                                format!(
                                    "{} requested frames • {}×{} video • {} duration",
                                    t.len(),
                                    info.width,
                                    info.height,
                                    display_time(info.duration)
                                ),
                            ))
                        })();
                        let _ = tx.send(r);
                        ctx.request_repaint();
                    }));
                }
                if ui
                    .add_enabled(self.job.is_some(), egui::Button::new("Cancel"))
                    .clicked()
                {
                    self.cancel.store(true, Ordering::Relaxed);
                }
                if ui
                    .add_enabled(self.sheet.is_some(), egui::Button::new("Export new PNG…"))
                    .clicked()
                {
                    if let Some(p) = rfd::FileDialog::new()
                        .add_filter("PNG", &["png"])
                        .save_file()
                    {
                        self.status = export_png(self.sheet.as_ref().unwrap(), &p)
                            .map(|_| "Saved new PNG".into())
                            .unwrap_or_else(|e| e);
                    }
                }
            });
            ui.label(&self.status);
        });
        egui::CentralPanel::default().show(ctx,|ui|{if let Some(t)=&self.tex{egui::ScrollArea::both().show(ui,|ui|{ui.add(egui::Image::new(t).max_width(ui.available_width()));});}else{ui.label("Select video and build a sheet. Captions describe requested times, not verified decoded timecodes.");}});
        if self.job.is_some() {
            ctx.request_repaint_after(std::time::Duration::from_millis(100));
        }
    }
}
pub fn run(path: Option<PathBuf>) -> Result<()> {
    eframe::run_native(
        "VideoFrameSheet",
        eframe::NativeOptions {
            viewport: egui::ViewportBuilder::default()
                .with_inner_size([1100., 760.])
                .with_min_inner_size([820., 520.]),
            ..Default::default()
        },
        Box::new(|cc| {
            cc.egui_ctx.set_visuals(egui::Visuals::dark());
            let mut app = App::default();
            app.path = path;
            Ok(Box::new(app))
        }),
    )
    .map_err(|e| format!("GUI unavailable: {e}"))
}
