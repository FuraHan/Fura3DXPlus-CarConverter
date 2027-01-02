#!/usr/bin/env python3
"""The converter against sample mods (not in this repository, never shared): test_samples.py <folder with the mods> <scratch folder> [folder with packs to compare with]
The mods it wants there: ferrari_sf25 and Formula_Uma_1.0, unpacked.
Whole mods, mods with parts missing, odd names, every choice, damaged files. A minute on 16 cores."""
import collections
import glob
import json
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODS = os.path.realpath(sys.argv[1])
F1, UMAS = os.path.join(MODS, "ferrari_sf25"), os.path.join(MODS, "Formula_Uma_1.0", "content", "cars")
UMA = os.path.join(UMAS, "formula_uma_vodka")
os.environ.setdefault("OMP_NUM_THREADS", "2")
sys.path.insert(0, HERE)
FILES = ("car.wpk", "names.bin", "sound.bin")


def app(*a):
    p = subprocess.run([sys.executable, os.path.join(HERE, "app.py"), *a], capture_output=True, text=True, encoding="utf-8")
    return p.stdout.splitlines(), p.stderr, p.returncode


def convert(path, out, **how):
    """through app.py as the window does it: its answer, the pack's files, what it wrote"""
    os.makedirs(out)
    job = os.path.join(out, "job.json")
    car = {"path": path, "name": "A car", "maker": "Maker", "base": "nis_R35", "sound": "ext", "dial": "", **how}
    with open(job, "w", encoding="utf-8") as f:
        json.dump({"out": out, "cars": [car]}, f)
    lines, err, code = app("run", job)
    got = json.loads(next(l for l in lines if l.startswith("[FURA_CAR 0]"))[13:])
    files = {}
    if got["ok"]:
        with zipfile.ZipFile(got["file"]) as z:
            files = {n: z.read(n) for n in z.namelist()}
        os.remove(got["file"])
    left = [f for f in os.listdir(out) if f != "job.json"]
    assert code == 0 and not left, (code, left)
    return got, files, "\n".join(lines) + err


def linked(src, dst, drop=(), instead={}):
    """a copy of a mod made of links, without some of its files or with others in their place"""
    os.makedirs(dst)
    for f in os.listdir(src):
        if f not in drop and f not in instead:
            os.symlink(os.path.join(src, f), os.path.join(dst, f))
    for f, data in instead.items():
        if isinstance(data, bytes):
            with open(os.path.join(dst, f), "wb") as o:
                o.write(data)
        else:
            data(os.path.join(dst, f))
    return dst


def whole(a):
    """as the packs from before (or from the other platform)"""
    path, base, work = a
    got, files, _ = convert(path, work, name=None or json.loads(app("list", work + "l", path)[0][-1])["car"]["name"])
    assert got["ok"], got
    want = {}
    with zipfile.ZipFile(os.path.join(base, os.path.basename(path) + ".F3DLC")) as z:
        want = {n: z.read(n) for n in z.namelist()}
    for n in FILES:
        assert files.get(n) == want.get(n), "%s: %s is not as before" % (path, n)
    a, b = json.loads(files["manifest.json"]), json.loads(want["manifest.json"])
    assert a["car_source"] == b.get("car_source", a["car_source"]), (a, b)  # (the packs from before the ID have none)
    assert {k: v for k, v in a.items() if k not in ("car_maker", "car_source")} == {k: v for k, v in b.items() if k not in ("car_maker", "car_source")}, (a, b)
    return os.path.basename(path) + ": as before"


def variant(a):
    name, path, how, want, work = a
    got, files, log = convert(path, work, **how)
    m = json.loads(files["manifest.json"]) if files else {}
    told = "%s: %s %s" % (name, "ok" if got["ok"] else "NO: " + got["text"], "; ".join(got.get("notes", [])))
    assert "Traceback" not in log, told + "\n" + log
    assert want(got, files, m), told + "\n" + str(m)
    return told


