//! The pages (Cars, Save to, Log), the side menu and the bottom bar.
use crate::theme::*;
use crate::phone::{self, PHONE};
use crate::worker::{self, Base};
use crate::{App, Ask, Car, Ended, Page, State};
use eframe::egui::{self, pos2, vec2, Align2, Color32, Pos2, Rect, Sense, TextureHandle, Ui, UiBuilder};
use std::path::{Path, PathBuf};

const L: Align2 = Align2::LEFT_CENTER;
const R: Align2 = Align2::RIGHT_CENTER;
const C: Align2 = Align2::CENTER_CENTER;
const NAV_W: f32 = 200.0;
const GAP: f32 = 24.0;
const BAR_H: f32 = 60.0;
/// where a choice begins in its row
const COL: f32 = 170.0;
/// below this width: tabs instead of the side menu, and shorter words
const NARROW: f32 = 600.0;
/// the dials in the order they are shown, and their names
const DIALS: [(&str, &str); 10] = [("standard", "STANDARD"), ("formula", "FORMULA"), ("race", "RACE"), ("tuner", "TUNER"), ("digital", "DIGITAL"), ("meter", "METER"), ("classic", "CLASSIC"),
    ("screen", "SCREEN"), ("dials", "TWO DIALS"), ("turbo", "TURBO")];

fn at(q: Rect, x: f32, y: f32) -> Pos2 {
    q.min + vec2(x, y)
}
fn sized(at: Pos2, w: f32, h: f32) -> Rect {
    Rect::from_min_size(at, vec2(w, h))
}

/// a path's last part, for the person
pub fn short(p: &Path) -> String {
    p.file_name().map_or_else(|| p.to_string_lossy(), |n| n.to_string_lossy()).into_owned()
}

fn narrow(ui: &Ui) -> bool {
    ui.ctx().screen_rect().width() < NARROW
}

/// where the packs go, for the person
fn place(out: &Path, game: bool) -> String {
    if game { "the game's DLC folder".into() } else if PHONE { "Downloads".into() } else { short(out) }
}

fn count(n: usize) -> String {
    if n == 1 { "1 car".into() } else { format!("{n} cars") }
}

/// the picture as large as goes into q
fn pic(ui: &Ui, t: Option<&TextureHandle>, q: Rect) {
    let Some(t) = t else { return fill(ui.painter(), q, 0, black(0.3)) };
    let s = t.size_vec2();
    let k = (q.width() / s.x).min(q.height() / s.y);
    ui.painter().image(t.id(), Rect::from_center_size(q.center(), s * k), Rect::from_min_max(Pos2::ZERO, pos2(1.0, 1.0)), Color32::WHITE);
}

/// a field to type in; whether it was left
fn typing(ui: &mut Ui, e: Rect, id: &str, s: &mut String, hint: &str, most: usize) -> bool {
    fill(ui.painter(), e, 0, black(0.55));
    if PHONE {
        // (a field here gets no keyboard: Java asks in a window of its own)
        let (t, col) = if s.is_empty() { (hint, white(0.6)) } else { (s.as_str(), INK) };
        text(ui.painter(), pos2(e.left() + 10.0, e.center().y), L, &fit(ui.painter(), t, &reg(14.0), e.width() - 20.0), reg(14.0), col);
        if button(ui, e, id).clicked() {
            phone::call("ask", &format!("{id}\n{most}\n{hint}"), s);
        }
        return phone::told(&format!("typed {id}")).map(|t| *s = t).is_some();
    }
    let field = egui::TextEdit::singleline(s).frame(false).font(reg(14.0)).text_color(INK).vertical_align(egui::Align::Center).id_salt(id).char_limit(most)
        .hint_text(egui::RichText::new(hint).color(white(0.6)));
    // (a child of its own: Ui::put would move the next row up under this field)
    ui.new_child(UiBuilder::new().max_rect(e.shrink2(vec2(10.0, 2.0))).id_salt(id)).add_sized(vec2(e.width() - 20.0, e.height() - 4.0), field).lost_focus()
}

#[cfg(target_os = "android")]
fn pick_out(_: &Path) -> Option<PathBuf> {
    None
}
#[cfg(not(target_os = "android"))]
fn pick_out(now: &Path) -> Option<PathBuf> {
    let d = rfd::FileDialog::new().set_title("The folder for the packs");
    if now.is_dir() { d.set_directory(now) } else { d }.pick_folder()
}

fn named(ui: &mut Ui, name: &str) -> (Rect, Rect) {
    let q = row(ui, 40.0, false);
    text(ui.painter(), pos2(q.left() + 18.0, q.center().y), L, name, semi(14.0), INK);
    (q, Rect::from_min_max(at(q, if narrow(ui) { 146.0 } else { COL }, 5.0), q.max - vec2(14.0, 5.0)))
}

#[cfg(target_os = "android")]
fn pick(_: bool) -> Vec<PathBuf> {
    vec![]
}
#[cfg(not(target_os = "android"))]
fn pick(folder: bool) -> Vec<PathBuf> {
    if folder {
        return rfd::FileDialog::new().set_title("The mod's folder").pick_folder().into_iter().collect();
    }
    rfd::FileDialog::new().set_title("The mod as you downloaded it, or a car pack").add_filter("Mods and packs", &["zip", "F3DLC", "f3dlc"]).pick_files().unwrap_or_default()
}

