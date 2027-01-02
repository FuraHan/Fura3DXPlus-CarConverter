//! Runs app.py, the converter, and hands on what it says. All the work is done there; this program shows choices and progress.
use eframe::egui;
use serde::Deserialize;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::{channel, Receiver, Sender};
use std::thread;

/// a car as app.py list describes it
#[derive(Debug, Default, Clone, Deserialize)]
#[serde(default)]
pub struct Info {
    pub path: String,
    pub id: String,
    pub name: String,
    pub maker: String,
    pub gears: u32,
    pub power: u32,
    pub paints: u32,
    pub runs: bool,
    pub base: String,
    pub sounds: Vec<String>,
    pub silent: String,
    pub dial: String,
    pub picture: String,
    /// a pack made before, in place of a mod
    pub pack: bool,
    /// the mod's ID, once it is converted
    pub code: String,
}

/// one of the game's cars a pack can drive as
#[derive(Debug, Default, Clone, Deserialize)]
pub struct Base {
    pub id: String,
    pub name: String,
    pub gears: u32,
    pub power: u32,
}

/// one line of app.py list
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Found {
    pub bases: Vec<Base>,
    pub kinds: Vec<String>,
    #[serde(rename = "mod")]
    pub from: String,
    pub car: Option<Info>,
    pub problem: String,
}

#[derive(Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Told {
    pub ok: bool,
    pub notes: Vec<String>,
    /// the mod's ID, for people
    pub code: String,
    pub text: String,
}

/// one line of app.py run
#[derive(Debug, PartialEq)]
pub enum Mark {
    Car(usize),
    Bar(f32, String),
    Told(usize, Told),
}

pub fn mark(line: &str) -> Option<Mark> {
    let (head, rest) = line.strip_prefix("[FURA_")?.split_once(']')?;
    let (kind, n) = head.split_once(' ')?;
    match kind {
        "STEP" => Some(Mark::Car(n.split_once('/')?.0.parse::<usize>().ok()?.checked_sub(1)?)),
        "BAR" => Some(Mark::Bar(n.split_once(' ')?.0.parse::<f32>().ok()?.clamp(0.0, 1.0), rest.trim().into())),
        "CAR" => Some(Mark::Told(n.parse().ok()?, serde_json::from_str(rest).ok()?)),
        _ => None,
    }
}

pub enum Event {
    Out(String),
    Err(String),
    Done(i32),
}

/// where Python and the converter are
#[derive(Clone)]
pub struct Tools {
    pub python: PathBuf,
    pub script: PathBuf,
}

impl Tools {
    /// Android starts programs only from the app's own library folder
    #[cfg(target_os = "android")]
    pub fn at(dir: &Path) -> Option<Tools> {
        let t = Tools { python: Path::new(&std::env::var_os("FURA_LIBS")?).join("libpyrun.so"), script: dir.join("converter/app.py") };
        std::env::set_var("FURA_PYTHON", dir.join("python"));
        (t.python.is_file() && t.script.is_file()).then_some(t)
    }

    /// in a package's folder: python/ and converter/ beside each other
    #[cfg(not(target_os = "android"))]
    pub fn at(dir: &Path) -> Option<Tools> {
        let python = dir.join(if cfg!(windows) { "python/python.exe" } else { "python/bin/python3" });
        let t = Tools { python, script: dir.join("converter/app.py") };
        (t.python.is_file() && t.script.is_file()).then_some(t)
    }

    /// beside this program, or, while it is being worked on, in the folder of its sources
    fn find() -> Option<Tools> {
        let exe = std::env::current_exe().ok()?;
        let beside = exe.parent().and_then(Tools::at);
        #[cfg(any(debug_assertions, feature = "hooks"))]
        let beside = beside.or_else(|| exe.ancestors().map(|d| Tools { python: d.join(".venv/bin/python"), script: d.join("app.py") }).find(|t| t.python.is_file() && t.script.is_file()));
        beside
    }
}

/// the converter, unpacked first when this program carries it (that takes a moment, once)
#[allow(unused_variables)]
pub fn ready(base: &Path) -> Result<Tools, String> {
    #[cfg(feature = "packed")]
    {
        let dir = base.join(concat!("program-", env!("FURA_PAYLOAD_ID")));
        unpack(include_bytes!(env!("FURA_PAYLOAD")), &dir).map_err(|e| format!("The converter could not be unpacked into {}: {e}", dir.display()))?;
        // (an older version's: a folder in use cannot be renamed, so a window that is still open keeps its own)
        for f in std::fs::read_dir(base).into_iter().flatten().flatten().filter(|f| f.path() != dir && f.file_name().to_string_lossy().starts_with("program-")) {
            let gone = base.join("work-old");
            if std::fs::rename(f.path(), &gone).is_ok() {
                let _ = std::fs::remove_dir_all(&gone);
            }
        }
        return Tools::at(&dir).ok_or("A part of the converter is missing. A virus scanner may have taken it away.".into());
    }
    #[allow(unreachable_code)]
    Tools::find().ok_or("This program belongs beside its folders converter and python. Get the whole package again.".into())
}

/// every file that is not there in its full length: a first start that was cut off, or a file somebody deleted, is put right by the next one
#[cfg(feature = "packed")]
fn unpack(zip: &[u8], dir: &Path) -> Result<(), String> {
    let mut z = zip::ZipArchive::new(std::io::Cursor::new(zip)).map_err(|e| e.to_string())?;
    for i in 0..z.len() {
        let mut f = z.by_index(i).map_err(|e| e.to_string())?;
        let to = dir.join(f.enclosed_name().ok_or("an odd name")?);
        if f.is_dir() || std::fs::metadata(&to).is_ok_and(|m| m.len() == f.size()) {
            continue;
        }
        std::fs::create_dir_all(to.parent().unwrap()).and_then(|_| std::io::copy(&mut f, &mut std::fs::File::create(&to)?)).map_err(|e| e.to_string())?;
    }
    Ok(())
}