def variants(t):
    n = lambda s: os.path.join(t, s)
    ok = lambda got, files, m: got["ok"]
    with open(os.path.join(F1, "data.acd"), "rb") as f:
        acd = f.read()
    rng = random.Random(5)
    lower = lambda p: (os.makedirs(p), [os.symlink(os.path.join(F1, "skins", s), os.path.join(p, s)) for s in os.listdir(os.path.join(F1, "skins"))[:1]])
    long = n("long/" + "/".join(["a rather long folder name for a car mod"] * 5) + "/ferrari_sf25")
    os.makedirs(os.path.dirname(long))
    return [
        ("no ui", linked(F1, n("a/ferrari_sf25"), ["ui"]), {}, ok),
        ("no sfx", linked(F1, n("b/ferrari_sf25"), ["sfx"]), {}, lambda g, f, m: g["ok"] and "sound.bin" not in f and g["notes"]),
        ("no skins", linked(F1, n("c/ferrari_sf25"), ["skins"]), {}, lambda g, f, m: g["ok"] and m["car_colors"] == 1),
        ("no data", linked(F1, n("d/ferrari_sf25"), ["data.acd"]), {}, lambda g, f, m: g["ok"] and "car_dial" not in m and "sound.bin" not in f and len(g["notes"]) == 2),
        ("no badge", linked(F1, n("e/ferrari_sf25"), ["ui", "logo.png"]), {}, ok),
        ("renamed folder", linked(F1, n("f/F1 car (2)")), {}, lambda g, f, m: g["ok"] and m["car_gears"] == 8 and m["id"] == "f1_car_2"),
        ("japanese folder", linked(F1, n("g/フェラーリ")), {}, lambda g, f, m: g["ok"] and m["car_gears"] == 8 and m["id"].startswith("car_")),
        ("names in capitals", linked(F1, n("h/ferrari_sf25"), ["skins", "sfx", "ui"], {"SKINS": lower, "SFX": lambda p: os.symlink(os.path.join(F1, "sfx"), p), "Ui": lambda p: os.symlink(os.path.join(F1, "ui"), p)}), {},
         lambda g, f, m: g["ok"] and "sound.bin" in f and m["car_colors"] == 1),
        ("a long path", linked(F1, long), {}, ok),
        ("no model", linked(F1, n("i/ferrari_sf25"), ["sf25.kn5"]), {}, lambda g, f, m: not g["ok"] and "no .kn5" in g["text"] and "/" not in g["text"]),
        ("a locked model", linked(F1, n("j/ferrari_sf25"), [], {"sf25.kn5": b"locked" + bytes(999)}), {}, lambda g, f, m: not g["ok"] and "locked" in g["text"]),
        ("odd letters in the name", F1, {"name": 'Ferrari "<b>é\\ フ\n', "maker": "--x"}, lambda g, f, m: g["ok"] and m["name"] and m["car_maker"] == "--x"),
        ("data.acd damaged", linked(F1, n("k/ferrari_sf25"), [], {"data.acd": bytes(rng.randrange(256) for _ in range(5000)) + acd[5000:]}), {}, ok),
        ("the sounds file is empty", linked(F1, n("l/ferrari_sf25"), ["sfx"], {"sfx": lambda p: (os.makedirs(p), open(p + "/a.bank", "w").close(), open(p + "/GUIDs.txt", "w").close())}), {}, lambda g, f, m: g["ok"] and g["notes"]),
    ] + [("sound " + s, F1, {"sound": s}, lambda g, f, m, s=s: g["ok"] and ("sound.bin" in f) == (s != "none")) for s in ("int", "none")]


def packets(ogg):
    """a Vorbis file's packets"""
    out, cur, p = [], b"", 0
    while p < len(ogg):
        lace = ogg[p + 27:p + 27 + ogg[p + 26]]
        p += 27 + len(lace)
        for n in lace:
            cur, p = cur + ogg[p:p + n], p + n
            if n < 255:
                out.append(cur)
                cur = b""
    return out


