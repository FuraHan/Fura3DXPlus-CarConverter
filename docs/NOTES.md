# How the converter works, its tests and its traps

## The files

| File | What it does |
|---|---|
| `convert.py` | one mod into one pack |
| `kn5.py`, `reduce.py`, `meshopt/` | reads the model, leaves out what never shows, reduces the rest |
| `acdata.py` | the mod's name, power, gears and other numbers, from `data/` or `data.acd` |
| `names.py`, `dials.py` | draw the menus' pictures and the race's dials |
| `sound.py` | reads the mod's sound bank |
| `runner.py` | characters who run |
| `basecars.py` | the game's cars a pack can drive as |
| `repack.py` | changes a finished pack: name, manufacturer, base car, dials |
| `app.py` | what the window asks: finds the cars in a folder or `.zip`, converts a list of them |
| `app/` | the window, in Rust with egui |
| `package.py` | the finished programs |
| `measure.py` | how loud the game's own engines are, for the sound's volume |

From the game's folder come `tools/stage/pack.py` (writes the model file) with its helpers, and the font of the menu pictures.

## A pack
A `.F3DLC` is a `.zip` with:

- `manifest.json`: `"type": "car"`, name, manufacturer, base car, number of paints, dials, gears, the mod's ID.
- `car.wpk`: the model, 16,000 triangles for the body.
- `names.bin`: the pictures for the menus and the dials.
- `sound.bin`: the engine, if the mod's could be read.

**Base car.** The car drives as one of the game's own: the one with the nearest number of gears, then the nearest power. The game's hidden cars (Special Vehicles) are not among them, as the game refuses a pack that drives as one. So a weak car can be quicker than it should be. The reflection picture is taken from that car in the game, not put into the pack.

**ID** (`car_source`). The start of the SHA-256 of the mod's biggest `.kn5`. It is the same from a `.zip` or a folder, whatever name is chosen, so a versus shows the same mod to everyone who has it. Another version of a mod has another ID.

**Paints.** A car whose paint is all on one picture has it as `body01.dds`. Then a livery of `EXTRAS > MODS` can go on it.

**Sound.** The loops of the mod's `sfx/*.bank`, with the engine speeds they were recorded at and the author's own volume curves. `--sound ext` is the engine from outside (the default), `int` as heard in the car, `none` the base car's. Tyres, wind and hits are the game's own. If the bank cannot be read, the base car's engine stays, and the converter says why.

**Dials.** Assetto Corsa mods have no picture of a dial, so `dials.py` draws them, with the mod's own rev limit. The manifest says what moves and how, so a new kind needs no new game. At most 8 parts, pictures up to 512 x 512. The right edge of all dials lies at 229, or the touch layout cuts them off. The kinds: `formula` for a single-seater and `standard` for all others are the defaults. The rest are chosen by name: `race`, `tuner`, `digital`, `meter`, `classic`, and `screen`, `dials`, `turbo` after kaiffu's.

**Gears.** The pack has only the number of gears. With more gears than the base car, the numbers on the gear pattern change: 8 gears are 3 to 8. With `GEARS: CAR'S OWN` in the game, the car really has that many.

## Characters
A mod with `animations/uma_idle`, `_walk`, `_jog` and `_run.ksanim` is a character. The converter works out its bones and writes 73 stills: one standing, and 24 of a whole step each for walk, jog and run. The game shows them by speed. A still has 9,000 triangles (`--runner-tris`), and the pack takes about 26 MB unpacked. Footsteps are its only sound. It has no dials.

A mod in 14 stiff parts (`SP_BODY`, `SP_LTHIGH` and so on) which a script moves in Assetto Corsa gets a walk, a jog and a run of our own (`own_step()`). The script itself is not read.

Not done: a blend from one way of running to the next, leaning into bends, voices.

## Tests
```bash
.venv/bin/python test_convert.py                    # a made-up mod; 5 seconds
.venv/bin/python test_samples.py <mods> <scratch>   # real mods, damaged files, every dial and base car; 95 seconds
app/drive.sh <list> <out>                           # the window by script, with pictures
```
`test_samples.py` needs two mods that are not in this repository (its head names them), and `vgmstream-cli` in `PATH`.

## Building the programs
`package.py` needs mingw (`x86_64-w64-mingw32`), podman, a JDK, the Android SDK in `~/Android/Sdk` with NDK 28, and Rust 1.92.0 by `rustup-init` in the game's `.super3dx/carconv/rust` (`RUSTUP_HOME` is `rustup` there, `CARGO_HOME` is `cargo`), with the targets `x86_64-pc-windows-gnu` and `aarch64-linux-android`. It downloads the rest into `.super3dx/carconv/dl` and checks each file.

To try the window alone:
```bash
T=$PWD/../Fura3DXPlus/.super3dx/carconv/rust
RUSTUP_HOME=$T/rustup CARGO_HOME=$T/cargo PATH=$T/cargo/bin:$PATH cargo run --manifest-path app/Cargo.toml
```
Below 600 points of width it has the phone's layout, on a PC too (`FURA_CARS_SIZE=412x880`).

The Android app is signed with the release key, `~/.android/fura3dxplus-cars-release.keystore` with its password in the `.pass` file beside it. It is never in git. Android takes an update only with the same key, so keep a copy. Without it, `package.py` signs with a test key that it makes.

## Traps
- **FreeType on Android:** the ready-made one (Chaquopy, 2.9.1) puts bold letters on top of each other. `native.sh` builds a current one.
- **`jni` 0.22** stopped at once in the emulator. `Cargo.lock` keeps 0.21, `android-activity` 0.6.0 and `webbrowser` 1.0.6: no `cargo update` without a try there.
- **vgmstream** refuses a sound bank with anything behind it: `sound.py` cuts it to its length.
- **Linux:** the native parts are built in an Ubuntu 22.04 container, or older systems cannot load them.
- **`data.acd`** is locked with the name the mod's folder had at first. After a renaming, the name is looked for in `sfx/GUIDs.txt` and the files' names. A wrong name gives text that looks almost right: only a `[SECTION]` line proves it.
- **Locked models:** a `.kn5` encrypted with Custom Shaders Patch ends with `__AC_SHADERS_PATCH_KN5ENC_v1__` and otherwise reads like any other. Its corners and normals are scrambled and its pictures are 70 bytes each: the car came out as a crumpled shell. `kn5.py` refuses it. That is the maker's choice, so we do not decrypt it.
- **Letters the menus do not have:** Libre Franklin has no Japanese, Chinese or Korean. Such letters are left out of a name. If nothing is left, the car or paint is called by its folder, and the converter says so.
- **Upper and lower case:** mods write `Skins` or `SFX` as they like. Use `acdata.at()`, never a plain path.
- **A folder on Android** is copied before it is read, and `Mod.java` copies only what the converter opens. A file that the converter reads from now on has to be named there too.
- **Hidden inner parts** eat the triangles. What is left out before the reduction decides the look more than the reducer's settings: 2.5 % of the picture wrong against 10 %, both at 16,000 triangles.
- **Paint and reflection:** the number of a material in the pack is the paint's share. 8000 of 10000 means little reflection.
- **Carbon:** Assetto Corsa multiplies it by a fine pattern where the picture's alpha is 0. Without that, carbon is white.
- **Colours** picked in Assetto Corsa are in the skin's own copy of the detail picture (`metal_detail.dds`): each skin's own file first, or the car is white. Colours from CSP's `ext_config.ini` are not read.
- **meshoptimizer's pruning** can throw a whole part away in one step. `reduce()` then tries again without it.