/// a car's choices below its row
fn choices(ui: &mut Ui, c: &mut Car, bases: &[Base]) {
    let (_, e) = named(ui, "NAME");
    typing(ui, e, "NAME", &mut c.name, &c.info.name, 60);
    let (_, e) = named(ui, "MANUFACTURER");
    typing(ui, e, "MANUFACTURER", &mut c.maker, "Without one it is under OTHERS", 24);
    drives_as(ui, c, bases);
    if c.info.pack && (c.info.runs || c.info.dial.is_empty()) {
        let (q, e) = named(ui, "ALL ELSE");
        text(ui.painter(), pos2(e.left(), q.center().y), L, &fit(ui.painter(), "Stays as it is", &reg(13.0), e.width()), reg(13.0), SOFT);
    }
    if c.info.pack && c.info.runs {
        return;
    }
    if c.info.runs {
        let (_, e) = named(ui, "SOUND");
        let w = ((e.width() - 6.0) / 2.0).min(190.0);
        let words = if narrow(ui) { ["FOOTSTEPS", "WIND TOO"] } else { ["FOOTSTEPS ONLY", "WALLS AND WIND TOO"] };
        for (i, (k, s)) in [("none", words[0]), ("all", words[1])].into_iter().enumerate() {
            if chip(ui, sized(pos2(e.left() + i as f32 * (w + 6.0), e.top()), w, 30.0), s, c.sound == k, "sound") {
                c.sound = k.into();
            }
        }
        return;
    }
    let (q, e) = named(ui, "ENGINE SOUND");
    if c.info.sounds.is_empty() {
        let s = fit(ui.painter(), &format!("The game's, as {}", c.info.silent), &reg(13.0), e.width());
        text(ui.painter(), pos2(e.left(), q.center().y), L, &s, reg(13.0), SOFT);
    } else {
        let w = ((e.width() - 12.0) / 3.0).min(130.0);
        let all = [("keep", "AS IT IS"), ("ext", "OUTSIDE"), ("int", "INSIDE"), ("none", if narrow(ui) { "GAME'S" } else { "THE GAME'S" })];
        for (i, (k, s)) in all.into_iter().filter(|(k, _)| *k == "none" || c.info.sounds.iter().any(|x| x == k)).enumerate() {
            if chip(ui, sized(pos2(e.left() + i as f32 * (w + 6.0), e.top()), w, 30.0), s, c.sound == k, "sound") {
                c.sound = k.into();
            }
        }
    }
    if !c.info.dial.is_empty() {
        dials(ui, c);
    }
}

/// what the choice is called that was made before the person's
fn first(c: &Car) -> &'static str {
    if c.info.pack { "Now" } else { "Suggested" }
}

fn drives_as(ui: &mut Ui, c: &mut Car, bases: &[Base]) {
    let words = |b: &Base| format!("{} gears, {} hp", b.gears, b.power);
    let (q, e) = named(ui, "DRIVES AS");
    let r = button(ui, e, "base");
    fill(ui.painter(), e, 0, black(0.55));
    let Some(now) = bases.iter().find(|b| b.id == c.base) else { return };
    let t = text(ui.painter(), pos2(e.left() + 14.0, e.center().y), L, &now.name, reg(14.0), INK);
    let note = if c.base == c.info.base { format!("{}: {}", first(c), words(now)) } else { words(now) };
    let small = narrow(ui);
    if !small {
        let note = fit(ui.painter(), &note, &reg(12.5), e.right() - t.right() - 50.0);
        text(ui.painter(), pos2(e.right() - 32.0, e.center().y), R, &note, reg(12.5), SOFT);
    }
    triangle(ui.painter(), pos2(e.right() - 16.0, e.center().y), true);
    let id = ui.id().with("bases");
    if r.clicked() {
        ui.memory_mut(|m| m.toggle_popup(id));
    }
    let plain = ui.style().clone();
    {
        let s = ui.style_mut();
        s.visuals.window_fill = Color32::from_rgb(0x2c, 0x2c, 0x2c);
        s.visuals.window_stroke = egui::Stroke::new(1.0_f32, Color32::from_rgb(0x0b, 0x0b, 0x0b));
        s.visuals.menu_corner_radius = egui::CornerRadius::ZERO;
        // (up or down, wherever there is more room)
        let (above, below) = (e.top() - TITLE_H, ui.ctx().screen_rect().bottom() - e.bottom());
        let side = if below > 260.0 || below > above { egui::AboveOrBelow::Below } else { egui::AboveOrBelow::Above };
        egui::popup::popup_above_or_below_widget(ui, id, &if small { r.with_new_rect(q) } else { r }, side, egui::PopupCloseBehavior::CloseOnClick, |ui| {
            ui.spacing_mut().item_spacing.y = 1.0;
            egui::ScrollArea::vertical().max_height((below.max(above) - 30.0).min(320.0)).show(ui, |ui| {
                let mut order: Vec<&Base> = bases.iter().collect();
                order.sort_by_key(|b| b.id != c.info.base); // (the suggested one first)
                for b in order {
                    let (q, _) = ui.allocate_exact_size(vec2(ui.available_width(), if small { 40.0 } else { 28.0 }), Sense::hover());
                    let r = button(ui, q, ("base", &b.id));
                    if b.id == c.base { plate(ui.painter(), q, true) } else if r.hovered() { fill(ui.painter(), q, 0, white(0.12)) }
                    text(ui.painter(), pos2(q.left() + 12.0, q.center().y), L, &b.name, reg(14.0), INK);
                    let s = if b.id != c.info.base { words(b) } else if small { first(c).into() } else { format!("{}: {}", first(c), words(b)) };
                    text(ui.painter(), pos2(q.right() - 12.0, q.center().y), R, &s, reg(12.5), SOFT);
                    if r.clicked() {
                        c.base = b.id.clone();
                    }
                }
            });
        });
    }
    ui.set_style(plain);
}

