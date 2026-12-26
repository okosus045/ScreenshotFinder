use clap::Parser;
use screenshotfinder::*;
use std::path::PathBuf;
#[derive(Parser)]
#[command(version, about)]
struct Args {
    folder: Option<PathBuf>,
    #[arg(long)]
    gui: bool,
    #[arg(long)]
    query: Option<String>,
    #[arg(long)]
    ocr: bool,
    #[arg(long, default_value = "eng")]
    language: String,
    #[arg(long)]
    recursive: bool,
    #[arg(long, default_value_t = 200)]
    max_files: usize,
    #[arg(long, default_value_t = 16)]
    max_mib: u64,
    #[arg(long, default_value_t = 20)]
    timeout: u64,
    #[arg(long, default_value_t = 50)]
    limit: usize,
    #[arg(long)]
    json: bool,
    #[arg(long)]
    show_excerpts: bool,
}
fn main() {
    if let Err(e) = run() {
        eprintln!("ScreenshotFinder: {e}");
        std::process::exit(1)
    }
}
fn run() -> Result<()> {
    let a = Args::parse();
    if a.gui || a.folder.is_none() {
        #[cfg(feature = "gui")]
        return gui(a);
        #[cfg(not(feature = "gui"))]
        return Err("GUI feature not built".into());
    }
    let q = a.query.ok_or("Explicit --query required")?;
    terms(&q)?;
    if !(1..=200).contains(&a.limit) {
        return Err("Result limit 1–200".into());
    }
    let o = Options {
        ocr: a.ocr,
        language: a.language,
        recursive: a.recursive,
        max_files: a.max_files,
        max_mib: a.max_mib,
        timeout: a.timeout,
    };
    let index = build(&a.folder.unwrap(), &o, &|| false, &|_| {})?;
    let m = index.search(&q, a.limit, a.show_excerpts)?;
    if a.json {
        println!("{}", serde_json::json!({"stats":index.stats,"matches":m}));
    } else {
        println!(
            "Indexed {} files; OCR completed {}; {} matches.",
            index.stats.indexed_files,
            index.stats.ocr_completed,
            m.len()
        );
        if index.stats.limited {
            println!("Index may be incomplete.")
        }
        for r in m {
            println!("{} [{}]", r.file, r.source);
            if a.show_excerpts && !r.snippet.is_empty() {
                println!("  {}", r.snippet)
            }
        }
    }
    Ok(())
}
#[cfg(feature = "gui")]
fn gui(a: Args) -> Result<()> {
    use eframe::egui as e;
    use std::sync::{
        atomic::{AtomicBool, Ordering},
        mpsc, Arc,
    };
    enum Event {
        Progress(Stats),
        Done(Result<Index>),
    }
    type Job = (mpsc::Receiver<Event>, Arc<AtomicBool>);
    struct App {
        folder: Option<PathBuf>,
        options: Options,
        query: String,
        index: Option<Index>,
        results: Vec<Match>,
        selected: Option<usize>,
        tex: Option<e::TextureHandle>,
        job: Option<Job>,
        msg: String,
    }
    impl App {
        fn hide(&mut self) {
            self.results.clear();
            self.selected = None;
            self.tex = None
        }
        fn clear(&mut self) {
            self.hide();
            self.index = None;
            self.query.clear()
        }
        fn search(&mut self) {
            self.hide();
            if let Some(index) = &self.index {
                match index.search(&self.query, 200, true) {
                    Ok(m) => {
                        self.msg = format!("{} matching screenshots", m.len());
                        self.results = m
                    }
                    Err(e) => self.msg = e.to_string(),
                }
            }
        }
    }
    impl eframe::App for App {
        fn update(&mut self, ctx: &e::Context, _: &mut eframe::Frame) {
            if let Some((rx, _)) = &self.job {
                let mut done = false;
                loop {
                    let ev = match rx.try_recv() {
                        Ok(ev) => ev,
                        Err(mpsc::TryRecvError::Disconnected) => {
                            if !done {
                                self.msg = "Index worker stopped".into();
                            }
                            done = true;
                            break;
                        }
                        Err(mpsc::TryRecvError::Empty) => break,
                    };
                    match ev {
                        Event::Progress(s) => {
                            self.msg = format!(
                                "Indexed {} • OCR {} • skipped {}",
                                s.indexed_files,
                                s.ocr_completed,
                                s.skipped.values().sum::<usize>()
                            )
                        }
                        Event::Done(r) => {
                            match r {
                                Ok(i) => {
                                    self.msg = format!(
                                        "{} files indexed; OCR completed {}{}",
                                        i.stats.indexed_files,
                                        i.stats.ocr_completed,
                                        if i.stats.limited { " (limited)" } else { "" }
                                    );
                                    self.index = Some(i)
                                }
                                Err(e) => self.msg = e.to_string(),
                            }
                            done = true;
                        }
                    }
                }
                if done {
                    self.job = None;
                } else {
                    ctx.request_repaint_after(std::time::Duration::from_millis(100))
                }
            }
            e::TopBottomPanel::top("search").show(ctx, |ui| {
                ui.heading("ScreenshotFinder");
                ui.small("Local • volatile index • no uploads");
                ui.separator();
                ui.add_enabled_ui(self.job.is_none(), |ui| {
                    ui.horizontal(|ui| {
                        if ui.button("Choose folder").clicked() {
                            if let Some(p) = rfd::FileDialog::new().pick_folder() {
                                self.folder = Some(p);
                                self.clear()
                            }
                        }
                        ui.label(
                            self.folder
                                .as_ref()
                                .map(|p| display_path(&p.to_string_lossy()))
                                .unwrap_or_default(),
                        );
                    });
                    ui.horizontal(|ui| {
                        ui.checkbox(&mut self.options.recursive, "Include subfolders");
                        ui.checkbox(&mut self.options.ocr, "Local OCR (Tesseract)");
                        ui.label("Language");
                        ui.text_edit_singleline(&mut self.options.language);
                    });
                    ui.horizontal(|ui| {
                        ui.add(
                            e::DragValue::new(&mut self.options.max_files)
                                .range(1..=1000)
                                .prefix("Files "),
                        );
                        ui.add(
                            e::DragValue::new(&mut self.options.max_mib)
                                .range(1..=32)
                                .suffix(" MiB"),
                        );
                        ui.add(
                            e::DragValue::new(&mut self.options.timeout)
                                .range(1..=60)
                                .suffix(" sec OCR"),
                        );
                        if ui.button("Build index").clicked() {
                            if let Some(p) = self.folder.clone() {
                                self.clear();
                                let o = self.options.clone();
                                let (tx, rx) = mpsc::channel();
                                let c = Arc::new(AtomicBool::new(false));
                                self.job = Some((rx, c.clone()));
                                self.msg = "Indexing…".into();
                                std::thread::spawn(move || {
                                    let r = build(&p, &o, &|| c.load(Ordering::Relaxed), &|s| {
                                        let _ = tx.send(Event::Progress(s.clone()));
                                    });
                                    let _ = tx.send(Event::Done(r));
                                });
                            }
                        }
                    });
                    ui.horizontal(|ui| {
                        let r = ui.text_edit_singleline(&mut self.query);
                        if ui.button("Find matches").clicked()
                            || r.lost_focus() && ui.input(|i| i.key_pressed(e::Key::Enter))
                        {
                            self.search()
                        }
                        if ui.button("Hide results").clicked() {
                            self.hide()
                        }
                        if ui.button("Clear index").clicked() {
                            self.clear();
                            self.msg = "Index cleared".into()
                        }
                    });
                });
                if let Some((_, c)) = &self.job {
                    if ui.button("Cancel indexing").clicked() {
                        c.store(true, Ordering::Relaxed)
                    }
                }
                ui.label(&self.msg);
            });
            e::SidePanel::left("results")
                .resizable(true)
                .default_width(400.)
                .show(ctx, |ui| {
                    ui.heading("Matching screenshots");
                    e::ScrollArea::vertical().show(ui, |ui| {
                        for (i, r) in self.results.iter().enumerate() {
                            if ui
                                .selectable_label(
                                    self.selected == Some(i),
                                    format!("{}  [{}]", r.file, r.source),
                                )
                                .clicked()
                            {
                                self.selected = Some(i);
                                self.tex = None
                            }
                        }
                    });
                });
            e::CentralPanel::default().show(ctx, |ui| {
                if let Some(i) = self.selected {
                    if let Some(r) = self.results.get(i) {
                        ui.heading(&r.file);
                        ui.label(&r.snippet);
                        ui.small(
                            "Excerpts may contain nearby sensitive text; review before sharing.",
                        );
                        if ui.button("Preview selected image").clicked() {
                            if let Some(index) = &self.index {
                                match index.preview(&r.relative) {
                                    Ok(im) => {
                                        let im = image::imageops::thumbnail(&im, 1200, 1200);
                                        self.tex = Some(ctx.load_texture(
                                            "selected",
                                            e::ColorImage::from_rgb(
                                                [im.width() as usize, im.height() as usize],
                                                im.as_raw(),
                                            ),
                                            Default::default(),
                                        ))
                                    }
                                    Err(e) => self.msg = e.to_string(),
                                }
                            }
                        }
                    }
                }
                if let Some(t) = &self.tex {
                    let v = t.size_vec2();
                    let a = ui.available_size();
                    let scale = (a.x / v.x).min(a.y / v.y).min(1.);
                    ui.add(e::Image::new(t).fit_to_exact_size(v * scale));
                } else {
                    ui.label("Preview appears only after explicit selection.");
                }
            });
        }
    }
    eframe::run_native(
        "ScreenshotFinder",
        eframe::NativeOptions {
            viewport: e::ViewportBuilder::default().with_inner_size([1150., 850.]),
            ..Default::default()
        },
        Box::new(|cc| {
            cc.egui_ctx.set_visuals(e::Visuals::dark());
            Ok(Box::new(App {
                folder: a.folder,
                options: Options {
                    ocr: a.ocr,
                    language: a.language,
                    recursive: a.recursive,
                    max_files: a.max_files,
                    max_mib: a.max_mib,
                    timeout: a.timeout,
                },
                query: a.query.unwrap_or_default(),
                index: None,
                results: vec![],
                selected: None,
                tex: None,
                job: None,
                msg: String::new(),
            }))
        }),
    )
    .map_err(|e| e.to_string().into())
}
