#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
//! The car converter's window: Assetto Corsa mods in, car packs for Fura3DXPlus out. worker.rs runs app.py, which does the work; pages.rs and theme.rs draw.
#[cfg(any(debug_assertions, feature = "hooks"))]
mod hooks;
mod pages;
mod phone;
mod theme;
mod worker;

use eframe::egui::{self, TextureHandle};
use serde_json::json;
use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::mpsc::{channel, Receiver, TryRecvError};
use std::time::{Duration, Instant};
use phone::PHONE;
use worker::{Base, Event, Found, Info, Job, Mark, Told, Tools};

/// a step that takes longer than this without a word is named in the log again
const STILL: Duration = Duration::from_secs(15);

#[derive(Clone, Copy, PartialEq)]
enum Page {
    Cars,
    SaveTo,
    Log,
}

/// what became of a car in the last run
#[derive(Clone, PartialEq)]
enum State {
    No,
    Waiting,
    Working,
    Done(Vec<String>),
    Failed(String),
}

/// a car in the list, with what was chosen for it; a pack made before is off until something about it is changed
struct Car {
    from: PathBuf,
    info: Info,
    picture: Option<TextureHandle>,
    on: bool,
    name: String,
    maker: String,
    base: String,
    sound: String,
    dial: String,
    dials: HashMap<String, TextureHandle>,
    dials_asked: bool,
    state: State,
}

impl Car {
    fn new(from: PathBuf, info: Info, ctx: &egui::Context) -> Car {
        let sound = info.sounds.first().map_or("none", |s| s).to_string();
        Car {
            from, picture: picture(ctx, Path::new(&info.picture)), on: !info.pack, name: info.name.clone(), maker: info.maker.clone(), base: info.base.clone(), sound, dial: info.dial.clone(),
            dials: HashMap::new(), dials_asked: false, state: State::No, info,
        }
    }
    /// whether the person changed something about it
    fn edited(&self) -> bool {
        let i = &self.info;
        self.name != i.name || self.maker != i.maker || self.base != i.base || self.dial != i.dial || self.sound != i.sounds.first().map_or("none", |s| s)
    }
}

/// cars being converted
struct Run {
    job: Job,
    /// the cars' places in the list
    cars: Vec<usize>,
    out: PathBuf,
    cur: usize,
    /// the car the list was last scrolled to
    shown: Option<usize>,
    part: f32,
    what: String,
    since: Instant,
    /// when this car began, and when the log last got a line
    begun: Instant,
    heard: Instant,
    stopping: bool,
    saves: Saves,
    /// what the converter ended with; the run is over once nothing is being saved either
    code: Option<i32>,
}

/// a phone's finished packs on their way into Downloads: a big one takes seconds, in which the window has to go on
#[derive(Default)]
struct Saves(Vec<(usize, Told, Receiver<String>)>);

impl Saves {
    /// `save` in a thread of its own, for the car at this place of the list; it says "" or what went wrong
    fn start(&mut self, car: usize, told: Told, ctx: &egui::Context, save: impl FnOnce() -> String + Send + 'static) {
        let (tx, rx) = channel();
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let _ = tx.send(save());
            ctx.request_repaint();
        });
        self.0.push((car, told, rx));
    }

    /// those that ended since the last time; a thread that is gone without a word did not save
    fn ended(&mut self) -> Vec<(usize, Told)> {
        let mut out = vec![];
        self.0.retain_mut(|(car, told, rx)| {
            let text = match rx.try_recv() {
                Err(TryRecvError::Empty) => return true,
                Err(TryRecvError::Disconnected) => "It could not be saved into Downloads.".into(),
                Ok(text) => text,
            };
            let told = std::mem::take(told);
            out.push((*car, Told { ok: text.is_empty(), text, ..told }));
            false
        });
        out
    }
}

/// how the last run ended
struct Ended {
    good: usize,
    all: usize,
    stopped: bool,
    out: PathBuf,
    game: bool,
}

/// a question over the whole window
#[derive(Clone, Copy, PartialEq)]
enum Ask {
    Close,
    Replace(usize),
    Clear,
}