fn dials(ui: &mut Ui, c: &mut Car) {
    let w = ui.available_width();
    let cols = if w > 640.0 { 10 } else { 5 };
    let (cw, rows) = ((w - 20.0) / cols as f32, DIALS.len().div_ceil(cols));
    let ch = (cw * 0.72).clamp(74.0, 110.0) + 18.0;
    let q = row(ui, 34.0 + rows as f32 * ch, false);
    text(ui.painter(), at(q, 18.0, 17.0), L, "DIALS", semi(14.0), INK);
    let best = DIALS.iter().find(|d| d.0 == c.info.dial).map_or("", |d| d.1);
    text(ui.painter(), pos2(q.right() - 14.0, q.top() + 17.0), R, &format!("{}: {best}", first(c)), reg(12.5), SOFT);
    for (i, (kind, name)) in DIALS.into_iter().enumerate() {
        let d = sized(at(q, 10.0 + (i % cols) as f32 * cw, 30.0 + (i / cols) as f32 * ch), cw - 4.0, ch - 4.0);
        let r = button(ui, d, ("dial", kind));
        let on = c.dial == kind;
        if on { plate(ui.painter(), d, true) } else { fill(ui.painter(), d, 0, if r.hovered() { black(0.15) } else { black(0.35) }) }
        let inner = Rect::from_min_max(d.min + vec2(5.0, 5.0), d.max - vec2(5.0, 19.0));
        if let Some(t) = c.dials.get(kind) {
            pic(ui, Some(t), inner);
        }
        text(ui.painter(), pos2(d.center().x, d.bottom() - 10.0), C, name, semi(if cw < 80.0 { 9.5 } else { 11.0 }), if on { INK } else { SOFT });
        if r.clicked() {
            c.dial = kind.into();
        }
    }
}

fn about(c: &Car, small: bool) -> String {
    let i = &c.info;
    let mut s: Vec<String> = if i.pack { vec!["Car pack".into()] } else { vec![] };
    if !c.maker.is_empty() {
        s.push(c.maker.clone());
    }
    if i.runs {
        s.push(if small { "a character" } else { "a character who runs" }.into());
        return s.join(", ");
    }
    if i.gears > 0 {
        s.push(format!("{} gear{}", i.gears, if i.gears == 1 { "" } else { "s" }));
    }
    if i.power > 0 && !i.pack {
        s.push(format!("{} hp", i.power));
    }
    s.push(if i.paints == 1 { "1 paint".into() } else { format!("{} paints", i.paints) });
    s.join(", ")
}

impl App {
    pub fn draw(&mut self, ctx: &egui::Context) {
        egui::CentralPanel::default().frame(egui::Frame::NONE).show(ctx, |ui| {
            let mut q = ui.max_rect();
            if PHONE {
                // (the status bar, a camera hole and the row of buttons are over the window)
                while let Some(t) = phone::told("room") {
                    self.room = t.split(' ').map(|n| n.parse().unwrap_or(0.0)).collect();
                }
                fill(ui.painter(), q, 0, Color32::BLACK);
                if let [t, b] = self.room[..] {
                    let k = ui.ctx().pixels_per_point();
                    q = Rect::from_min_max(q.min + vec2(0.0, t / k), q.max - vec2(0.0, b / k));
                }
            }
            let small = narrow(ui);
            let left = if small { 196.0 } else { NAV_W + GAP };
            let title = match self.page {
                Page::Cars => "Cars",
                Page::SaveTo => "Save to",
                Page::Log => "Log",
            };
            backdrop(ui.painter(), q, title, left, env!("CARGO_PKG_VERSION"));
            let edge = if small { 6.0 } else { 14.0 };
            let bar = Rect::from_min_max(pos2(q.left() + edge, q.bottom() - BAR_H - edge), q.max - vec2(edge, edge));
            if self.ask.is_some() {
                ui.disable();
            }
            if small { self.tabs(ui, sized(at(q, 0.0, TITLE_H + 6.0), q.width(), 44.0)) } else { self.side(ui, sized(at(q, 0.0, TITLE_H + 12.0), NAV_W, 300.0)) }
            let main = Rect::from_min_max(if small { at(q, 0.0, TITLE_H + 58.0) } else { at(q, left, TITLE_H + 12.0) }, pos2(q.right(), bar.top() - 10.0));
            ui.scope_builder(UiBuilder::new().max_rect(main).id_salt("page"), |ui| {
                egui::ScrollArea::vertical().id_salt(title).auto_shrink(false).show(ui, |ui| {
                    egui::Frame::NONE.inner_margin(egui::Margin { right: if small { 0 } else { 22 }, ..Default::default() }).show(ui, |ui| match self.page {
                        Page::Cars => self.cars_page(ui),
                        Page::SaveTo => self.save_page(ui),
                        Page::Log => self.log_page(ui),
                    });
                });
            });
            self.bar(ui, bar);
        });
        if let Some(a) = self.ask {
            self.question(ctx, a);
        }
    }