def compressed(t):
    """the Ferrari's bank with its sounds as Vorbis, as most mods have them: FMOD uses libvorbis' own setups and names each by its CRC"""
    import acdata
    import sound
    for tool in ("ffmpeg", "vgmstream-cli"):
        if not shutil.which(tool) and not glob.glob(os.path.join(HERE, "vgmstream", tool + "*")):
            return "compressed sound: NOT TESTED, %s is missing" % tool
    revs = acdata.revs(F1)
    bank = sound.plan(F1, *revs, "engine_ext")[0]
    rates, heads, body = {v: k for k, v in sound.RATES.items()}, b"", b""
    for k, (rate, ch, off, n) in enumerate(bank.subs):
        raw = bank.data[bank.body + off:][:n * ch * 2]
        ogg = packets(subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(rate), "-ac", str(ch), "-i", "-", "-c:a", "libvorbis", "-q:a", "6", "-f", "ogg", "-"], input=raw, capture_output=True, check=True).stdout)
        heads += struct.pack("<QIII", 1 | rates[rate] << 1 | (ch - 1) << 5 | len(body) // 16 << 6 | n << 34, 11 << 25 | 8 << 1, zlib.crc32(ogg[2]), 0)
        body += b"".join(struct.pack("<H", len(x)) + x for x in ogg[3:]) + b"\0\0"
        body += bytes(-len(body) % 32)
    assert bank.mode == 2, bank.mode  # (16 bits, as raw takes it)
    fsb = b"FSB5" + struct.pack("<6I", 1, len(bank.subs), len(heads), 0, len(body), 15) + bank.data[bank.fsb + 28:bank.fsb + 60] + heads + body
    mod = linked(F1, os.path.join(t, "ferrari_sf25"), ["sfx"], {"sfx": os.makedirs})
    with open(os.path.join(mod, "sfx", "a.bank"), "wb") as f:
        f.write((bank.data[:bank.fsb] + fsb).ljust(len(bank.data), b"\0"))
    os.symlink(os.path.join(F1, "sfx", "GUIDs.txt"), os.path.join(mod, "sfx", "GUIDs.txt"))
    (a, said), (b, _) = (sound.make(m, *revs) for m in (mod, F1))
    assert len(a) == len(b), (len(a), len(b))
    x, y = (np.frombuffer(d, "<i2", (len(d) - 20) // 2, 20).astype(float) for d in (a, b))
    like = np.corrcoef(x, y)[0, 1]
    assert like > 0.98, "compressed sound: %.3f" % like
    return "compressed sound: %s, %.1f%% like the original" % (said, like * 100)


def small(what):
    """every kind of dial and every base car: what only the manifest and the pictures show"""
    import convert as C
    kind, base, out = what
    C.convert = lambda mod, out, *a: open(out, "wb").close() or []
    args = C.parser().parse_args([F1, out, "--id=x", "--base=" + base, "--dial=" + kind, "--sound=none"])
    sys.stdout = open(os.devnull, "w")
    os.makedirs(out)
    with zipfile.ZipFile(C.make_pack(args)) as z:
        m = json.loads(z.read("manifest.json"))
    sys.stdout = sys.__stdout__
    assert m["car_base"] == base and m["car_dial"].count(";") > 1
    return kind


def damage(seed):
    """hundreds of damaged copies of the smallest mod's files: a reason each time, never another error"""
    import acdata
    import kn5
    import runner
    import sound
    rng, seen = random.Random(seed), collections.Counter()
    sys.stdout = open(os.devnull, "w")

    def spoil(d):
        d = bytearray(d)
        if rng.random() < 0.3:
            return bytes(d[:rng.randrange(len(d))])
        near = 4000 if rng.random() < 0.6 else len(d)
        for _ in range(rng.choice((1, 3, 20))):
            d[rng.randrange(min(near, len(d)))] = rng.choice((0, 255, 127, 128, rng.randrange(256)))
        return bytes(d)
    model = open(glob.glob(UMA + "/formula*.kn5")[0], "rb").read()
    clip = open(UMA + "/animations/uma_run.ksanim", "rb").read()
    bank = open(F1 + "/sfx/ferrari_sf25.bank", "rb").read()
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(d + "/sfx")
        shutil.copy(F1 + "/sfx/GUIDs.txt", d + "/sfx")
        head = bank.find(b"FSB5")
        for k in range(30):
            for what, data, read, fine in (
                    ("model", model, lambda: kn5.read(d + "/x"), kn5.BadModel),
                    ("clip", clip, lambda: runner.clip(d + "/x"), SystemExit),
                    ("bank", bank[:head + 4000], lambda: sound.make(d, 4000, 13000), sound.NoSound)):
                with open(d + ("/sfx/x.bank" if what == "bank" else "/x"), "wb") as f:
                    f.write(spoil(data) + (bank[head + 4000:] if what == "bank" else b""))
                try:
                    read()
                    seen[what + " taken"] += 1
                except fine:
                    seen[what + " refused"] += 1
            with open(d + "/data.acd", "wb") as f:
                f.write(spoil(open(F1 + "/data.acd", "rb").read()))
            acdata.gauge(d), acdata.gears(d)
    sys.stdout = sys.__stdout__
    return seen


def zips(t):
    """archives: several cars, one without a folder, a password's mark, a damaged one, names that climb out, an archive in an archive"""
    import convert as C
    os.makedirs(t)
    car = {"formula.kn5": open(glob.glob(UMA + "/formula*.kn5")[0], "rb").read(), "ui/ui_car.json": b'{"name": "Zipped"}'}

    def make(name, files):
        with zipfile.ZipFile(os.path.join(t, name), "w", zipfile.ZIP_DEFLATED) as z:
            for k, v in files.items():
                z.writestr(k, v)
        return os.path.join(t, name)
    many = make("many.zip", {"content/cars/%s/%s" % (c, k): v for c in ("a", "b") for k, v in car.items()} | {"content/tracks/x/x.kn5": b"sc6969", "../../evil.txt": b"x"})
    bare = make("bare car.zip", car)
    climb = make("climb.zip", {"c/" + k: v for k, v in car.items()} | {"c/../../../evil.txt": b"x"})
    inner = make("inner.zip", {"the car.7z": b"x"})
    none = make("none.zip", {"readme.txt": b"x"})
    d = open(bare, "rb").read()
    cut, bad = os.path.join(t, "cut.zip"), os.path.join(t, "bad.zip")
    open(cut, "wb").write(d[:len(d) // 2]), open(bad, "wb").write(d[:3000] + bytes(3000) + d[6000:])
    lock = bytearray(d)
    for sign, at in ((b"PK\1\2", 8), (b"PK\3\4", 6)):
        p = -1
        while (p := lock.find(sign, p + 1)) >= 0:
            lock[p + at] |= 1
    locked = os.path.join(t, "locked.zip")
    open(locked, "wb").write(lock)
    lines, err, code = app("list", os.path.join(t, "work"), many, bare, climb, inner, none, cut, bad, locked, os.path.join(t, "x.rar"))
    got = [json.loads(l) for l in lines if l.startswith("{")][1:]
    names = [os.path.relpath(g["car"]["path"], os.path.join(t, "work")).split(os.sep)[-1] if "car" in g else g["problem"] for g in got]
    assert code == 0 and "Traceback" not in err, err
    assert names[:4] == ["a", "b", "bare car", "c"] and len(names) == 10, names
    assert not [p for p in glob.glob(t + "/**/evil.txt", recursive=True) if "work" not in p] and not os.path.exists(os.path.join(t, "..", "evil.txt"))
    assert all(C.models(g["car"]["path"]) for g in got if "car" in g)
    return ["zip: " + n for n in names[4:]]


def main():
    t = os.path.join(sys.argv[2], "samples-%d" % os.getpid())
    os.makedirs(t)
    from basecars import CARS
    import dials
    with ThreadPoolExecutor(5) as apps, ProcessPoolExecutor(5) as pool:  # (the first ones wait for programs of their own)
        jobs = [apps.submit(variant, v + (os.path.join(t, "v%d" % i),)) for i, v in enumerate(variants(t))]
        if len(sys.argv) > 3:
            jobs += [apps.submit(whole, (p, sys.argv[3], os.path.join(t, "w%d" % i))) for i, p in enumerate([F1] + sorted(glob.glob(UMAS + "/*")))]
        jobs += [apps.submit(compressed, os.path.join(t, "vorbis"))]
        jobs += [apps.submit(zips, os.path.join(t, "zips"))]
        hurt = [pool.submit(damage, k) for k in range(5)]
        rest = [pool.submit(small, (k, "nis_R35", os.path.join(t, "k" + k))) for k in dials.KINDS] + [pool.submit(small, ("race", c[0], os.path.join(t, "b" + c[0]))) for c in CARS]
        bad = 0
        for j in jobs:
            try:
                got = j.result()
                print("\n".join(got) if isinstance(got, list) else got)
            except AssertionError as e:
                bad += 1
                print("FAILED", e)
        print("damaged files:", dict(sum((h.result() for h in hurt), collections.Counter())))
        print("dials and base cars: %d packs" % len([r.result() for r in rest]))
    shutil.rmtree(t)
    sys.exit("%d failed" % bad if bad else None)


if __name__ == "__main__":
    main()
