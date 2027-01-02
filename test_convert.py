#!/usr/bin/env python3
"""Self-check of the converter with a made-up .kn5: a box with four wheels, a skin, a carbon part and a damaged copy. No mod or game data needed."""
import contextlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import types
import uuid
import wave
import zipfile
from unittest import mock

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from names import GAME  # noqa: E402
sys.path[1:1] = [os.path.join(GAME, "tools", "stage"), os.path.join(GAME, "tools")]
import acdata  # noqa: E402
import dials  # noqa: E402
import kn5  # noqa: E402
import names  # noqa: E402
import pack  # noqa: E402
import runner  # noqa: E402
import sound  # noqa: E402
from basecars import CARS  # noqa: E402

text = lambda s: struct.pack("<I", len(s)) + s.encode()


def png(colour):
    b = io.BytesIO()
    Image.new("RGBA", (16, 16), colour).save(b, "PNG")
    return b.getvalue()


def ball(size, rings):
    """a closed surface seen from outside: a ball stretched to `size`"""
    v, t = [], []
    for i in range(rings + 1):
        for j in range(2 * rings):
            a, b = np.pi * i / rings, np.pi * j / rings
            n = np.array([np.sin(a) * np.cos(b), np.cos(a), np.sin(a) * np.sin(b)])
            v.append(np.r_[n * size, n, j / 2 / rings, i / rings, 0, 0, 0])
            if i < rings:
                p, q, k = i * 2 * rings + j, i * 2 * rings + (j + 1) % (2 * rings), 2 * rings
                t += [(p, q, p + k), (q, q + k, p + k)]
    return np.array(v, "<f4"), np.array(t, "<u2")


def mesh(name, size, rings, material):
    v, t = ball(np.array(size), rings)
    return struct.pack("<I", 2) + text(name) + struct.pack("<I", 0) + b"\1\1\1\0" + struct.pack("<I", len(v)) + v.tobytes() + \
        struct.pack("<I", t.size) + t.tobytes() + struct.pack("<I3I4f", material, 0, 0, 0, 0, 0, 0, 0) + b"\1"


def group(name, at, children, shown=b"\1", scale=(1, 1, 1)):
    m = np.diag(np.array((*scale, 1), "<f4"))
    m[3, :3] = at
    return struct.pack("<I", 1) + text(name) + struct.pack("<I", len(children)) + shown + m.tobytes() + b"".join(children)


def material(name, tex, detail=None):
    props = {"ksAmbient": 0.4, "ksDiffuse": 0.4, "useDetail": float(detail is not None)}
    slots = {"txDiffuse": tex, **({"txDetail": detail} if detail else {})}
    return text(name) + text("ksPerPixel") + b"\0\0" + struct.pack("<I", 0) + struct.pack("<I", len(props)) + \
        b"".join(text(k) + struct.pack("<10f", v, *[0] * 9) for k, v in props.items()) + struct.pack("<I", len(slots)) + \
        b"".join(text(k) + struct.pack("<I", 0) + text(v) for k, v in slots.items())


def model(tex, materials, children):
    return b"sc6969" + struct.pack("<II", 5, len(tex)) + b"".join(struct.pack("<I", 1) + text(k) + struct.pack("<I", len(v)) + v for k, v in tex.items()) + \
        struct.pack("<I", len(materials)) + b"".join(materials) + group("root", (0, 0, 0), children)


def check_words():
    """power as makers write it, and a ui_car.json whose values are of another kind"""
    for bhp, want in (("1,200 bhp", 1200), ("1.200 bhp", 1200), ("1 200 bhp", 1200), ("V12 600bhp", 600), ("300bhp", 300), ("300.5 bhp", 300.5), ("300,5 bhp", 300.5),
                      ("6.2 V8 700 hp", 700), ("450 bhp @ 7000 rpm", 450), ("1.200", 1200), (600, 600), ("--", 0)):
        assert acdata.power({"specs": {"bhp": bhp}}) == want, (bhp, acdata.power({"specs": {"bhp": bhp}}))
    assert acdata.power({"specs": "300bhp"}) == acdata.power({"specs": [1]}) == acdata.power({}) == 0
    assert acdata.dial({"tags": 5}) == acdata.dial({"tags": None}) == "standard"
    for name, want in (("GT-R 日産", "GT-R"), ("日産", ""), ("（日産）", ""), ("ＧＴ－Ｒ", "GT-R"), ("a\nb\r\n c", "a b c"), ("Citroën", "Citroën")):
        assert names.drawable(name) == want, (name, names.drawable(name))