    fn tabs(&mut self, ui: &mut Ui, area: Rect) {
        let w = (area.width() - 4.0) / 3.0;
        for (i, (page, name)) in [(Page::Cars, "Cars"), (Page::SaveTo, "Save to"), (Page::Log, "Log")].into_iter().enumerate() {
            let q = sized(at(area, i as f32 * (w + 2.0), 0.0), w, area.height());
            plate(ui.painter(), q, page == self.page);
            if button(ui, q, ("nav", i)).clicked() {
                self.page = page;
            }
            text(ui.painter(), q.center(), C, name, semi(15.0), INK);
        }
    }

    fn side(&mut self, ui: &mut Ui, area: Rect) {
        let on = self.cars.iter().filter(|c| c.on).count();
        let cars = match (&self.run, &self.ended) {
            (Some(_), _) => "Working".into(),
            (_, Some(e)) => format!("{} finished", e.good),
            _ if self.cars.is_empty() => "None yet".into(),
            _ => format!("{on} of {} chosen", self.cars.len()),
        };
        let (out, game) = worker::target(Path::new(self.folder.trim()));
        let to = if game { "The game's DLC folder".into() } else { fit(ui.painter(), &short(&out), &reg(12.5), NAV_W - 34.0) };
        for (i, (page, name, note)) in [(Page::Cars, "Cars", cars), (Page::SaveTo, "Save to", to), (Page::Log, "Log", String::new())].into_iter().enumerate() {
            let q = sized(at(area, 0.0, i as f32 * 54.0), NAV_W, 50.0);
            plate(ui.painter(), q, page == self.page);
            if button(ui, q, ("nav", i)).clicked() {
                self.page = page;
            }
            text(ui.painter(), at(q, 22.0, if note.is_empty() { 25.0 } else { 17.0 }), L, name, semi(17.0), INK);
            text(ui.painter(), at(q, 22.0, 37.0), L, &note, reg(12.5), SOFT);
        }
    }

    // ---------------------------------------------------------------------------------------------------------------- Cars
    fn cars_page(&mut self, ui: &mut Ui) {
        if !self.broken.is_empty() {
            let h = height(ui, ui.available_width() - 36.0, &self.broken, semi(15.0));
            let q = row(ui, h + 32.0, true);
            wrapped(ui.painter(), at(q, 18.0, 16.0), q.width() - 36.0, &self.broken, semi(15.0), INK);
            return;
        }
        let editing = self.run.is_none() && self.ended.is_none();
        if let Some(e) = &self.ended {
            let (away, clear, log) = result(ui, e, &self.cars);
            if log {
                self.page = Page::Log;
            }
            if away {
                self.put_away();
            }
            if clear {
                self.clear();
            }
            ui.add_space(4.0);
        } else if editing {
            if self.cars.is_empty() && self.looking.is_none() && self.adding.is_empty() && !self.copying { self.empty(ui) } else { self.more(ui) }
            ui.add_space(4.0);
        }
        let mut gone = None;
        for (i, (name, words)) in self.problems.iter().enumerate() {
            let w = ui.available_width() - 110.0;
            let q = row(ui, height(ui, w, words, reg(13.0)) + 42.0, true);
            let s = fit(ui.painter(), name, &semi(14.0), w);
            text(ui.painter(), at(q, 18.0, 18.0), L, &s, semi(14.0), PEACH);
            wrapped(ui.painter(), at(q, 18.0, 30.0), w, words, reg(13.0), INK);
            // (its number is in the button's name: two of them may have the same words)
            if ui.push_id(i, |ui| link(ui, pos2(q.right() - 18.0, q.center().y), "Close")).inner.clicked() {
                gone = Some(i);
            }
        }
        if let Some(i) = gone {
            self.problems.remove(i);
        }
        for i in 0..self.cars.len() {
            if editing {
                self.car(ui, i);
            } else if self.cars[i].state != State::No {
                let q = outcome(ui, &self.cars[i]);
                // (the list goes along with the work; in between it can be scrolled by hand)
                if let Some(r) = self.run.as_mut().filter(|r| r.cars[r.cur] == i && r.shown != Some(i)) {
                    r.shown = Some(i);
                    ui.scroll_to_rect(q.expand2(vec2(0.0, 130.0)), None);
                }
            }
        }
    }

    fn empty(&mut self, ui: &mut Ui) {
        let q = row(ui, 230.0, false);
        let (p, i, x, y) = (ui.painter().clone(), q.shrink(12.0), q.center().x, q.center().y);
        for e in [[i.left_top(), i.right_top()], [i.right_top(), i.right_bottom()], [i.right_bottom(), i.left_bottom()], [i.left_bottom(), i.left_top()]] {
            p.extend(egui::Shape::dashed_line(&e, egui::Stroke::new(1.5_f32, white(0.5)), 8.0, 6.0));
        }
        let small = narrow(ui);
        text(&p, pos2(x, y - 62.0), C, if PHONE { "Choose an Assetto Corsa car mod" } else { "Drop an Assetto Corsa car mod here" }, semi(if small { 18.5 } else { 21.0 }), INK);
        let words = ["Its folder, or the .zip as you downloaded it.", if PHONE { "All cars in it are found." } else { "Or a car pack (.F3DLC), to change it." }];
        if small {
            text(&p, pos2(x, y - 36.0), C, words[0], reg(14.0), SOFT);
            text(&p, pos2(x, y - 17.0), C, words[1], reg(14.0), SOFT);
        } else {
            text(&p, pos2(x, y - 24.0), C, &words.join(" "), reg(14.0), SOFT);
        }
        for (k, s) in ["Folder", if PHONE { "Zip file" } else { "File" }].into_iter().enumerate() {
            if pill(ui, sized(pos2(x - 134.0 + k as f32 * 140.0, y + 8.0), 128.0, 40.0), s, true, 15.0).clicked() {
                self.choose(k == 0);
            }
        }
    }