struct App {
    tools: Option<Tools>,
    tools_rx: Receiver<Result<Tools, String>>,
    broken: String,
    work: PathBuf,
    jobs: usize,
    bases: Vec<Base>,
    kinds: Vec<String>,
    page: Page,
    cars: Vec<Car>,
    open: Option<usize>,
    /// mods that wait to be looked at, and the look that is under way
    adding: Vec<PathBuf>,
    looking: Option<Job>,
    /// a phone is still copying what was chosen
    copying: bool,
    /// Android's own bars over the window: their heights at the top and at the bottom
    room: Vec<f32>,
    drawing: Vec<(Job, String, PathBuf)>,
    problems: Vec<(String, String)>,
    folder: String,
    run: Option<Run>,
    ended: Option<Ended>,
    log: Vec<String>,
    ask: Option<Ask>,
    #[cfg(any(debug_assertions, feature = "hooks"))]
    hooks: hooks::Hooks,
}

/// a picture app.py wrote: u32 width, u32 height, RGBA
fn picture(ctx: &egui::Context, path: &Path) -> Option<TextureHandle> {
    let b = std::fs::read(path).ok()?;
    let n = |k: usize| b.get(k..k + 4).map(|v| u32::from_le_bytes(v.try_into().unwrap()) as usize);
    let (w, h) = (n(0)?, n(4)?);
    if w == 0 || h == 0 || w > 4096 || h > 4096 || b.len() != 8 + w * h * 4 {
        return None;
    }
    let smooth = egui::TextureOptions { mipmap_mode: Some(egui::TextureFilter::Linear), ..egui::TextureOptions::LINEAR };
    Some(ctx.load_texture(path.to_string_lossy(), egui::ColorImage::from_rgba_unmultiplied([w, h], &b[8..]), smooth))
}

/// this person's folder: for what is remembered, or for what is thrown away
fn own_dir(keep: bool) -> PathBuf {
    let var = |k: &str| std::env::var_os(k).filter(|v| !v.is_empty()).map(PathBuf::from);
    if PHONE {
        return var(if keep { "FURA_FILES" } else { "FURA_CACHE" }).unwrap_or_else(std::env::temp_dir);
    }
    if cfg!(windows) {
        return var("LOCALAPPDATA").unwrap_or_else(std::env::temp_dir).join("Fura3DXPlus-CarConverter");
    }
    let (name, dir) = if keep { ("XDG_CONFIG_HOME", ".config") } else { ("XDG_CACHE_HOME", ".cache") };
    var(name).unwrap_or_else(|| home().join(dir)).join("fura3dxplus-cars")
}

fn home() -> PathBuf {
    std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map_or_else(std::env::temp_dir, PathBuf::from)
}

/// a folder for this window's temporary files; what a window that crashed left behind goes
fn work_dir() -> PathBuf {
    let base = own_dir(false);
    for f in std::fs::read_dir(&base).into_iter().flatten().flatten() {
        let old = f.metadata().and_then(|m| m.modified()).is_ok_and(|t| t.elapsed().is_ok_and(|e| e > Duration::from_secs(2 * 86400)));
        if (old || PHONE) && f.file_name().to_string_lossy().starts_with("work-") {
            let _ = std::fs::remove_dir_all(f.path());
        }
    }
    base.join(format!("work-{}", std::process::id()))
}

/// a name for the pack no other car in the list has (as app.py would make it)
fn free_id(id: &str, taken: &HashSet<String>) -> String {
    if !taken.contains(id) {
        return id.into();
    }
    let short: String = id.chars().take(37).collect();
    (2..).map(|k| format!("{short}_{k}")).find(|s| !taken.contains(s)).unwrap()
}

impl App {
    fn new(cc: &eframe::CreationContext<'_>) -> Self {
        theme::setup(&cc.egui_ctx);
        let (tx, tools_rx) = channel();
        let ctx = cc.egui_ctx.clone();
        std::thread::spawn(move || {
            let _ = tx.send(worker::ready(&own_dir(PHONE)));
            ctx.request_repaint();
        });
        let folder = std::fs::read_to_string(own_dir(true).join("folder.txt")).ok().filter(|s| !s.trim().is_empty());
        App {
            tools: None, tools_rx, broken: String::new(), work: work_dir(), jobs: 0, bases: vec![], kinds: vec![], page: Page::Cars, cars: vec![], open: None,
            adding: std::env::args_os().skip(1).map(PathBuf::from).collect(), looking: None, copying: false, room: vec![], drawing: vec![], problems: vec![],
            folder: folder.unwrap_or_else(|| if PHONE { own_dir(true).join("packs") } else { home().join("Fura3DXPlus cars") }.to_string_lossy().into_owned()), run: None, ended: None, log: vec![], ask: None,
            #[cfg(any(debug_assertions, feature = "hooks"))]
            hooks: hooks::Hooks::new(),
        }
    }

