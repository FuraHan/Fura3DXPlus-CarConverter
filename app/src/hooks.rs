//! For the tests: FURA_CARS_DO="step;step", FURA_CARS_SIZE=WxH. Steps: x,y (press) | type=words | scroll=points | s=seconds | wait (nothing is running)
//! | shot=file.ppm | close (as the window's X) | quit
use crate::App;
use eframe::egui::{self, Event};

pub struct Hooks {
    steps: Vec<String>,
    at: usize,
    frame: u32,
    since: f64,
}

impl Hooks {
    pub fn new() -> Self {
        let all = std::env::var("FURA_CARS_DO").unwrap_or_default();
        Hooks { steps: all.split(';').filter(|s| !s.is_empty()).map(String::from).collect(), at: 0, frame: 0, since: 0.0 }
    }
}

#[cfg(not(target_os = "android"))]
pub fn size() -> [f32; 2] {
    let v = std::env::var("FURA_CARS_SIZE").unwrap_or_default();
    v.split_once('x').and_then(|(w, h)| Some([w.parse().ok()?, h.parse().ok()?])).unwrap_or([980.0, 680.0])
}

impl App {
    fn busy(&self) -> bool {
        self.tools.is_none() && self.broken.is_empty() || self.run.is_some() || self.looking.is_some() || !self.adding.is_empty() || !self.drawing.is_empty()
    }

    pub fn hook_input(&mut self, ctx: &egui::Context, raw: &mut egui::RawInput) {
        let Some(step) = self.hooks.steps.get(self.hooks.at).cloned() else { return };
        ctx.request_repaint();
        let (now, busy) = (ctx.input(|i| i.time), self.busy());
        let h = &mut self.hooks;
        if h.frame == 0 {
            h.since = now;
        }
        h.frame += 1;
        let over = match step.split_once('=') {
            Some(("s", t)) => now - h.since > t.parse().unwrap(),
            Some(("type", s)) => {
                raw.events.push(Event::Text(s.into()));
                true
            }
            Some(("scroll", y)) => {
                raw.events.push(Event::MouseWheel { unit: egui::MouseWheelUnit::Point, delta: egui::vec2(0.0, y.parse().unwrap()), modifiers: Default::default() });
                true
            }
            Some(("shot", _)) => {
                if h.frame == 8 {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
                }
                false // (hook_shot goes on once the picture is there)
            }
            _ if step == "wait" => h.frame > 3 && !busy,
            _ if step == "close" => {
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                true
            }
            _ if step == "quit" => std::process::exit(0),
            _ => {
                let (x, y) = step.split_once(',').expect("a step");
                let pos = egui::pos2(x.parse().unwrap(), y.parse().unwrap());
                match h.frame {
                    1 => raw.events.push(Event::PointerMoved(pos)),
                    3 | 4 => raw.events.push(Event::PointerButton { pos, button: egui::PointerButton::Primary, pressed: h.frame == 3, modifiers: Default::default() }),
                    _ => {}
                }
                h.frame > 5
            }
        };
        if over {
            (h.at, h.frame) = (h.at + 1, 0);
        }
    }

    pub fn hook_shot(&mut self, ctx: &egui::Context) {
        let image = ctx.input(|i| i.raw.events.iter().find_map(|e| if let Event::Screenshot { image, .. } = e { Some(image.clone()) } else { None }));
        let (Some(im), Some(out)) = (image, self.hooks.steps.get(self.hooks.at).and_then(|s| s.strip_prefix("shot="))) else { return };
        let mut o = format!("P6 {} {} 255\n", im.size[0], im.size[1]).into_bytes();
        im.pixels.iter().for_each(|c| o.extend([c.r(), c.g(), c.b()]));
        std::fs::write(out, o).unwrap();
        (self.hooks.at, self.hooks.frame) = (self.hooks.at + 1, 0);
    }
}