    fn choose(&mut self, folder: bool) {
        if PHONE {
            self.copying = true;
            phone::call("pick", if folder { "folder" } else { "zip" }, &self.work.join("mods").to_string_lossy());
        } else {
            self.add(pick(folder));
        }
    }

    fn more(&mut self, ui: &mut Ui) {
        let q = row(ui, 44.0, false);
        let y = q.center().y;
        let looking = self.looking.is_some() || !self.adding.is_empty() || self.copying;
        let small = narrow(ui);
        let s = if self.copying { "COPYING THE MOD" } else if looking { "LOOKING AT THE MOD" } else if small { "ADD A MOD" } else { "ADD ANOTHER MOD" };
        let t = text(ui.painter(), pos2(q.left() + 18.0, y), L, s, semi(14.0), INK);
        let b = |k: f32| if small { sized(pos2(q.right() - 6.0 - k * 84.0, y - 16.0), 80.0, 32.0) } else { sized(pos2(q.right() - 14.0 - k * 92.0, y - 15.0), 86.0, 30.0) };
        if looking {
            // (a light that runs, as nobody knows how long a large zip takes)
            let track = Rect::from_min_max(pos2(t.right() + 18.0, y - 4.0), pos2(b(1.0).left() - 18.0, y + 4.0));
            let k = ((ui.input(|i| i.time) * 0.6) % 1.0) as f32;
            fill(ui.painter(), track, 0, Color32::from_rgb(0x0c, 0x0c, 0x0c));
            let a = track.left() + track.width() * k;
            fill(ui.painter(), Rect::from_min_max(pos2(a, track.top()), pos2((a + track.width() * 0.18).min(track.right()), track.bottom())), 0, ORANGE);
            ui.ctx().request_repaint_after(std::time::Duration::from_millis(40));
        } else {
            if q.width() > 700.0 {
                text(ui.painter(), pos2(t.right() + 20.0, y), L, "Or a car pack. Drop it here", reg(13.0), SOFT);
            }
            for (k, s) in [(3.0, "Folder"), (2.0, if PHONE { "Zip file" } else { "File" })] {
                if pill(ui, b(k).translate(vec2(if small { 0.0 } else { -10.0 }, 0.0)), s, false, 13.5).clicked() {
                    self.choose(k == 3.0);
                }
            }
        }
        if !self.copying && pill(ui, b(1.0), "Clear", false, 13.5).clicked() {
            if self.cars.iter().any(Car::edited) { self.ask = Some(Ask::Clear) } else { self.clear() }
        }
    }

    /// a car's row, and its choices when it is open
    fn car(&mut self, ui: &mut Ui, i: usize) {
        let open = self.open == Some(i);
        let c = &mut self.cars[i];
        let small = narrow(ui);
        let right = if small { 96.0 } else { 212.0 };
        let q = row(ui, 56.0, open);
        let r = button(ui, Rect::from_min_max(q.min, pos2(q.right() - right, q.bottom())), ("car", i));
        let r2 = button(ui, Rect::from_min_max(pos2(q.right() - 44.0, q.top()), q.max), ("fold", i));
        pic(ui, c.picture.as_ref(), sized(at(q, 12.0, 4.0), 82.0, 48.0));
        let (p, col) = (ui.painter(), if c.on { INK } else { white(0.55) });
        let room = q.width() - 108.0 - right - 4.0;
        text(p, at(q, 108.0, 18.0), L, &fit(p, if c.name.trim().is_empty() { &c.info.name } else { &c.name }, &semi(16.0), room), semi(16.0), col);
        text(p, at(q, 108.0, 39.0), L, &fit(p, &about(c, small), &reg(12.5), room), reg(12.5), if c.on { SOFT } else { col });
        if small {
            let b = Rect::from_center_size(pos2(q.right() - 68.0, q.center().y), vec2(26.0, 26.0));
            fill(ui.painter(), b, 0, black(0.6));
            if c.on {
                check(ui.painter(), b.center(), 19.0, 3.0, ORANGE);
            }
            if button(ui, Rect::from_center_size(b.center(), vec2(48.0, 48.0)), ("on", i)).clicked() {
                c.on = !c.on;
            }
        }
        for (k, (s, on)) in [("ON", true), ("OFF", false)].into_iter().enumerate().filter(|_| !small) {
            if chip(ui, sized(pos2(q.right() - 206.0 + 82.0 * k as f32, q.center().y - 15.0), 76.0, 30.0), s, c.on == on, ("on", i)) {
                c.on = on;
            }
        }
        triangle(ui.painter(), pos2(q.right() - 24.0, q.center().y), open);
        if open {
            let (top, was) = (ui.cursor().top(), c.edited());
            ui.push_id(("choices", i), |ui| egui::Frame::NONE.inner_margin(egui::Margin { left: 14, ..Default::default() }).show(ui, |ui| choices(ui, c, &self.bases)));
            if c.info.pack && c.edited() != was {
                c.on = !was;
            }
            fill(ui.painter(), Rect::from_min_max(pos2(q.left(), top - 4.0), pos2(q.left() + 5.0, ui.cursor().top() - 4.0)), 0, ORANGE);
            ui.add_space(4.0);
        }
        if r.clicked() || r2.clicked() {
            self.open = if open { None } else { Some(i) };
        }
    }