    fn say(&mut self, line: String) {
        self.log.push(line);
        if self.log.len() > 6000 {
            self.log.drain(..1000);
        }
    }

    /// starts app.py in a new folder of its own; {} in the arguments is that folder
    fn start(&mut self, args: &[String], ctx: &egui::Context) -> Result<(Job, PathBuf), String> {
        let t = self.tools.clone().ok_or("The converter is not ready yet")?;
        self.jobs += 1;
        let dir = self.work.join(self.jobs.to_string());
        std::fs::create_dir_all(&dir).map_err(|e| format!("No folder for temporary files ({}): {e}", dir.display()))?;
        let args: Vec<String> = args.iter().map(|a| if a == "{}" { dir.to_string_lossy().into_owned() } else { a.clone() }).collect();
        Ok((worker::start(&t, &dir, &args, ctx)?, dir))
    }

    /// more mods for the list
    fn add(&mut self, mods: Vec<PathBuf>) {
        if self.run.is_some() || mods.is_empty() {
            return;
        }
        self.put_away();
        self.page = Page::Cars;
        for m in mods {
            let m = std::path::absolute(&m).unwrap_or(m);
            if self.cars.iter().any(|c| c.from == m) || self.adding.contains(&m) {
                self.problems.push((pages::short(&m), "It is in the list already.".into()));
            } else {
                self.adding.push(m);
            }
        }
    }

    /// empties the list
    fn clear(&mut self) {
        for j in self.looking.take().iter().chain(self.drawing.drain(..).map(|d| d.0).collect::<Vec<_>>().iter()) {
            j.stop();
        }
        self.cars.clear();
        self.adding.clear();
        self.problems.clear();
        self.open = None;
        self.ended = None;
        let _ = std::fs::remove_dir_all(&self.work); // (what was unpacked; a program that still ends keeps its own folder until the window closes)
    }

    /// back from the results to the list: what is finished is not made again
    fn put_away(&mut self) {
        if self.ended.take().is_some() {
            for c in &mut self.cars {
                if matches!(c.state, State::Done(_)) {
                    c.on = false;
                }
                c.state = State::No;
            }
        }
    }

    fn look(&mut self, ctx: &egui::Context) {
        if self.looking.is_none() && !self.adding.is_empty() && self.tools.is_some() {
            let mods = std::mem::take(&mut self.adding);
            let mut args = vec!["list".into(), "{}".into()];
            args.extend(mods.iter().map(|m| m.to_string_lossy().into_owned()));
            match self.start(&args, ctx) {
                Ok((job, _)) => self.looking = Some(job),
                Err(e) => self.problems.push((pages::short(&mods[0]), e)),
            }
        }
        let mut done = None;
        for e in self.looking.as_ref().map(|j| j.rx.try_iter().collect::<Vec<_>>()).unwrap_or_default() {
            match e {
                Event::Done(code) => done = Some(code),
                Event::Err(l) => self.say(l),
                Event::Out(l) => match serde_json::from_str::<Found>(&l) {
                    Err(_) => self.say(l),
                    Ok(f) if !f.bases.is_empty() => (self.bases, self.kinds) = (f.bases, f.kinds),
                    Ok(Found { car: Some(mut info), from, .. }) => {
                        // (a pack keeps its ID, or the game and its saves would not know the car again)
                        if !info.pack {
                            info.id = free_id(&info.id, &self.cars.iter().map(|c| c.info.id.clone()).collect());
                        } else if self.cars.iter().any(|c| c.info.id == info.id) {
                            self.problems.push((pages::short(Path::new(&info.path)), format!("A car with the same ID ({}) is in the list already.", info.id)));
                            continue;
                        }
                        self.say(format!("Found {}: {}", info.name, info.path));
                        self.cars.push(Car::new(from.into(), info, ctx));
                    }
                    Ok(f) => {
                        self.say(format!("{}: {}", f.from, f.problem));
                        self.problems.push((pages::short(Path::new(&f.from)), f.problem));
                    }
                },
            }
        }
        if let Some(code) = done {
            self.looking = None;
            if code != 0 {
                self.problems.push(("The converter".into(), format!("It stopped while it looked at the mod ({code}). The log has the details.")));
            }
            if self.cars.len() == 1 && self.open.is_none() {
                self.open = Some(0);
            }
        }
    }

