# Fura3DXPlus Car Converter

Turns car mods made for Assetto Corsa into car packs (`.F3DLC`) for [Fura3DXPlus](https://github.com/FuraHan/Fura3DXPlus), from version `v1.8.0` on. It is a program with a window for Windows, Linux and Android.

The car keeps its model, its paints, its badge and its engine sound. It gets dials in the arcade's look and drives as one of the game's own cars. What the game does with a pack: [`CUSTOM_CARS.md`](https://github.com/FuraHan/Fura3DXPlus/blob/main/docs/features/CUSTOM_CARS.md).

## Use
Download it from the [releases page](https://github.com/FuraHan/Fura3DXPlus-CarConverter/releases/latest).

1. Drop a mod on the window: its folder, or the `.zip` as you downloaded it. Unpack `.7z` and `.rar` first.
2. Press a car to change its name, manufacturer, base car, engine sound or dials. Everything has a suggestion already.
3. Choose where to save. With the game on the same computer, choose the game's folder.
4. Press `Convert`. A car takes 3 to 30 seconds on a PC, longer on a phone, and up to 1 GB of memory.

On a phone, bring the packs in with `EXTRAS > DLC MANAGER > IMPORT`. On a Switch, put them into the game's `dlc` folder.

**To change a pack you made,** drop its `.F3DLC` on the window, or the game's `dlc` folder to see all packs in it. Name, manufacturer, base car and dials can be changed without the mod, and its engine sound swapped for the game's. Everything else stays as it is, its ID too. Not on Android.

[`app/README.txt`](app/README.txt) comes with the programs. It says how to start them on each system.

**What does not work:** mods whose files their makers have locked, and characters that a script moves in a way the converter does not know. The page `Log` says why.

**Where it was tried:** Linux, Windows in Wine, Android in an emulator. Not yet on a real Windows PC.

## Run it from the source
It needs a [Fura3DXPlus](https://github.com/FuraHan/Fura3DXPlus) folder beside this one, as it uses the game's model writer and font. If yours is somewhere else, give its path in `FURA3DXPLUS`.
```bash
git clone https://github.com/FuraHan/Fura3DXPlus.git
git clone https://github.com/FuraHan/Fura3DXPlus-CarConverter.git && cd Fura3DXPlus-CarConverter
python3 -m venv .venv && .venv/bin/pip install numpy pillow
g++ -O2 -shared -fPIC '-DMESHOPTIMIZER_API=extern "C" __attribute__((visibility("default")))' -o meshopt/simplify.so meshopt/*.cpp
.venv/bin/python convert.py <mod folder> out        # writes out/<id>.F3DLC; --help lists the choices
```
Python 3.12 or newer. A mod with a compressed sound file also needs [vgmstream](https://vgmstream.org)'s `vgmstream-cli` in `PATH`.

## Build the programs
```bash
.venv/bin/python package.py                         # all three into out/app/; or: package.py windows
```
Linux only. The tools it needs, the tests and how the converter works: [`docs/NOTES.md`](docs/NOTES.md).

## Licence and credits
MIT: [`LICENSE`](LICENSE). By FuraHan, with the work of [kaiffu](https://github.com/kaiffu207-bit) on Assetto Corsa mods: [`NOTICE.md`](NOTICE.md).