    // ------------------------------------------------------------------------------------------------------------- Save to
    fn save_page(&mut self, ui: &mut Ui) {
        let (out, game) = worker::target(Path::new(self.folder.trim()));
        let w = ui.available_width() - 36.0;
        if PHONE {
            for (name, words) in [
                ("DOWNLOADS", "The packs go into this phone's Downloads. In the game: EXTRAS > DLC MANAGER > IMPORT, then choose them there."),
                ("WHILE IT WORKS", "Keep this window open. If you go to another app, Android may pause it or end it. The packs that are finished stay."),
                ("SHARING", "Share only packs of mods whose makers allow it. A pack holds the mod's model, pictures and sound."),
            ] {
                let q = row(ui, 44.0 + height(ui, w, words, reg(13.5)), false);
                text(ui.painter(), at(q, 18.0, 21.0), L, name, semi(15.0), INK);
                wrapped(ui.painter(), at(q, 18.0, 34.0), w, words, reg(13.5), SOFT);
            }
            return;
        }
        let note = "Any folder. If the game is on this computer, choose its folder: the packs then go where the game looks for them.";
        let line = if !out.is_absolute() {
            "Choose a folder".into()
        } else if game {
            format!("This is the game's. The packs go into {}, and the cars are there the next time the game starts.", out.display())
        } else {
            "In the game: EXTRAS > DLC MANAGER > IMPORT.".into()
        };
        let (nh, lh) = (height(ui, w, note, reg(13.0)), height(ui, w - 20.0, &line, semi(13.0)));
        let q = row(ui, 34.0 + nh + 58.0 + lh, false);
        text(ui.painter(), at(q, 18.0, 21.0), L, "FOLDER FOR THE PACKS", semi(15.0), INK);
        wrapped(ui.painter(), at(q, 18.0, 34.0), w, note, reg(13.0), SOFT);
        let e = sized(at(q, 18.0, 42.0 + nh), w - 114.0, 32.0);
        ui.add_enabled_ui(self.run.is_none(), |ui| {
            let mut changed = typing(ui, e, "folder", &mut self.folder, "Choose a folder", 4000);
            if pill(ui, sized(pos2(e.right() + 12.0, e.top() - 2.0), 102.0, 36.0), "Choose", false, 14.0).clicked() {
                if let Some(p) = pick_out(&out) {
                    self.folder = p.to_string_lossy().into_owned();
                    changed = true;
                }
            }
            if changed {
                self.remember();
            }
        });
        if out.is_absolute() {
            check(ui.painter(), pos2(q.left() + 25.0, e.bottom() + 18.0), 10.0, 2.0, GREEN);
        }
        wrapped(ui.painter(), pos2(q.left() + 38.0, e.bottom() + 10.0), w - 20.0, &line, semi(13.0), INK);
        for (name, words) in [
            ("A PHONE OR A SWITCH", "Copy the .F3DLC files to it. Phone: anywhere, for example Downloads. Switch: the game's folder dlc on the card. Then, in the game: EXTRAS > DLC MANAGER > IMPORT."),
            ("SHARING", "Share only packs of mods whose makers allow it. A pack holds the mod's model, pictures and sound."),
        ] {
            let q = row(ui, 44.0 + height(ui, w, words, reg(13.0)), false);
            text(ui.painter(), at(q, 18.0, 21.0), L, name, semi(15.0), INK);
            wrapped(ui.painter(), at(q, 18.0, 34.0), w, words, reg(13.0), SOFT);
        }
    }

    // ----------------------------------------------------------------------------------------------------------------- Log
    fn log_page(&mut self, ui: &mut Ui) {
        let q = row(ui, 38.0, false);
        let s = if self.log.is_empty() { "Nothing has run yet." } else { "What the converter said" };
        text(ui.painter(), at(q, 18.0, 19.0), L, s, semi(14.0), INK);
        if self.log.is_empty() {
            return;
        }
        if link(ui, pos2(q.right() - 18.0, q.center().y), "Copy all").clicked() {
            if PHONE { drop(phone::call("copy", &self.log.join("\n"), "")) } else { ui.ctx().copy_text(self.log.join("\n")) }
        }
        let h = (ui.clip_rect().bottom() - ui.cursor().top() - 4.0).max(160.0);
        let (q, _) = ui.allocate_exact_size(vec2(ui.available_width(), h), Sense::hover());
        fill(ui.painter(), q, 0, Color32::from_rgb(0x16, 0x16, 0x16));
        ui.scope_builder(UiBuilder::new().max_rect(q.shrink2(vec2(12.0, 8.0))), |ui| {
            let f = egui::FontId::monospace(12.5);
            let line = ui.fonts(|x| x.row_height(&f));
            ui.spacing_mut().item_spacing.y = 1.0;
            egui::ScrollArea::both().id_salt("lines").auto_shrink(false).stick_to_bottom(true).show_rows(ui, line, self.log.len(), |ui, range| {
                for l in &self.log[range] {
                    let l = if l.is_empty() { " " } else { l };
                    ui.add(egui::Label::new(egui::RichText::new(l).font(f.clone()).color(SOFT)).selectable(true).extend());
                }
            });
        });
    }