    /// the pictures of a car's dials, once it is opened
    fn draw_dials(&mut self, ctx: &egui::Context) {
        if let Some(i) = self.open.filter(|i| !self.cars[*i].info.dial.is_empty() && !self.cars[*i].dials_asked) {
            self.cars[i].dials_asked = true;
            let path = self.cars[i].info.path.clone();
            match self.start(&["dials".into(), path.clone(), "{}".into()], ctx) {
                Ok((job, dir)) => self.drawing.push((job, path, dir)),
                Err(e) => self.say(e),
            }
        }
        let mut said = vec![];
        let cars = &mut self.cars;
        self.drawing.retain(|(job, path, dir)| {
            for e in job.rx.try_iter() {
                match e {
                    Event::Done(_) => return false,
                    Event::Err(l) => said.push(l),
                    Event::Out(l) => {
                        let kind = serde_json::from_str::<serde_json::Value>(&l).ok().and_then(|v| Some(v["dial"].as_str()?.to_string()));
                        if let (Some(k), Some(c)) = (kind, cars.iter_mut().find(|c| c.info.path == *path)) {
                            if let Some(t) = picture(ctx, &dir.join(format!("{k}.rgba"))) {
                                c.dials.insert(k, t);
                            }
                        }
                    }
                }
            }
            true
        });
        said.into_iter().for_each(|l| self.say(l));
    }

    fn remember(&mut self) {
        let dir = own_dir(true);
        if let Err(e) = std::fs::create_dir_all(&dir).and_then(|_| std::fs::write(dir.join("folder.txt"), &self.folder)) {
            self.say(format!("The folder could not be remembered: {e}"));
        }
    }

    /// converts the cars that are on; `sure`: packs that are there may be replaced
    fn go(&mut self, sure: bool, ctx: &egui::Context) {
        let on: Vec<usize> = (0..self.cars.len()).filter(|i| self.cars[*i].on).collect();
        if on.is_empty() || self.run.is_some() || self.tools.is_none() {
            return;
        }
        if !Path::new(self.folder.trim()).is_absolute() {
            self.page = Page::SaveTo;
            return;
        }
        let (out, _) = worker::target(Path::new(self.folder.trim()));
        let there = on.iter().filter(|i| {
            let id = &self.cars[**i].info.id;
            if PHONE { !phone::call("there", &format!("{id}.F3DLC"), "").is_empty() } else { out.join(format!("{id}.F3DLC")).exists() || out.join(id).exists() }
        }).count();
        if there > 0 && !sure {
            self.ask = Some(Ask::Replace(there));
            return;
        }
        self.remember();
        let cars: Vec<_> = on.iter().map(|i| &self.cars[*i]).map(|c| {
            let name = if c.name.trim().is_empty() { &c.info.name } else { c.name.trim() };
            json!({"path": c.info.path, "id": c.info.id, "name": name, "maker": c.maker.trim(), "base": c.base, "sound": c.sound, "dial": c.dial, "pack": c.info.pack})
        }).collect();
        let jobs = json!({"out": out, "cars": cars}).to_string();
        let list = self.work.join("jobs.json");
        let begun = std::fs::create_dir_all(&self.work).and_then(|_| std::fs::write(&list, jobs)).map_err(|e| format!("The list of cars could not be written: {e}"))
            .and_then(|_| self.start(&["run".into(), list.to_string_lossy().into_owned()], ctx));
        match begun {
            Ok((job, _)) => {
                phone::call("busy", "yes", "");
                self.page = Page::Cars;
                self.open = None;
                self.problems.clear();
                on.iter().for_each(|i| self.cars[*i].state = State::Waiting);
                self.run = Some(Run { job, cars: on, out, cur: 0, shown: None, part: 0.0, what: String::new(), since: Instant::now(), begun: Instant::now(), heard: Instant::now(), stopping: false, saves: Saves::default(), code: None });
            }
            Err(e) => self.problems.push(("The converter".into(), e)),
        }
    }