pub fn quiet(cmd: &mut Command) -> &mut Command {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // (no console window)
    }
    cmd
}

/// a running app.py and everything it started
pub struct Job {
    pid: u32,
    pub rx: Receiver<Event>,
}

impl Job {
    /// asks the whole group to stop (Python then tidies up after itself), and ends what is left after a moment
    pub fn stop(&self) {
        let pid = self.pid;
        if cfg!(windows) {
            let _ = quiet(&mut Command::new("taskkill")).args(["/T", "/F", "/PID", &pid.to_string()]).stdout(Stdio::null()).stderr(Stdio::null()).status();
            return;
        }
        let kill = move |sig: &str| {
            let _ = Command::new("kill").args([sig, "--", &format!("-{pid}")]).stdout(Stdio::null()).stderr(Stdio::null()).status();
        };
        kill("-INT");
        // (its own process group, so nothing else can have this number while one of its programs lives)
        thread::spawn(move || {
            thread::sleep(std::time::Duration::from_secs(3));
            kill("-KILL");
        });
    }
}

fn read_lines(from: impl Read, tx: &Sender<Event>, ctx: &egui::Context, wrap: fn(String) -> Event) {
    let mut r = BufReader::new(from);
    let mut buf = Vec::new();
    while r.read_until(b'\n', &mut buf).is_ok_and(|n| n > 0) {
        let _ = tx.send(wrap(String::from_utf8_lossy(&buf).trim_end().to_string()));
        ctx.request_repaint();
        buf.clear();
    }
}

/// app.py with these arguments; its temporary files go into `work`, which is thrown away with the window
pub fn start(t: &Tools, work: &Path, args: &[String], ctx: &egui::Context) -> Result<Job, String> {
    let mut cmd = Command::new(&t.python);
    cmd.args(["-X", "utf8", "-u", "-B", "-s", "-E"]).arg(&t.script).args(args).current_dir(work);
    for v in ["TMPDIR", "TEMP", "TMP"] {
        cmd.env(v, work);
    }
    quiet(&mut cmd).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }
    let mut child = cmd.spawn().map_err(|e| format!("The converter could not be started: {e}"))?;
    let (tx, rx) = channel();
    let job = Job { pid: child.id(), rx };
    let (out, err) = (child.stdout.take().unwrap(), child.stderr.take().unwrap());
    let (tx2, ctx2, ctx) = (tx.clone(), ctx.clone(), ctx.clone());
    let e = thread::spawn(move || read_lines(err, &tx2, &ctx2, Event::Err));
    thread::spawn(move || {
        read_lines(out, &tx, &ctx, Event::Out);
        let _ = e.join();
        let code = child.wait().ok().and_then(|s| s.code()).unwrap_or(-1);
        let _ = tx.send(Event::Done(code));
        ctx.request_repaint();
    });
    Ok(job)
}

pub fn open(path: &Path) {
    let opener = if cfg!(windows) { "explorer" } else { "xdg-open" };
    let _ = Command::new(opener).arg(path).spawn();
}

/// where the packs go for the folder the person chose, and whether that is a game's: the game looks into dlc/, beside its data/
pub fn target(chosen: &Path) -> (PathBuf, bool) {
    let game = |d: &Path| d.join("data/menu.bin").is_file() || d.join("dlc").is_dir();
    if chosen.file_name().is_some_and(|n| n.eq_ignore_ascii_case("dlc")) {
        return (chosen.into(), true);
    }
    // (the folder with the program in it is one below: output/linux, output/windows)
    match [Some(chosen), chosen.parent()].into_iter().flatten().find(|d| game(d)) {
        Some(d) if d == chosen || std::fs::read_dir(chosen).is_ok_and(|l| l.flatten().any(|f| f.file_name().to_string_lossy().starts_with("Fura3DXPlus"))) => (d.join("dlc"), true),
        _ => (chosen.into(), false),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn marks() {
        assert_eq!(mark("[FURA_STEP 2/3] A car"), Some(Mark::Car(1)));
        assert_eq!(mark("[FURA_BAR 0.70 -1] its sound"), Some(Mark::Bar(0.7, "its sound".into())));
        assert_eq!(mark(r#"[FURA_CAR 1] {"ok": false, "text": "a]b"}"#), Some(Mark::Told(1, Told { ok: false, notes: vec![], code: String::new(), text: "a]b".into() })));
        for odd in ["[FURA_STEP 0/3] x", "[FURA_BAR x y] z", "[FURA_CAR 1] {", "[FURA_", "plain", ""] {
            assert_eq!(mark(odd), None);
        }
    }

    #[test]
    fn targets() {
        let d = std::env::temp_dir().join(format!("fura-cars-test-{}", std::process::id()));
        for s in ["game/data", "game/linux", "game/save", "plain"] {
            std::fs::create_dir_all(d.join(s)).unwrap();
        }
        std::fs::write(d.join("game/data/menu.bin"), "").unwrap();
        std::fs::write(d.join("game/linux/Fura3DXPlus"), "").unwrap();
        for (s, want, game) in [("game", "game/dlc", true), ("game/linux", "game/dlc", true), ("game/dlc", "game/dlc", true), ("game/save", "game/save", false), ("plain", "plain", false)] {
            assert_eq!(target(&d.join(s)), (d.join(want), game), "{s}");
        }
        let _ = std::fs::remove_dir_all(&d);
    }
}
