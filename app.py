#!/usr/bin/env python3
"""What the window (app/) asks of the converter. It answers in lines: JSON, and marks the window reads.

    app.py list <work folder> <mod>...     each car in a mod: a folder, a folder with several, or a .zip (its cars are unpacked into the work folder); or a pack made before
    app.py dials <car folder or pack> <out folder> a picture of every kind of dial with this car's numbers, <kind>.rgba (u32 w, u32 h, pixels)
    app.py run <jobs.json>                 {"out": folder, "cars": [{"path", "id", "name", "maker", "base", "sound", "dial"}]}: converts them one after the other; a car with "pack" is a pack that is changed ("sound": keep or none)

run says [FURA_STEP i/n] name, [FURA_BAR part seconds] what, and for each car [FURA_CAR i] {"ok": true, "file": ..., "notes": [...]} or {"ok": false, "text": why}."""
import argparse
import json
import os
import shutil
import struct
import sys
import traceback
import zipfile

import acdata
import convert
import dials
import kn5
import names
import repack
import runner
import sound
from acdata import at, inside
from basecars import CARS

CAR_MARKS = ("ui/ui_car.json", "data.acd", "data/car.ini", "collider.kn5")
DEEP = 6  # (content/cars/<car> in a folder or two)


def why(e):
    """an error in words, for the window"""
    if isinstance(e, (SystemExit, kn5.BadModel, sound.NoSound, repack.NoPack)):
        s = str(e)
        return s[:1].upper() + s[1:] + "."
    if isinstance(e, MemoryError):
        return "This computer has too little free memory for it."
    if isinstance(e, OSError):
        return "%s: %s." % (e.strerror or e, os.path.basename(str(e.filename or "")) or "a file")
    return "Something in this mod is not as in others (%s: %s). The log has the details." % (type(e).__name__, e)


def is_car(folder, alone):
    """alone: the person chose this very folder, so a model is enough"""
    return bool(convert.models(folder)) and (alone or any(os.path.exists(at(folder, m)) for m in CAR_MARKS))


def cars_in(folder, deep=0):
    if is_car(folder, False):
        return [folder]
    found = [c for d in inside(folder) if os.path.isdir(d) and not os.path.islink(d) and deep < DEEP for c in cars_in(d, deep + 1)]
    return found or ([folder] if deep == 0 and is_car(folder, True) else [])


def unpack(path, work):
    """the cars of a .zip in folders of their own (short ones: Windows has a limit); each one's folder"""
    if not zipfile.is_zipfile(path):
        raise SystemExit("it is not a .zip, or it is damaged: download it again")
    with zipfile.ZipFile(path) as z:
        files = {}
        for i in z.infolist():
            folder, _, name = i.filename.replace("\\", "/").rpartition("/")
            if name:
                files.setdefault(folder, {})[name.lower()] = i
        cars = [f for f, names in files.items() if any(n.endswith(".kn5") and "collider" not in n for n in names)
                and (any(m in names for m in CAR_MARKS) or any(m.rpartition("/")[2] in files.get(d, {}) for m in CAR_MARKS if "/" in m
                                                               for d in files if d.lower() == (f + "/" if f else "") + m.rpartition("/")[0]))]
        if not cars:
            inner = [n for names in files.values() for n in names if n.endswith((".zip", ".7z", ".rar"))]
            raise SystemExit("there is no car in it" + (", only another archive (%s): unpack it first" % inner[0] if inner else ""))
        mine = [(k, f, i) for i in z.infolist() if not i.is_dir() for k, f in enumerate(cars) if not f or i.filename.replace("\\", "/").startswith(f + "/")]
        need, free = sum(i.file_size for _, _, i in mine), shutil.disk_usage(work).free
        if need > free - (200 << 20):
            raise SystemExit("it needs %.1f GB of free space to unpack, there are %.1f" % (need / 1e9, free / 1e9))
        place = len(os.listdir(work))
        out = [os.path.join(work, str(place + k), os.path.basename(f) or os.path.splitext(os.path.basename(path))[0]) for k, f in enumerate(cars)]
        print("Unpacking %s: %d files, %.0f MB" % (os.path.basename(path), len(mine), need / 1e6), flush=True)
        for k, f, i in mine:
            i.filename = i.filename.replace("\\", "/")[len(f) + 1 if f else 0:]
            try:
                z.extract(i, out[k])  # (it keeps to the folder, whatever the name says)
            except RuntimeError:
                raise SystemExit("it has a password: unpack it first") from None
            except (zipfile.BadZipFile, EOFError, NotImplementedError, zipfile.zlib.error):
                raise SystemExit("it is damaged (%s): download it again" % os.path.basename(i.filename)) from None
        return out