    fn follow(&mut self, ctx: &egui::Context) {
        let Some(run) = &mut self.run else { return };
        let (mut said, mut told) = (vec![], vec![]);
        for e in run.job.rx.try_iter() {
            match e {
                Event::Done(c) => run.code = Some(c),
                Event::Err(l) => said.push(l),
                Event::Out(l) => match worker::mark(&l) {
                    Some(Mark::Car(i)) if i < run.cars.len() => {
                        (run.cur, run.part, run.what, run.begun) = (i, 0.0, String::new(), Instant::now());
                        let c = &mut self.cars[run.cars[i]];
                        c.state = State::Working;
                        said.push(format!("--- {}", c.name));
                    }
                    Some(Mark::Bar(p, what)) => {
                        if what != run.what {
                            said.push(format!("{:5.1} s  now: {what}", run.begun.elapsed().as_secs_f32()));
                        }
                        (run.part, run.what) = (p, what);
                    }
                    Some(Mark::Told(i, t)) if i < run.cars.len() => {
                        let car = run.cars[i];
                        if PHONE && t.ok {
                            // (the car stays at Working until its pack is in Downloads)
                            (run.part, run.what) = (1.0, "saving".into());
                            let pack = run.out.join(format!("{}.F3DLC", self.cars[car].info.id));
                            run.saves.start(car, t, ctx, move || {
                                let text = phone::call("save", &pack.to_string_lossy(), "");
                                let _ = std::fs::remove_file(pack);
                                text
                            });
                        } else {
                            told.push((car, t));
                        }
                    }
                    Some(_) => {}
                    None => said.push(l),
                },
            }
        }
        told.extend(run.saves.ended());
        for (car, t) in told {
            let c = &mut self.cars[car];
            if !t.ok {
                said.push(format!("{}: {}", c.name, t.text));
            }
            c.info.code = t.code;
            c.state = if t.ok { State::Done(t.notes) } else { State::Failed(t.text) };
        }
        if !said.is_empty() {
            run.heard = Instant::now();
        } else if run.heard.elapsed() > STILL && !run.what.is_empty() {
            run.heard = Instant::now();
            said.push(format!("{:5.1} s  still busy: {}", run.begun.elapsed().as_secs_f32(), run.what));
        }
        if let Some(code) = run.code.filter(|_| run.saves.0.is_empty()) {
            let run = self.run.take().unwrap();
            phone::call("busy", "", "");
            let mut good = 0;
            for i in &run.cars {
                let c = &mut self.cars[*i];
                // (cut off in the middle of writing)
                let _ = std::fs::remove_file(run.out.join(format!("{}.F3DLC.part", c.info.id)));
                match &c.state {
                    State::Done(_) => good += 1,
                    State::Working if !run.stopping => c.state = State::Failed(format!("The converter stopped at this car ({code}). The log has the details.")),
                    State::Working | State::Waiting => c.state = State::No,
                    _ => {}
                }
            }
            self.ended = Some(Ended { good, all: run.cars.len(), stopped: run.stopping, out: run.out, game: worker::target(Path::new(self.folder.trim())).1 });
            if self.ask == Some(Ask::Close) {
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
        } else {
            ctx.request_repaint_after(Duration::from_millis(500)); // (the clock)
        }
        said.into_iter().for_each(|l| self.say(l));
    }

    fn stop(&mut self) {
        if let Some(r) = self.run.as_mut().filter(|r| !r.stopping) {
            r.stopping = true;
            // (once it has ended, its number may be another program's; what is being saved is finished)
            if r.code.is_none() {
                r.job.stop();
            }
        }
    }
}

impl App {
    /// what the person chose, and the back button
    fn phone(&mut self) {
        while let Some(p) = phone::told("picked") {
            self.add(vec![p.into()]);
        }
        while let Some(why) = phone::told("not picked") {
            self.problems.push(("The mod".into(), why));
        }
        if phone::told("picking is over").is_some() {
            self.copying = false;
        }
        if phone::told("back").is_some() {
            match (self.ask, self.page) {
                (Some(_), _) => self.ask = None,
                (_, Page::SaveTo | Page::Log) => self.page = Page::Cars,
                _ if self.open.is_some() => self.open = None,
                _ => drop(phone::call("leave", "", "")),
            }
        }
    }
}

impl eframe::App for App {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        if PHONE {
            self.phone();
        }
        match self.tools_rx.try_recv() {
            Ok(Ok(t)) => self.tools = Some(t),
            Ok(Err(e)) => self.broken = e,
            Err(_) => {}
        }
        self.look(ctx);
        self.draw_dials(ctx);
        self.follow(ctx);
        let dropped = ctx.input(|i| i.raw.dropped_files.iter().filter_map(|f| f.path.clone()).collect::<Vec<_>>());
        if self.ask.is_none() {
            self.add(dropped);
        }
        if ctx.input(|i| i.viewport().close_requested()) && self.run.is_some() {
            ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
            self.ask = Some(Ask::Close);
        }
        self.draw(ctx);
        #[cfg(any(debug_assertions, feature = "hooks"))]
        self.hook_shot(ctx);
    }