def check_odd_mods(d):
    """whole mods that stopped the converter: parts scaled to nothing, a lighter model without wheels, names with a line break or in Japanese"""
    import app
    import convert
    mats = [material("body_paint", "paint.png"), material("tyre", "paint.png")]
    wheels = lambda extra=(), name="tyre": [group(c, (x, 0.35, z), [mesh(name, (0.1, 0.35, 0.35), 20, 1), *extra]) for c, x, z in
                                            (("WHEEL_LF", 0.8, 1.3), ("WHEEL_RF", -0.8, 1.3), ("WHEEL_LR", 0.8, -1.3), ("WHEEL_RR", -0.8, -1.3))]
    shell = lambda name: mesh(name, (0.9, 0.5, 2.2), 125, 0)
    gone = group("gone", (0, -50, 0), [mesh("nothing", (1, 1, 1), 20, 0)], scale=(0, 0, 0))
    flat = group("flat", (0, 0.6, 0), [mesh("sheet", (1, 1, 1), 20, 0)], scale=(1, 0, 1))
    files = {"car.kn5": model({"paint.png": png((200, 0, 0, 255))}, mats, [shell("one"), shell("two"), gone, flat] + wheels([gone])),
             "lod_none.kn5": model({}, mats, [shell("one")]), "lod_blur.kn5": model({}, mats, [shell("one")] + wheels(name="rim_blur"))}
    folder = os.path.join(d, "my_car")
    for k, name in enumerate(("Line\nbreak", "赤", "赤 Red")):
        os.makedirs(os.path.join(folder, "skins", "%d_paint" % k))
        with open(os.path.join(folder, "skins", "%d_paint" % k, "ui_skin.json"), "w", encoding="utf-8") as f:
            json.dump({"skinname": name}, f)
    os.makedirs(os.path.join(folder, "ui"))
    for name, data in files.items():
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)
    assert {m.name for m in convert.find_model(folder).meshes} > {"two", "tyre"}, "a model without wheels was taken"
    with open(os.path.join(folder, "good_lod.kn5"), "wb") as f:
        f.write(model({}, mats, [shell("one")] + wheels()))
    assert "two" not in {m.name for m in convert.find_model(folder).meshes}, "the lighter model was not taken"
    os.remove(os.path.join(folder, "good_lod.kn5"))
    # the sheet's normals: up and down, not lost
    sheet = [(m, 0) for m in convert.find_model(folder).meshes if m.name == "sheet"]
    _, nor, _, _, _ = convert.gather(sheet, np.zeros(3), 1)
    assert len(sheet) == 1 and np.isfinite(nor).all() and (np.abs(nor[:, 1]) > 0.99).mean() > 0.9, nor
    for name, drawn, note in (("スカイライン", "my_car", True), ("GT-R 日産", "GT-R", True), ("Two\nlines", "Two lines", False)):
        with open(os.path.join(folder, "ui", "ui_car.json"), "w", encoding="utf-8") as f:
            json.dump({"name": name, "specs": "300bhp", "tags": 5}, f)
        with mock.patch.object(names, "write", wraps=names.write) as wrote, contextlib.redirect_stdout(io.StringIO()):
            pack_ = convert.make_pack(convert.parser().parse_args([folder, d, "--tris=2000", "--page=64"]))
        assert wrote.call_args[0][1] == drawn and [c for c, _ in wrote.call_args[0][2]] == ["Line break", "1 paint", "Red"], wrote.call_args
        assert any("so it is called %s" % drawn in n for n in convert.NOTES) == note and any("paints" in n for n in convert.NOTES), convert.NOTES
        with zipfile.ZipFile(pack_) as z, open(os.path.join(d, "car.wpk"), "wb") as f:
            f.write(z.read("car.wpk"))
        os.makedirs(os.path.join(d, "work"), exist_ok=True)
        assert app.about(folder, os.path.join(d, "work"))["name"] == drawn
    with open(os.path.join(d, "car.wpk"), "rb") as f:
        w = f.read()
    nc, co = struct.unpack_from("<I", w, 8)[0], struct.unpack_from("<I", w, 24)[0]
    low = min(struct.unpack_from("<6fIII", w, co + 36 * i)[1] for i in range(nc))
    assert low > -20, "a part scaled to nothing moved the road: %f" % low


def check_bases():
    """basecars.py has the game's own table, where that is there, without the hidden cars: the game takes no pack that drives as one"""
    path = os.path.join(GAME, "src", "cardb.h")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        src = f.read()
    packs = re.findall(r'"([^"]+)"', src.split("CARDB_PACKS[")[1].split("};")[0])
    row = r'\{ "[^"]+", \d+, \d+, \d+, \d+, \d+, (\d+), \d+, \{ \{ \d+, \d+, (\d+), \d+, \d+, (\d+),'
    makers = int(re.search(r"#define CARDB_MAKERS (\d+)", src)[1])
    shown = sum(int(n) for n in re.search(r"CARDB_NCARS\[\w+\] = \{([^}]*)\}", src)[1].split(",")[:makers])
    game = [(packs[int(k)], int(g), int(hp)) for hp, k, g in re.findall(row, src)[:shown] if not packs[int(k)].startswith("gem_")]
    assert game == [(i, g, hp) for i, _, g, hp in CARS], "basecars.py is not the game's table any more"