def drop_copy(path):
    """Android: the app's own copy of a .zip goes once its cars are unpacked, or cannot be. Only that app sets FURA_CACHE, so a person's file stays"""
    cache = os.environ.get("FURA_CACHE")
    if cache and os.path.realpath(path).startswith(os.path.join(os.path.realpath(cache), "")):
        try:
            os.remove(path)
        except OSError:
            traceback.print_exc()


def plain_picture(im, path):
    with open(path, "wb") as f:
        f.write(struct.pack("<II", *im.size) + im.convert("RGBA").tobytes())
    return path


def small(im, w, h):
    im = im.convert("RGBA")
    im.thumbnail((w, h))
    return im


def about(folder, work):
    """a car as the window shows it, before it is converted"""
    info, runs = acdata.ui(folder), runner.is_runner(folder)
    name = str(info.get("name") or "").strip() or os.path.basename(folder)
    gears, power, gauge = acdata.gears(folder), acdata.power(info), None if runs else acdata.gauge(folder)
    sounds, silent = [], ""
    if not runs:
        for kind in ("ext", "int"):
            try:
                sound.plan(folder, *acdata.revs(folder), "engine_" + kind)
                sounds.append(kind)
            except sound.NoSound as e:
                silent = str(e)
    skins = [d for d in inside(at(folder, "skins")) if os.path.isdir(d)][:convert.MAX_PAINTS]
    n = len([f for f in os.listdir(work) if f.endswith(".rgba")])
    picture = (convert.first_picture(skins[0], *(("livery.png", "preview.jpg") if runs else ("preview.jpg", "preview.png", "livery.png"))) if skins else None) or convert.badge_of(folder)
    badge = convert.badge_of(folder)
    return {
        "path": folder, "id": convert.pack_id(folder), "name": convert.plain(name, 60) or convert.plain(os.path.basename(folder), 60) or convert.pack_id(folder), "maker": convert.plain(str(info.get("brand") or ""), 24), "author": convert.plain(str(info.get("author") or ""), 40),
        "gears": gears, "power": round(power), "paints": max(1, len(skins)), "runs": runs, "base": convert.base_for(6, 380) if runs else convert.base_for(gears, power),
        "sounds": sounds, "silent": silent if not sounds else "", "dial": acdata.dial(info) if gauge else "",
        "picture": plain_picture(small(picture, 640, 400), os.path.join(work, "%d.rgba" % n)) if picture else "",
        "badge": plain_picture(small(badge, 128, 128), os.path.join(work, "%d.rgba" % (n + 1))) if badge else "",
    }


def about_pack(path, work):
    """a pack made before, as the window shows it"""
    with repack.Files(path) as files:
        m = repack.manifest(files)
        pics = repack.pictures(files)
        has_sound = repack.SOUND in files.size and bool(m.get("car_sound"))
    runs = m.get("car_dial") == "none"
    gears = str(m.get("car_gears") or "")
    pic = pics.get(names.SWATCH)
    return {
        "path": path, "pack": True, "id": m["id"], "name": str(m.get("name") or m["id"]), "maker": str(m.get("car_maker") or ""), "gears": int(gears) if gears.isdigit() else 0, "power": 0,
        "paints": sum(names.SWATCH <= k < names.COLOR for k in pics), "runs": runs, "base": m["car_base"],
        "sounds": ["keep"] if has_sound else [], "silent": "" if has_sound else "the pack has none of its own", "dial": "" if runs else repack.dial_of(m, pics)[1],
        "picture": plain_picture(pic.crop((32, 14, 96, 50)), os.path.join(work, "%d.rgba" % len(os.listdir(work)))) if pic else "",
    }


def show(**what):
    print(json.dumps(what), flush=True)