    fn on_exit(&mut self, _: Option<&eframe::glow::Context>) {
        self.clear();
        // (Windows keeps the files of a program that is only just ending)
        for _ in 0..20 {
            if std::fs::remove_dir_all(&self.work).is_ok() || !self.work.exists() {
                break;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
    }

    #[cfg(any(debug_assertions, feature = "hooks"))]
    fn raw_input_hook(&mut self, ctx: &egui::Context, raw: &mut egui::RawInput) {
        self.hook_input(ctx, raw);
    }
}

#[cfg(target_os = "android")]
#[no_mangle]
fn android_main(app: winit::platform::android::activity::AndroidApp) {
    // (Java told these before the window began)
    for v in ["FURA_FILES", "FURA_CACHE", "FURA_LIBS"] {
        std::env::set_var(v, phone::told(v).unwrap_or_default());
    }
    std::env::set_var("FURA_VGMSTREAM", Path::new(&std::env::var("FURA_LIBS").unwrap()).join("libvgmstream.so"));
    std::panic::set_hook(Box::new(|why| no_window(&why.to_string())));
    let options = eframe::NativeOptions { android_app: Some(app), ..Default::default() };
    let made = eframe::run_native("Fura3DXPlus Car Converter", options, Box::new(|cc| {
        let _ = phone::WINDOW.set(cc.egui_ctx.clone());
        Ok(Box::new(App::new(cc)))
    }));
    if let Err(e) = made {
        no_window(&e.to_string());
    }
}

#[cfg(target_os = "android")]
fn no_window(why: &str) {
    phone::call("broken", why, "");
}

#[cfg(not(target_os = "android"))]
fn main() {
    #[cfg(any(debug_assertions, feature = "hooks"))]
    let size = hooks::size();
    #[cfg(not(any(debug_assertions, feature = "hooks")))]
    let size = [980.0, 680.0];
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default().with_title("Fura3DXPlus Car Converter").with_app_id("fura3dxplus-cars").with_inner_size(size).with_min_inner_size([size[0].min(740.0), 500.0]).with_drag_and_drop(true),
        ..Default::default()
    };
    // (without OpenGL, as in some virtual machines, eframe panics or returns an error: say so, a double-clicked program has no console)
    std::panic::set_hook(Box::new(|why| no_window(&why.to_string())));
    if let Err(e) = eframe::run_native("Fura3DXPlus Car Converter", options, Box::new(|cc| Ok(Box::new(App::new(cc))))) {
        no_window(&e.to_string());
    }
}

#[cfg(not(target_os = "android"))]
fn no_window(why: &str) {
    let text = format!("This window stopped working. It needs a graphics driver with OpenGL.\n\n{why}");
    eprintln!("{text}");
    rfd::MessageDialog::new().set_level(rfd::MessageLevel::Error).set_title("Fura3DXPlus Car Converter").set_description(text).show();
    std::process::exit(1);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn saves() {
        let (mut s, ctx) = (Saves::default(), egui::Context::default());
        let told = |code: &str| Told { ok: true, notes: vec!["a note".into()], code: code.into(), text: String::new() };
        let wait = |s: &mut Saves| (0..500).find_map(|_| {
            std::thread::sleep(Duration::from_millis(10));
            Some(s.ended()).filter(|e| !e.is_empty())
        }).expect("a save that ends");
        let (go, slow) = channel::<String>();
        s.start(7, told("A"), &ctx, move || slow.recv().unwrap());
        s.start(8, told("B"), &ctx, || "No room.".into());
        assert_eq!(wait(&mut s), [(8, Told { ok: false, text: "No room.".into(), ..told("B") })]);
        assert!(s.ended().is_empty() && s.0.len() == 1, "the slow one is still being saved");
        go.send(String::new()).unwrap();
        assert_eq!(wait(&mut s), [(7, told("A"))]);
        assert!(s.0.is_empty());
        s.0.push((9, told("C"), channel().1)); // (its thread is gone)
        assert!(s.ended().iter().all(|(car, t)| *car == 9 && !t.ok && !t.text.is_empty()) && s.0.is_empty());
    }

    #[test]
    fn ids() {
        let taken = ["a", "a_2", &"x".repeat(40)].iter().map(|s| s.to_string()).collect();
        assert_eq!(super::free_id("b", &taken), "b");
        assert_eq!(super::free_id("a", &taken), "a_3");
        assert_eq!(super::free_id(&"x".repeat(40), &taken), format!("{}_2", "x".repeat(37)));
    }
}