    // ---------------------------------------------------------------------------------------------------------- bottom bar
    fn bar(&mut self, ui: &mut Ui, q: Rect) {
        bottom_bar(ui.painter(), q);
        let (p, ctx) = (ui.painter().clone(), ui.ctx().clone());
        let b = Rect::from_min_max(pos2(q.right() - if narrow(ui) { 164.0 } else { 226.0 }, q.top() + 9.0), pos2(q.right() - 14.0, q.bottom() - 9.0));
        let (x, mid, room) = (q.left() + 22.0, q.center().y, b.left() - q.left() - 44.0);
        if let Some(r) = &self.run {
            let el = r.since.elapsed().as_secs();
            let rw = text(&p, pos2(x + room, mid - 12.0), R, &format!("{}:{:02}", el / 60, el % 60), reg(13.0), INK).width();
            let what = if r.what.is_empty() { String::new() } else { format!(", {}", r.what) };
            let s = if r.stopping { "Stopping".into() } else if narrow(ui) { format!("{} of {}{what}", r.cur + 1, r.cars.len()) } else { format!("Car {} of {}: {}{what}", r.cur + 1, r.cars.len(), self.cars[r.cars[r.cur]].name) };
            text(&p, pos2(x, mid - 12.0), L, &fit(&p, &s, &semi(14.0), room - rw - 16.0), semi(14.0), INK);
            let t = sized(pos2(x, mid + 6.0), room, 11.0);
            fill(&p, t, 0, Color32::from_rgb(0x0c, 0x0c, 0x0c));
            fill(&p, sized(t.min, room * (r.cur as f32 + r.part) / r.cars.len() as f32, 11.0), 0, ORANGE);
            if !r.stopping && pill(ui, b, "Stop", false, 16.0).clicked() {
                self.stop();
            }
            return;
        }
        let say = |s: &str, sub: &str| {
            text(&p, pos2(x, mid - if sub.is_empty() { 0.0 } else { 9.0 }), L, &fit(&p, s, &semi(15.0), room), semi(15.0), INK);
            text(&p, pos2(x, mid + 11.0), L, &fit(&p, sub, &reg(13.0), room), reg(13.0), SOFT);
        };
        if let Some(e) = self.ended.as_ref().filter(|e| e.good > 0) {
            say(&format!("{} in {}", if e.good == 1 { "1 pack".into() } else { format!("{} packs", e.good) }, place(&e.out, e.game)), if narrow(ui) { "Then in the game: IMPORT" } else { "Share only packs of mods whose makers allow it." });
            if pill(ui, b, if PHONE { "Open Downloads" } else { "Open folder" }, true, if PHONE { 15.0 } else { 18.0 }).clicked() {
                if PHONE { drop(phone::call("downloads", "", "")) } else { worker::open(&e.out) }
            }
            return;
        }
        let on = self.cars.iter().filter(|c| c.on).count();
        let (out, game) = worker::target(Path::new(self.folder.trim()));
        if !self.broken.is_empty() {
            say("The converter is not complete", "");
        } else if self.tools.is_none() {
            say("Getting ready", "This takes a moment the first time.");
        } else if self.cars.is_empty() {
            say("Add a car mod to begin", if PHONE { "" } else { "You can also drop it on this window." });
        } else if on == 0 && self.cars.iter().all(|c| c.info.pack) {
            say("Nothing is changed yet", "Open a car and change something about it.");
        } else if on == 0 {
            say("No car is chosen", "Set at least one to ON.");
        } else if !out.is_absolute() {
            say("Choose where the packs go", "");
            if pill(ui, b, "Go to Save to", true, 16.0).clicked() {
                self.page = Page::SaveTo;
            }
        } else {
            if narrow(ui) { say(&count(on), &format!("Into {}", place(&out, game))) } else { say(&format!("{}, into {}", count(on), place(&out, game)), &out.to_string_lossy()) }
            if self.looking.is_none() && !self.copying && pill(ui, b, if self.ended.is_some() { "Try again" } else if self.cars.iter().all(|c| !c.on || c.info.pack) { "Save" } else { "Convert" }, true, 18.0).clicked() {
                self.put_away();
                self.go(false, &ctx);
            }
        }
    }

    fn question(&mut self, ctx: &egui::Context, ask: Ask) {
        let all = ctx.screen_rect();
        egui::Area::new("question".into()).order(egui::Order::Foreground).fixed_pos(all.min).show(ctx, |ui| {
            ui.allocate_rect(all, Sense::click());
            fill(ui.painter(), all, 0, black(0.6));
            let w = (all.width() - 24.0).min(460.0);
            let q = Rect::from_center_size(all.center(), vec2(w, 178.0));
            bottom_bar(ui.painter(), q);
            if self.run.as_ref().is_some_and(|r| r.stopping) {
                text(ui.painter(), q.center(), C, "Stopping", semi(18.0), INK);
                return;
            }
            let (title, words, yes, no) = match ask {
                Ask::Close => ("Cars are still being converted".into(), "Stop it and close the window? The packs that are finished stay.", "Stop and close", "Keep working"),
                Ask::Replace(1) => ("One of these cars is there already".into(), "Its pack in that folder is replaced by the new one.", "Replace it", "Go back"),
                Ask::Replace(n) => (format!("{n} of these cars are there already"), "Their packs in that folder are replaced by the new ones.", "Replace them", "Go back"),
                Ask::Clear => ("Clear the list?".into(), "The names and choices you made are lost. Mods and finished packs stay where they are.", "Clear", "Go back"),
            };
            text(ui.painter(), at(q, 26.0, 36.0), L, &title, semi(18.0), INK);
            wrapped(ui.painter(), at(q, 26.0, 56.0), w - 52.0, words, reg(14.0), INK);
            let y = q.bottom() - 62.0;
            let b = ((w - 64.0) / 2.0).min(196.0);
            let sure = pill(ui, sized(pos2(q.left() + 26.0, y), b, 42.0), yes, false, 15.0).clicked();
            if pill(ui, sized(pos2(q.right() - 26.0 - b, y), b, 42.0), no, true, 15.0).clicked() || ui.input(|i| i.key_pressed(egui::Key::Escape)) {
                self.ask = None;
            } else if sure {
                match ask {
                    Ask::Close if self.run.is_none() => ctx.send_viewport_cmd(egui::ViewportCommand::Close), // (it finished while the question stood there)
                    Ask::Close => self.stop(),
                    Ask::Replace(_) => {
                        self.ask = None;
                        self.go(true, ctx);
                    }
                    Ask::Clear => {
                        self.ask = None;
                        self.clear();
                    }
                }
            }
        });
    }
}