def list_cars(work, mods):
    """a line for each car; a line with "problem" for what is none"""
    os.makedirs(work, exist_ok=True)
    show(bases=[{"id": i, "name": n, "gears": g, "power": p} for i, n, g, p in CARS], kinds=list(dials.KINDS))
    for mod in map(os.path.abspath, mods):
        try:
            if os.path.exists(mod) and repack.is_pack(mod):
                show(mod=mod, car=about_pack(mod, work))
                continue
            if os.path.isdir(mod):
                cars, packs = cars_in(mod), 0
                for p in repack.inside(mod):  # (the game's folder has others too: maps, songs)
                    try:
                        show(mod=mod, car=about_pack(p, work))
                        packs += 1
                    except repack.NoPack as e:
                        print("%s: %s" % (p, why(e)), flush=True)
                if not cars and not packs:
                    raise SystemExit("there is no Assetto Corsa car in it")
            elif mod.lower().endswith((".7z", ".rar")):
                raise SystemExit("this program opens .zip only: unpack it first, then choose its folder")
            elif not os.path.exists(mod):
                raise SystemExit("it is not there any more")
            else:
                try:
                    cars = unpack(mod, work)
                finally:
                    drop_copy(mod)
        except (Exception, SystemExit) as e:
            if not isinstance(e, (SystemExit, repack.NoPack)):
                traceback.print_exc()
            show(mod=mod, problem=why(e))
            continue
        for c in cars:
            try:
                show(mod=mod, car=about(c, work))
            except (Exception, SystemExit) as e:
                traceback.print_exc()
                show(mod=mod, problem="%s: %s" % (os.path.basename(c), why(e)))


def draw_dials(folder, out):
    if repack.is_pack(folder):
        with repack.Files(folder) as files:
            m, pics = repack.manifest(files), repack.pictures(files)
        gauge, badge, gears = repack.dial_of(m, pics)[0], pics.get(names.BADGE), int(m.get("car_gears") or 0)
    else:
        gauge, badge, gears = acdata.gauge(folder), convert.badge_of(folder), acdata.gears(folder)
    if not gauge:
        raise SystemExit("the mod has no rev limit")
    os.makedirs(out, exist_ok=True)
    for k in dials.KINDS:
        plain_picture(small(dials.preview(gauge, badge, k, max(1, (gears or 6) - 2)), 280, 280), os.path.join(out, k + ".rgba"))
        show(dial=k)


def changed(car, out):
    """a pack made before, with other choices"""
    file = os.path.join(out, car["id"] + ".F3DLC")
    convert.tell(0.1, "packing")
    m, notes = repack.make(car["path"], file, car["name"], car["maker"], car["base"], car["sound"] != "none", car["dial"])
    print("%s: %.1f MB, changed from %s" % (file, os.path.getsize(file) / 1e6, car["path"]), flush=True)
    return {"ok": True, "file": file, "notes": notes, "code": convert.short_id(str(m["car_source"])) if m.get("car_source") else ""}


def run(jobs):
    n, made = len(jobs["cars"]), set()
    for i, car in enumerate(jobs["cars"]):
        print("[FURA_STEP %d/%d] %s" % (i + 1, n, car["name"]), flush=True)
        convert.tell = lambda part, label: print("[FURA_BAR %.2f -1] %s" % (part, label), flush=True)
        if car.get("pack"):  # (it keeps its ID, or the game and its saves would not know the car again)
            try:
                os.makedirs(jobs["out"], exist_ok=True)
                told = changed(car, jobs["out"])
            except (Exception, SystemExit) as e:
                if not isinstance(e, (SystemExit, repack.NoPack)):
                    traceback.print_exc()
                told = {"ok": False, "text": why(e)}
            sys.stderr.flush()
            print("[FURA_CAR %d] %s" % (i, json.dumps(told)), flush=True)
            continue
        ident, k = convert.pack_id(car.get("id") or car["path"]), 2
        while ident in made:  # (two mods whose folders are called the same)
            ident, k = "%s_%d" % (convert.pack_id(car.get("id") or car["path"])[:37], k), k + 1
        made.add(ident)
        try:
            os.makedirs(jobs["out"], exist_ok=True)
            args = [car["path"], jobs["out"], "--id=" + ident, "--name=" + car["name"], "--maker=" + car["maker"], "--base=" + car["base"], "--sound=" + car["sound"], "--dial=" + (car["dial"] or "auto")]
            told = {"ok": True, "file": convert.make_pack(convert.parser().parse_args(args)), "notes": list(convert.NOTES), "code": convert.short_id(convert.source_of(car["path"]))}
        except (Exception, SystemExit) as e:
            if not isinstance(e, (SystemExit, kn5.BadModel)):
                traceback.print_exc()
            told = {"ok": False, "text": why(e)}
        sys.stderr.flush()
        print("[FURA_CAR %d] %s" % (i, json.dumps(told)), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("list", "dials", "run"))
    ap.add_argument("rest", nargs="+")
    a = ap.parse_args()
    if a.what == "list":
        list_cars(a.rest[0], a.rest[1:])
    elif a.what == "dials":
        draw_dials(*a.rest)
    else:
        with open(a.rest[0], encoding="utf-8") as f:
            run(json.load(f))


if __name__ == "__main__":
    main()