def check_sound(d):
    """a bank with a loop on the gas, one off it, and their fades"""
    ident = lambda n: uuid.UUID(int=n).bytes_le
    chunk = lambda k, b: k.encode().ljust(4) + struct.pack("<I", len(b)) + b + b"\0" * (len(b) & 1)
    many = lambda k, item, l: chunk("LIST", k.encode().ljust(4) + chunk("LCNT", struct.pack("<I", len(l))) + b"".join(chunk("LIST", item.encode().ljust(4) + x) if item else x for x in l))
    array = lambda l: struct.pack("<H", 2 * len(l) + 1) + struct.pack("<H", len(l[0])) + b"".join(l) if l else b"\0\0"
    rpm, gas, event, end = ident(1), ident(2), ident(3), ident(4)
    par = lambda i, n: chunk("PRMB", i + struct.pack("<IBH", 0, 0, len(n)) + n + struct.pack("<ff", 0, 2e4))
    bus = lambda i, up: chunk("GBSB", i + b"\x18\0" + up)
    inst = lambda i, wav, out, root: chunk("WAIB", i + wav) + chunk("INST", bytes(53) + rpm + struct.pack("<fI", root, 0) + b"\xff\xff\xff\x7f\x18\0" + out + bytes(24))
    curve = lambda i, pts: chunk("CURV", i + i + array([struct.pack("<fffI", x, y, 0, 0) for x, y in pts]))
    ctrl = lambda i, what, param, kind: chunk("CTRL", i + what + param + i + struct.pack("<I", kind))
    t = np.arange(8000) / 8000
    pcm = [(np.sin(2 * np.pi * f * t) * 9000).astype("<i2").tobytes() for f in (100, 50)]
    heads = b"".join(struct.pack("<Q", 1 << 1 | k * 1000 << 6 | 8000 << 34) for k in range(2))
    proj = many("GBSS", "GBUS", [bus(end, bytes(16)), bus(ident(5), end), bus(ident(6), end)]) + many("EVTS", "EVNT", [chunk("EVTB", event + rpm + end)]) + \
        many("PMLS", "PMLO", [chunk("PMLB", rpm + rpm + event + array([ident(10) + struct.pack("<ff", 0, 6000), ident(11) + struct.pack("<ff", 0, 9000)]))]) + \
        many("PRMS", "PARM", [par(rpm, b"rpms"), par(gas, b"throttle")]) + \
        many("CTRS", "", [ctrl(ident(20), ident(5), gas, 0), ctrl(ident(21), ident(6), gas, 0), ctrl(ident(22), ident(10), rpm, 4)]) + \
        many("CRVS", "", [curve(ident(20), [(0, -42), (1, 0)]), curve(ident(21), [(0, 0), (1, -42)]), curve(ident(22), [(4000, 1), (6000, 0)])]) + \
        many("WAIS", "WAIT", [inst(ident(10), ident(30), ident(5), 3000), inst(ident(11), ident(31), ident(6), 2000)]) + \
        many("WAVS", "", [chunk("WAV", ident(30 + k) + bytes(6) + struct.pack("<II", k, 0)) for k in range(2)])
    body = b"FEV " + chunk("LIST", b"PROJ" + proj) + chunk("SND", b"FSB5" + struct.pack("<6I", 1, 2, 16, 0, 32000, 2) + bytes(32) + heads + b"".join(pcm))
    good = b"RIFF" + struct.pack("<I", len(body)) + body
    os.makedirs(os.path.join(d, "sfx"))
    with open(os.path.join(d, "sfx", "GUIDs.txt"), "w") as f:
        f.write("{%s} event:/cars/x/engine_ext\n" % uuid.UUID(int=3))
    path = os.path.join(d, "sfx", "x.bank")
    with open(path, "wb") as f:
        f.write(good)
    loops = sound.Bank(path, os.path.join(d, "sfx", "GUIDs.txt")).engine("engine_ext", 1000, 8000)
    assert sorted((w, r) for w, r, _, _ in loops) == [(0, 3000), (1, 2000)], loops
    on = next(l for l in loops if l[0] == 0)
    assert on[2][0] == 1 and on[2][-1] == 0 and on[3][0] < 0.01 and abs(on[3][-1] - 1) < 1e-6, on
    data, _ = sound.make(d, 1000, 8000)
    assert data[:8] == struct.pack("<4sHH", b"F3S1", 2, 0)
    times, _, mix = sound.preview(data, os.path.join(d, "x.wav"))
    part = mix[(times > 0.1) & (times < 0.9)]  # at the idle, 1000 rpm, off the gas: the second loop's 50 Hz, recorded at 2000
    assert np.argmax(np.abs(np.fft.rfft(part))) * 44100 / len(part) < 26, "the pitch does not follow the revs"
    check_fsb(d, path, good, data)
    for bad in (good[:300], good[:len(good) // 2], good[:len(good) - 9000], b"RIFF" + bytes(50), good.replace(b"rpms", b"nope")):
        with open(path, "wb") as f:
            f.write(bad)
        try:
            sound.make(d, 1000, 8000)
        except sound.NoSound:
            continue
        raise AssertionError("a damaged bank was taken")


def check_fsb(d, path, good, data):
    """the same bank, called compressed: vgmstream's place is taken by a script. One .fsb for all loops, the same sound, nothing left behind"""
    at = good.index(b"FSB5") + 24
    with open(path, "wb") as f:
        f.write(good[:at] + struct.pack("<I", 15) + good[at + 4:] + bytes(64))
    tool, seen, tmp = (os.path.join(d, n) for n in ("vgmstream-cli", "seen.txt", "tmp"))
    with open(tool, "w") as f:
        f.write("""#!%s
import os, sys, wave
k, out, fsb = int(sys.argv[3]) - 1, sys.argv[5], sys.argv[6]
with open(fsb, "rb") as f:
    b = f.read()
with open(%r, "a") as f:
    f.write("%%s %%d %%d %%d\\n" %% (fsb, os.stat(fsb).st_mtime_ns, len(b), os.path.exists(out)))
with wave.open(out, "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000), w.writeframes(b[76 + 16000 * k:][:16000])
sys.exit(k == int(os.environ.get("FAIL", -1)))
""" % (sys.executable, seen))
    os.chmod(tool, 0o755)
    os.makedirs(tmp)
    with mock.patch.dict(os.environ, {"FURA_VGMSTREAM": tool}), mock.patch.object(tempfile, "tempdir", tmp):
        assert sound.make(d, 1000, 8000)[0] == data, "another sound by way of the .fsb"
        with open(seen) as f:
            lines = f.read().splitlines()
        assert len(lines) == 2 and len(set(lines)) == 1 and lines[0].endswith(" %d 0" % (76 + 32000)), lines
        assert not os.listdir(tmp)
        for env, error in (({"FAIL": "0"}, sound.NoSound), ({"FAIL": "1"}, sound.NoSound), ({}, KeyboardInterrupt)):
            with mock.patch.dict(os.environ, env), mock.patch.object(sound, "_loop", side_effect=error) if not env else contextlib.nullcontext():
                try:
                    sound.make(d, 1000, 8000)
                except error:
                    assert not os.listdir(tmp), "the .fsb was left behind"
                    continue
                raise AssertionError("a failure was not told")


def check_gauge(d):
    """the rev counter's numbers and the gears, and mods whose numbers make no sense"""
    os.makedirs(os.path.join(d, "data"))

    def gauge(engine, drive=""):
        for n, t in (("engine.ini", engine), ("drivetrain.ini", drive)):
            with open(os.path.join(d, "data", n), "w") as f:
                f.write(t)
        return acdata.gauge(d), acdata.gears(d)
    g, n = gauge("[ENGINE_DATA]\nLIMITER=9000 ; most\nMINIMUM=1200\n", "[GEARS]\nCOUNT=7 ; seven\nGEAR_R=-3\n")
    assert g == {"turbo": False, "idle": 1200, "limiter": 9000, "end": 10000, "red": 8100} and n == 7, (g, n)
    for kind in dials.KINDS:
        for end, badge in ((10000, Image.new("RGBA", (30, 60), (255, 0, 0, 255))), (15000, None)):
            pics, line = dials.pictures(dict(g, end=end, turbo=badge is None), badge, kind)
            parts = [p.split() for p in line.split(";")]
            assert all(p.width * p.height <= 512 * 512 for p in pics.values()), kind
            assert len(parts) <= dials.MOST_PARTS and all(len(p) == 12 and int(p[1]) + dials.FIRST - 1 in pics for p in parts) and len(line) < 1200, line
    assert acdata.dial({"name": "Formula X"}) == acdata.dial({"tags": ["#F1", "race"]}) == "formula" and acdata.dial({"name": "Type F11", "class": "street"}) == "standard"
    assert gauge("[ENGINE_DATA]\nLIMITER=9000\n[TURBO_0]\nMAX_BOOST=1.1\n")[0]["turbo"] and not gauge("[ENGINE_DATA]\nLIMITER=9000\n[TURBO_0]\nMAX_BOOST=0\n")[0]["turbo"]
    assert gauge("[ENGINE_DATA]\nMINIMUM=1000\n")[0] is None and gauge("[ENGINE_DATA]\nLIMITER=0\n")[0] is None
    g, n = gauge("[ENGINE_DATA]\nLIMITER=7000\nMINIMUM=6900\n", "[GEARS]\nCOUNT=99\n")
    assert g["idle"] == 1000 and n == 0, (g, n)


def check_runner(d):
    """a leg of one bone that goes up and down once in each clip: the stills have it where the clip has it, the lowest one on the ground"""
    lift = lambda y: np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, y, 0, 1]], "<f4")
    os.makedirs(os.path.join(d, "animations"))
    n = 48
    for g in ("idle", "walk", "jog", "run"):
        moves = b"".join(lift(5 + (0 if g == "idle" else 1 - np.cos(2 * np.pi * f / n))).tobytes() for f in range(n + 1))
        with open(os.path.join(d, "animations", "uma_%s.ksanim" % g), "wb") as f:
            f.write(struct.pack("<ii", 1, 1) + text("leg") + struct.pack("<i", n + 1) + moves)
    assert runner.is_runner(d) and not runner.is_runner(os.path.join(d, "animations"))
    mesh = types.SimpleNamespace(bones=[("leg", np.eye(4))], pos=np.eye(3), nor=np.eye(3), uv=np.zeros((3, 2)), tris=np.array([[0, 1, 2]]), material=0,
                                 joints=np.array([[0, -1, -1, -1]] * 3), weights=np.array([[1.0, 0, 0, 0]] * 3))
    stills = runner.poses(runner.Body(types.SimpleNamespace(meshes=[mesh], tree=[("root", -1, np.eye(4)), ("leg", 0, np.eye(4))])), d)
    assert len(stills) == 1 + 3 * runner.STEPS and stills[0][0][:, 1].min() == 0
    for g, (_, first) in enumerate(runner.GAITS):
        for k in range(runner.STEPS):
            y = stills[1 + g * runner.STEPS + k][0][:, 1].min()
            assert abs(y - (1 - np.cos(2 * np.pi * (first + k / runner.STEPS)))) < 0.01, (g, k, y)
    with open(os.path.join(d, "animations", "uma_run.ksanim"), "r+b") as f:
        f.truncate(200)
    try:
        runner.clip(os.path.join(d, "animations", "uma_run.ksanim"))
        raise AssertionError("a damaged clip was taken")
    except SystemExit:
        pass
    # one in parts, without clips: legs and arms keep their lengths, the foot is on the ground when it lands, and nothing goes below it
    at = {"BODY": (0, 0.7, 0), "HEAD": (0, 0.9, 0)}
    for x, side in ((0.1, "L"), (-0.1, "R")):
        at.update({side + p: (x, y, 0.0) for p, y in (("THIGH", 0.7), ("SHIN", 0.45), ("BOOT", 0.1), ("BICEP", 0.88), ("FORE", 0.7), ("GLOVE", 0.55))})
    here = lambda q: np.vstack([np.c_[np.eye(3), [0, 0, 0]], [*q, 1]])
    tree = [("root", -1, np.eye(4))] + [("SP_" + p, 0, here(q)) for p, q in at.items()]
    part = lambda n: types.SimpleNamespace(bones=[], path=("root", n), pos=np.array([[0, 0, 0], [0, -0.1, 0.1], [0, -0.1, -0.05]]), nor=np.eye(3), uv=np.zeros((3, 2)), tris=np.array([[0, 1, 2]]), material=0)
    body = runner.Body(types.SimpleNamespace(meshes=[part("SP_LBOOT"), part("SP_RBOOT"), part("SP_BALL")], tree=tree))
    assert len(body.meshes) == 2 and runner.parts_of({"SP_LTHIGH", "SP_BODY"}) is None
    stills = runner.poses(body, d)
    assert len(stills) == 1 + 3 * runner.STEPS and all(p[:, 1].min() > -1e-9 for p, _ in stills)
    for g, (gait, _) in enumerate(runner.GAITS):
        assert max(stills[1 + g * runner.STEPS + k][0][:, 1].min() for k in (0, 2, 11, 13)) < 0.05, gait
        for k in range(runner.STEPS):
            now = {p: runner.own_step(body, gait, k / runner.STEPS)["SP_" + p][0][3, :3] for p in at}
            for side in "LR":
                for a, b in (("THIGH", "SHIN"), ("SHIN", "BOOT"), ("BICEP", "FORE"), ("FORE", "GLOVE")):
                    assert abs(np.linalg.norm(now[side + a] - now[side + b]) - np.linalg.norm(np.subtract(at[side + a], at[side + b]))) < 1e-6, (gait, k, side + a)
    b, own = runner.steps(d)  # (none in the mod: silent ones, or the game would take the base car's engine)
    assert not own and struct.unpack_from("<4sHHI", b) == (b"F3S1", 0, 2, 2) and len(b) == 20 + 2 * 12
    os.makedirs(os.path.join(d, "extension", "audio"))
    for k in range(8):
        with wave.open(os.path.join(d, "extension", "audio", "hoof_%s_%d.wav" % (("soft", "hard")[k // 4], k)), "wb") as w:
            w.setnchannels(2), w.setsampwidth(2), w.setframerate(44100), w.writeframes(np.full((10 + k, 2), 100 * k, "<i2").tobytes())
    b, own = runner.steps(d)
    assert own and runner.steps(d, True)[0][8:12] == b"\6\0\0\0"
    assert struct.unpack_from("<4sHHI", b) == (b"F3S1", 0, 8, 2) and struct.unpack_from("<IIh", b, 20) == (44100, 10, 0)
    assert len(b) == 20 + sum(8 + 2 * (10 + k) for k in range(8)) and b[-2:] == struct.pack("<h", 700)


def check_source(d):
    """the mod's ID: from the biggest model only, whatever the folder is called and whatever else is in it; another model, another ID"""
    import convert
    seen = []
    for i, (folder, big) in enumerate((("first", b"m" * 900), ("Second name (2)", b"m" * 900), ("other", b"m" * 899 + b"n"))):
        f = os.path.join(d, folder)
        os.makedirs(f)
        for name, data in (("car.kn5", big), ("car_lod_b.kn5", bytes([i]) * 500), ("collider.kn5", bytes([i]) * 2000)):
            with open(os.path.join(f, name), "wb") as o:
                o.write(data)
        seen.append(convert.source_of(f))
    assert seen[0] == seen[1] != seen[2] and re.fullmatch("[0-9a-f]{16}", seen[0]), seen
    assert re.fullmatch("[0-9A-F]{4}-[0-9A-F]{4}", convert.short_id(seen[0]))


def check_zip(d):
    """a .zip in the Android app's cache goes once it is unpacked, or cannot be; any other stays"""
    import app
    cache, other = os.path.join(d, "cache"), os.path.join(d, "cache-not")  # (a name that only begins the same)
    for where, var, gone in ((cache, cache, True), (other, cache, False), (cache, None, False), (cache, "", False)):
        for good in (True, False):
            shutil.rmtree(where, ignore_errors=True)
            os.makedirs(os.path.join(where, "mods"))
            path, work = os.path.join(where, "mods", "a.zip"), os.path.join(d, "work")
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("car/car.kn5" if good else "readme.txt", b"no model")
                z.writestr("car/data.acd", b"")
            env = {k: v for k, v in os.environ.items() if k != "FURA_CACHE"}
            with mock.patch.dict(os.environ, dict(env, **({} if var is None else {"FURA_CACHE": var})), clear=True), contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(io.StringIO()):
                app.list_cars(work, [path])
            assert ('"car":' in said.getvalue()) == good, said.getvalue()
            assert os.path.exists(path) != gone, (where, var, good)
            shutil.rmtree(work)


def check_repack(d):
    """a pack made before: only what was changed differs in the new one; also into itself, and from the folder the game makes of it"""
    import app, acdata, dials, names, repack
    gauge, red = acdata.numbers(900, 7200, True), Image.new("RGBA", (64, 36), (200, 0, 0, 255))
    shown, parts = dials.pictures(gauge, red, "race")
    names.write(os.path.join(d, "n"), "Old Name", [("Red", red), ("Blue", red)], red, shown)
    with open(os.path.join(d, "n"), "rb") as f:
        files = {"car.wpk": b"the model", "names.bin": f.read(), "sound.bin": b"brumm"}
    m = {"id": "a_car", "type": "car", "name": "Old Name", "author": "Me", "version": "2", "description": "An Assetto Corsa mod, converted. Drives as nis_R35.", "car_model": "car.wpk", "car_pictures": "names.bin", "car_base": "nis_R35",
         "car_maker": "Maker", "car_colors": 2, "car_source": "0123456789abcdef", "car_rpm": "900 7200", "car_dial": parts, "car_gears": 6, "car_sound": "sound.bin"}

    def pack_of(name, m, files):
        with zipfile.ZipFile(os.path.join(d, name), "w") as z:
            z.writestr("manifest.json", json.dumps(m))
            for k, v in files.items():
                z.writestr(k, v)
        return os.path.join(d, name)
    path, folder = pack_of("a.F3DLC", m, files), os.path.join(d, "dlc", "a_car")
    with zipfile.ZipFile(path) as z:
        z.extractall(folder)

    def listed(*mods):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            app.list_cars(os.path.join(d, "work"), mods)
        return [json.loads(x) for x in said.getvalue().splitlines() if x.startswith("{")][1:]
    odd = [pack_of("1.F3DLC", {"id": "x", "type": "map"}, {}), pack_of("2.F3DLC", dict(m, car_base="no"), files), pack_of("3.F3DLC", m, {"car.wpk": b""}), pack_of("4.F3DLC", m, dict(files, **{"names.bin": files["names.bin"][:900]})), pack_of("5.F3DLC", dict(m, id="../a"), files)]
    shutil.copy(odd[0], os.path.join(d, "dlc"))
    got = listed(path, os.path.join(d, "dlc"), *odd)
    for g, where in zip(got[:2], (path, folder)):
        c = g["car"]
        assert c["pack"] and (c["path"], c["id"], c["name"], c["maker"], c["gears"], c["paints"], c["base"], c["sounds"], c["dial"], c["runs"]) == (where, "a_car", "Old Name", "Maker", 6, 2, "nis_R35", ["keep"], "race", False), c
    for g, word in zip(got[2:], ("Map Converter", "not made by", "names.bin is missing", "damaged", "no pack"), strict=True):
        assert word in g["problem"], g

    def read(path):
        with repack.Files(path) as f:
            got = {n: f.read(n) for n in f.size}
            return json.loads(got.pop("manifest.json")), {k: im.tobytes() for k, im in repack.pictures(f).items()}, {k: v for k, v in got.items() if k != "names.bin"}
    _, was, rest = read(path)
    differ = lambda a, b: {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}
    same = dict(name="Old Name", maker="Maker", base="nis_R35", keep_sound=True, dial="race")
    out = os.path.join(d, "dlc", "a_car.F3DLC")
    for src, how, keys, pics, lost in ((path, {}, set(), set(), set()), (folder, {"name": "A Much Longer New Name"}, {"name"}, {0, 1, 2, 4, 5}, set()), (path, {"base": "maz_FC3S", "maker": "Other"}, {"car_base", "car_maker", "description"}, set(), set()),
                                       (folder, {"keep_sound": False}, {"car_sound"}, set(), {"sound.bin"}), (path, {"dial": "digital"}, {"car_dial"}, None, set())):
        repack.make(src, out, **{**same, **how})
        m2, pics2, rest2 = read(out)
        assert differ(m, m2) == keys and differ(rest, rest2) == lost, (how, differ(m, m2))
        assert differ(was, pics2) == pics or pics is None and min(differ(was, pics2)) >= dials.FIRST and repack.dial_of(m2, {3: red})[1] == "digital", (how, differ(was, pics2))
        assert keys != {"car_base", "car_maker", "description"} or m2["description"].endswith("Drives as maz_FC3S."), m2
    jobs = os.path.join(d, "jobs.json")
    car = {"pack": True, "path": out, "id": "a_car", "name": "Third", "maker": "", "base": "nis_R35", "sound": "none", "dial": ""}
    with contextlib.redirect_stdout(io.StringIO()) as said:
        app.run({"out": os.path.join(d, "dlc"), "cars": [car, dict(car, path=odd[2])]})
    told = [json.loads(x.split("] ", 1)[1]) for x in said.getvalue().splitlines() if x.startswith("[FURA_CAR ")]
    assert told[0] == {"ok": True, "file": out, "notes": [], "code": "0123-4567"} and not told[1]["ok"] and read(out)[0]["name"] == "Third", told
    assert sorted(os.listdir(os.path.join(d, "dlc"))) == ["1.F3DLC", "a_car", "a_car.F3DLC"], "something was left behind"


def main():
    check_bases()
    check_words()
    with tempfile.TemporaryDirectory() as d:
        check_odd_mods(d)
    with tempfile.TemporaryDirectory() as d:
        check_gauge(d)
    with tempfile.TemporaryDirectory() as d:
        check_sound(d)
    with tempfile.TemporaryDirectory() as d:
        check_runner(d)
        check_source(d)
    with tempfile.TemporaryDirectory() as d:
        check_zip(d)
    with tempfile.TemporaryDirectory() as d:
        check_repack(d)
    tex = {"paint.png": png((200, 0, 0, 255)), "white.png": png((255, 255, 255, 0)), "dark.png": png((20, 20, 20, 255)), "metal_detail.dds": png((255, 255, 255, 255))}
    wheel = lambda n, x, z: group(n, (x, 0.35, z), [mesh("tyre_" + n, (0.1, 0.35, 0.35), 20, 1)])
    body = model(tex, [material("body_paint", "paint.png", "metal_detail.dds"), material("carbon tyre", "white.png", "dark.png")],
                 [group("off", (0, 0, 0), [group("deep", (0, 0, 0), [mesh("unseen", (3, 3, 3), 20, 0)])], b"\0"),
                  mesh("shell", (0.9, 0.5, 2.2), 60, 0), wheel("WHEEL_LF", 0.8, 1.3), wheel("WHEEL_RF", -0.8, 1.3),
                  wheel("WHEEL_LR", 0.8, -1.3), wheel("WHEEL_RR", -0.8, -1.3)])
    with tempfile.TemporaryDirectory() as d:
        mod = os.path.join(d, "mod")
        for s, c in (("a", (200, 200, 200, 0)), ("b", (200, 200, 200, 0))):  # (the same see-through sheet; the colour is the picker's)
            os.makedirs(os.path.join(mod, "skins", s))
            with open(os.path.join(mod, "skins", s, "paint.png"), "wb") as f:
                f.write(png(c))
            with open(os.path.join(mod, "skins", s, "metal_detail.dds"), "wb") as f:
                f.write(png((255, 0, 0, 255) if s == "a" else (0, 0, 255, 255)))
        with open(os.path.join(mod, "car.kn5"), "wb") as f:
            f.write(body)
        # what is under a hidden part is read past, and left out
        assert [m.name for m in kn5.read(os.path.join(mod, "car.kn5")).meshes] == ["shell"] + ["tyre_WHEEL_" + w for w in ("LF", "RF", "LR", "RR")]
        # a stand-in for the stock car: only its reflection picture is taken
        tri = np.zeros(3, pack.VERTEX_LIT)
        tri["pos"] = np.eye(3)
        stock, out = os.path.join(d, "stock.wpk"), os.path.join(d, "out.wpk")
        env = {"alfa.dds": pack.encode16(Image.new("RGBA", (8, 8), (9, 9, 9, 255)), 8)}
        pack.write(stock, env, ["alfa.dds"], pack.split_by_chunk([(0, "alfa.dds", 0, tri, np.array([[0, 1, 2]]), (0, None, None, 0))], 0), 0, lit=True)
        subprocess.run([sys.executable, os.path.join(HERE, "convert.py"), mod, out, "--stock", stock, "--tris", "2000", "--wheel-mid", "600", "--wheel-low", "300"],
                       check=True, stdout=subprocess.DEVNULL)
        with open(out, "rb") as f:
            w = f.read()
        _, nt, nc, nb, _, to, co, bo = struct.unpack_from("<4sIIIfIII", w)
        names = [w[to + 64 * i:to + 64 * i + 48].split(b"\0")[0].decode() for i in range(nt)]
        assert "p1:body01.dds" in names and "p2:body01.dds" not in names, names
        for name, want in (("body01.dds", 24 << 11), ("p1:body01.dds", 24)):  # 200 of 255 in red, in blue: not white
            at = struct.unpack_from("<I", w, to + 64 * names.index(name) + 56)[0]
            assert struct.unpack_from("<H", w, at)[0] == want, (name, hex(struct.unpack_from("<H", w, at)[0]))
        tris = {}
        for i in range(nc):
            box = struct.unpack_from("<6fIII", w, co + 36 * i)
            n = sum(struct.unpack_from("<HHIIII", w, bo + 28 * b)[5] // 3 for b in range(box[6], box[6] + box[7]))
            tris[box[8]] = (tris.get(box[8], (0,))[0] + n, box[:6])
        assert 1500 < tris[0][0] <= 2000, tris[0]
        for k in range(4):  # every wheel is there, at its own corner, its lowest point where a stock car's road is
            for g, most in ((0x184 + k, 600), (0x188 + k, 300)):
                n, box = tris[g]
                assert most // 2 < n <= most, (hex(g), n)
                assert (box[0] > 0) == (k in (0, 2)) and (box[2] > 0) == (k < 2) and abs(box[1] + 3.517) < 0.2, (hex(g), box)
        # a cut-off, damaged or encrypted model is refused, never read past its end
        for bad in (body[:len(body) // 2], body[:-3], b"sc6969" + b"\xff" * 64, b"PK", b"", body + bytes(99) + b"__AC_SHADERS_PATCH_KN5ENC_v1__" + bytes(12)):
            p = os.path.join(d, "bad.kn5")
            with open(p, "wb") as f:
                f.write(bad)
            try:
                kn5.read(p)
            except kn5.BadModel:
                continue
            raise AssertionError("a damaged model was taken")
    print("converter: ok")


if __name__ == "__main__":
    main()