/// how the last run ended, above the cars: (put it away, clear the list, open the log)
fn result(ui: &mut Ui, e: &Ended, cars: &[Car]) -> (bool, bool, bool) {
    let words = match (e.good, e.game) {
        (0, _) => "No pack was made.",
        (_, true) => "Start the game: they are on the maker row, to the right. Phone or Switch: EXTRAS > DLC MANAGER > IMPORT.",
        _ => "In the game: EXTRAS > DLC MANAGER > IMPORT. Then they are on the maker row, to the right.",
    };
    let small = narrow(ui);
    let w = ui.available_width() - 36.0;
    let wh = height(ui, w, words, reg(13.5));
    let q = row(ui, if small { 36.0 + wh + 40.0 } else { 62.0 }, true);
    let s = if e.stopped { format!("STOPPED: {} OF {} ARE FINISHED", e.good, count(e.all).to_uppercase()) } else { format!("FINISHED: {} OF {}", e.good, count(e.all).to_uppercase()) };
    if e.good == e.all {
        check(ui.painter(), at(q, 26.0, 21.0), 13.0, 2.4, GREEN);
    }
    text(ui.painter(), at(q, if e.good == e.all { 42.0 } else { 18.0 }, 21.0), L, &s, semi(15.0), INK);
    if small {
        wrapped(ui.painter(), at(q, 18.0, 36.0), w, words, reg(13.5), INK);
    } else {
        text(ui.painter(), at(q, 18.0, 44.0), L, &fit(ui.painter(), words, &reg(13.5), w), reg(13.5), INK);
    }
    let y = if small { q.bottom() - 18.0 } else { q.top() + 21.0 };
    let away = link(ui, pos2(q.right() - 18.0, y), "Back to the list").clicked();
    let clear = link(ui, pos2(q.right() - 140.0, y), "Clear").clicked();
    let mut log = false;
    for (i, c) in cars.iter().enumerate() {
        let State::Failed(why) = &c.state else { continue };
        let w = ui.available_width() - if small { 126.0 } else { 226.0 };
        let q = row(ui, (height(ui, w, why, reg(13.0)) + if small { 68.0 } else { 42.0 }).max(58.0), false);
        pic(ui, c.picture.as_ref(), sized(at(q, 12.0, 5.0), 82.0, 48.0));
        text(ui.painter(), at(q, 108.0, 19.0), L, &fit(ui.painter(), &format!("{} did not work", c.name), &semi(15.0), w), semi(15.0), PEACH);
        wrapped(ui.painter(), at(q, 108.0, 31.0), w, why, reg(13.0), INK);
        log |= ui.push_id(i, |ui| link(ui, pos2(q.right() - 18.0, if small { q.bottom() - 18.0 } else { q.center().y }), "Open the log")).inner.clicked();
    }
    (away, clear, log)
}

/// a car while the converter works, and afterwards
fn outcome(ui: &mut Ui, c: &Car) -> Rect {
    let (s, col, notes) = match &c.state {
        State::Done(n) => ("Finished", INK, n.join(". ")),
        State::Working => ("Working on it", INK, String::new()),
        State::Waiting => ("Waiting", SOFT, String::new()),
        _ => return Rect::NOTHING, // (what failed stands above)
    };
    let small = narrow(ui);
    let mut line = if !notes.is_empty() { notes } else if small { s.into() } else { about(c, small) };
    if matches!(c.state, State::Done(_)) && !c.info.code.is_empty() {
        line += &format!(". ID {}", c.info.code);
    }
    let w = ui.available_width() - 108.0 - if small { 44.0 } else { 140.0 };
    let q = row(ui, (height(ui, w, &line, reg(12.5)) + 40.0).max(56.0), c.state == State::Working);
    pic(ui, c.picture.as_ref(), sized(at(q, 12.0, 4.0), 82.0, 48.0));
    text(ui.painter(), at(q, 108.0, 18.0), L, &fit(ui.painter(), &c.name, &semi(16.0), w), semi(16.0), INK);
    wrapped(ui.painter(), at(q, 108.0, 31.0), w, &line, reg(12.5), SOFT);
    let t = if small { Rect::from_min_size(q.right_center() - vec2(12.0, 0.0), vec2(0.0, 0.0)) } else { text(ui.painter(), pos2(q.right() - 18.0, q.center().y), R, s, semi(13.0), col) };
    if matches!(c.state, State::Done(_)) {
        check(ui.painter(), pos2(t.left() - 14.0, q.center().y), 11.0, 2.2, GREEN);
    }
    q
}
