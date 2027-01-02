#!/usr/bin/env python3
"""Turns an Assetto Corsa car mod into a car pack of Fura3DXPlus (.F3DLC).

    convert.py <mod folder> <out folder> [--name "Ferrari SF-25"] [--base nis_R35]

The pack has the car's model, its name as the menus' pictures, and a manifest. It drives as one of the game's cars: the one with the nearest
number of gears and, among those, the nearest power, or --base. With --stock <a car's .wpk> the reflection picture is copied from there and only
the model is written, to try it in a stock car's place; a pack borrows that picture in the game, as it is the arcade's."""
import argparse
import functools
import hashlib
import io
import json
import os
import re
import struct
import sys
import tempfile
import unicodedata
import zipfile
import zlib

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
from acdata import at, inside  # noqa: E402
from basecars import CARS  # noqa: E402
from reduce import reduce, unseen  # noqa: E402

UNITS = 10.0          # the game's units in a metre
TYRE_RADIUS = 3.517   # how far the road is under a stock car's hubs (CARDB_TYRES)
LIFT = 0.15           # how far stickers are lifted off the body, which lost some of its shape under them
CORNERS = ("WHEEL_LF", "WHEEL_RF", "WHEEL_LR", "WHEEL_RR")
WHEEL_MID, WHEEL_LOW = 0x184, 0x188
FF, CAR, CAR_BLEND = 0, 1, 2
ENV = "alfa.dds"
MAX_PAINTS = 12
# left out: they are only seen from the driver's seat
INSIDE = ("STEER_HR", "STEER_LR", "COCKPIT_HR", "DISPLAY_DATA")


NOTES = []  # what the last car had to do without, in words


def tell(part, label):
    """how far this car is, 0 to 1; app.py puts its own in place"""


def models(folder):
    return [f for f in inside(folder) if f.lower().endswith(".kn5") and "collider" not in os.path.basename(f).lower()]


@functools.cache
def source_of(folder):
    """the mod's own number: from its biggest model file, so it is the same for everyone who has this mod, whatever they called it and chose here"""
    with open(max(models(folder), key=lambda f: (os.path.getsize(f), os.path.basename(f))), "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()[:16]


def short_id(source):
    return "%s-%s" % (source[:4].upper(), source[4:8].upper())


def left_out(mesh):
    """what is only seen from the driver's seat or at speed, and what its maker hid by scaling it to nothing"""
    return any(n.upper() in INSIDE for n in mesh.path + (mesh.name,)) or "BLUR" in mesh.name.upper() or np.linalg.matrix_rank(mesh.world[:3, :3]) < 2


def wheels_in(model):
    return {c for m in model.meshes for c in CORNERS if c in m.path and not left_out(m)}


def find_model(folder, most=60000):
    """the mod's lightest model that still has `most` triangles and the main one's wheels, else its main one (v57's choice of the mod's own LODs, made by itself)"""
    files = models(folder)
    if not files:
        raise SystemExit("there is no .kn5 model in it")
    files.sort(key=os.path.getsize, reverse=True)
    main = kn5.read(files[0])
    best, tris = main, sum(len(m.tris) for m in main.meshes)
    for f in files[1:]:
        try:
            other = kn5.read(f)
        except kn5.BadModel:
            continue
        n = sum(len(m.tris) for m in other.meshes)
        if most <= n < tris and wheels_in(main) <= wheels_in(other):
            best, tris = other, n
    for name, data in main.textures.items():
        best.textures.setdefault(name, data)
    print("  model: the biggest of %d files has %.0f MB; %d triangles in %d meshes taken, %d pictures" % (len(files), os.path.getsize(files[0]) / 1e6, tris, len(best.meshes), len(best.textures)))
    return best


def open_image(data):
    """None for a picture that cannot be read: a mod with one bad picture is still a car"""
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        return im.convert("RGBA")
    except (OSError, ValueError, SyntaxError, NotImplementedError, struct.error, Image.DecompressionBombError):
        return None


def role(model, mesh, m):
    """how a mesh is drawn: body, decal (over the body), glass, lamp (rear)"""
    words = " ".join((mesh.name, m.name)).lower()
    if any(w in words for w in ("rear light", "rear_light", "rearlight", "taillight", "tail_light", "brake_light", "rain_light", "light_rear", "lights_rear")):
        return "lamp"
    if "glass" in words or "windscreen" in m.shader.lower() or "windshield" in words or "window" in words:
        return "glass"
    if m.alpha_test or m.blend == 1:
        return "decal"
    return "body"


def shine(m):
    """the reflections' share from the material's own (a stock car's paint has 0.2, its dullest 0.05)"""
    return min(0.2, 0.04 + 0.3 * m.props.get("fresnelMaxLevel", 0.0))


def light(m):
    """how bright the material takes the light, 0 to 255 (AC's usual 0.4 and 0.4 are our full light)"""
    return int(255 * min(1.0, max(0.25, (m.props.get("ksAmbient", 0.4) + m.props.get("ksDiffuse", 0.4)) / 0.8)))


class Textures:
    def __init__(self, model, folder):
        self.model, self.out, self.order, self.short = model, {}, [], {}
        self.lower = {k.lower(): v for k, v in model.textures.items()}
        self.skins = [d for d in inside(at(folder, "skins")) if os.path.isdir(d)][:MAX_PAINTS]
        self.missing, self.flipped = [], ""

    def _skin_file(self, skin, name):
        path = at(skin, name)
        if not name or not os.path.isfile(path):
            return None
        with open(path, "rb") as f:
            return f.read()

    def add(self, name, im, most, front=False):
        self.out[name] = pack.encode16(im, most)
        self.order.insert(0, name) if front else self.order.append(name)

    def detail(self, m):
        """the picture AC lays over a material's own where that is see-through: a fine pattern (carbon), or the car's colour (the colour picker's)"""
        name = m.tex.get("txdetail", "").lower()
        return name if name and m.props.get("useDetail", 0.0) >= 0.5 else None

    def colour(self, skin, name):
        """its average colour, the skin's own picture first; None where there is none"""
        data = (self._skin_file(skin, name) if skin else None) or self.lower.get(name)
        im = None if data is None else open_image(data)
        return None if im is None else tuple(np.asarray(im.convert("RGB"), float).mean((0, 1)).round() / 255)

    def get(self, name, opaque, most, detail=None, livery=False):
        """the pack's name of a model's texture, with each skin's own beside it as a paint"""
        key = (name.lower(), opaque, detail)
        if key in self.short:
            return self.short[key]
        page = livery and "body01.dds" not in self.short.values()  # (the game's name for the page a livery goes on)
        short = "body01.dds" if page else "t%02d.dds" % len(self.short)
        self.short[key] = short

        def ready(data, colour):
            im = open_image(data)
            if im is None:
                self.missing.append(name)
                return Image.new("RGBA", (8, 8), (90, 90, 90, 255))
            if opaque:  # (smaller first: a 4096 page with a colour would need 1.5 GB. A see-through one is left to encode16, which looks at its alpha)
                w, h = im.size
                while max(w, h) > most:
                    w, h = max(1, w // 2), max(1, h // 2)
                if (w, h) != im.size:
                    im = pack.resize_rgba(im, (w, h)) if colour else im.convert("RGB").resize((w, h), Image.LANCZOS).convert("RGBA")
            if colour:
                px = np.array(im, np.float32)
                a = px[..., 3:] / 255
                px[..., :3] *= a + (1 - a) * np.array(colour, np.float32)
                im = Image.fromarray(px.round().astype(np.uint8))
            if opaque:  # (AC keeps other things than see-through in a solid material's alpha)
                im.putalpha(255)
            return im.transpose(Image.FLIP_TOP_BOTTOM) if name.lower() == self.flipped else im
        base = self.lower.get(name.lower())
        own = [((self._skin_file(s, name) if s else None) or base, self.colour(s, detail) if detail else None) for s in self.skins or [None]]
        if own[0][0] is None:
            self.missing.append(name)
            self.add(short, Image.new("RGBA", (8, 8), (90, 90, 90, 255)), 8)
            return short
        self.add(short, ready(*own[0]), most)
        for k, look in enumerate(own[1:], 1):
            if look[0] is not None and look != own[0]:
                self.add("p%d:%s" % (k, short), ready(*look), most)
        return short


def livery_page(model, meshes, paint):
    """the picture a livery of the game's can stand in for: nearly all the paint is on it, each place of the car on a place of its own sheet ("" none).
    Its meshes are turned to lie on it as the game's own do, the sheet upside down"""
    size = {}
    for mesh, k in meshes:
        if k in paint:
            name = model.materials[k].tex.get("txdiffuse", "").lower()
            size[name] = size.get(name, 0) + len(mesh.tris)
    name = max(size, key=size.get, default="")
    if not name or size[name] < 0.8 * sum(size.values()):
        return ""
    on = [m for m in model.meshes if model.materials[m.material].tex.get("txdiffuse", "").lower() == name]
    lo = np.min([m.uv.min(0) for m in on], 0)
    base = np.floor(lo + 0.02)
    if (np.max([m.uv.max(0) for m in on], 0) - base > 1.02).any():
        return ""
    for m in on:
        m.uv = np.c_[m.uv[:, 0] - base[0], 1 - (m.uv[:, 1] - base[1])].astype(m.uv.dtype)
    return name


def vertices(pos, nor, uv):
    v = np.zeros(len(pos), pack.VERTEX_LIT)
    v["pos"], v["uv"], v["rgba"] = pos, uv, 255
    n = nor / np.maximum(np.linalg.norm(nor, axis=1), 1e-9)[:, None]
    v["normal"] = np.round(n * 32767)
    return v


def gather(meshes, shift, scale):
    pos, nor, uv, mat, tris, base = [], [], [], [], [], 0
    for mesh, k in meshes:
        p = mesh.pos @ mesh.world[:3, :3] + mesh.world[3, :3]
        w = mesh.world[:3, :3]
        det = np.linalg.det(w)
        n = mesh.nor @ (np.linalg.inv(w).T if det else np.cross(w[[1, 2, 0]], w[[2, 0, 1]]))  # (one pressed flat has no inverse; this points the same way)
        t = mesh.tris if det >= 0 else mesh.tris[:, ::-1]
        pos.append((p + shift) * scale), nor.append(n / np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None])
        uv.append(mesh.uv), tris.append(t + base), mat.append(np.full(len(t), k))
        base += len(p)
    return tuple(np.concatenate(x) for x in (pos, nor, uv.copy(), mat, tris))


def shadow(pos):
    """a prism down from the car's outline seen from above"""
    p = np.unique(np.round(pos[:, [0, 2]], 2), axis=0)

    def half(points):
        h = []
        for q in points:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (q[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (q[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(q)
        return h[:-1]
    hull = np.array(half(p) + half(p[::-1]))[::-1]  # (seen from above, x to the right and z up: clockwise is outwards)
    n = len(hull)
    ring = lambda y: np.c_[hull[:, 0], np.full(n, y), hull[:, 1]]
    v = np.r_[ring(0.0), ring(-8.0)]
    t = []
    for i in range(n):
        j = (i + 1) % n
        t += [(i, n + i, j), (j, n + i, n + j)]
        if 0 < i < n - 1:
            t += [(0, i, i + 1), (n, n + i + 1, n + i)]
    t = np.array(t)
    # (whichever way round the outline ran: outwards)
    a, b, c = (v[t[:, k]] for k in range(3))
    if (np.cross(b - a, c - a) * ((a + b + c) / 3 - v.mean(0))).sum() < 0:
        t = t[:, ::-1]
    out = np.zeros(len(v), pack.VERTEX_LIT)
    out["pos"], out["rgba"] = v, 255
    return (pack.SHADOW, None, 0, out, t, (0, None, None, 0))


def env_of(path):
    """the reflection picture of a stock car's pack"""
    d = open(path, "rb").read()
    n, off = struct.unpack_from("<I", d, 4)[0], struct.unpack_from("<I", d, 20)[0]
    for i in range(n):
        name, w, h, fmt, at, size = struct.unpack_from("<48sHHIII", d, off + 64 * i)
        if name.split(b"\0")[0].decode("latin1") == ENV:
            return w, h, fmt, d[at:at + size]
    raise SystemExit(path + " has no " + ENV)


def convert(folder, out, stock, body_tris, wheel_mid, wheel_low, page):
    model = find_model(folder)
    M = model.materials
    hubs = [model.nodes.get(c) for c in CORNERS]
    if any(h is None for h in hubs):
        raise SystemExit("the model has no wheels of its own (%s)" % ", ".join(c for c, h in zip(CORNERS, hubs) if h is None))
    hubs = np.array([h[3, :3] for h in hubs])
    front, rear = hubs[:2].mean(0), hubs[2:].mean(0)
    wheels = [[] for _ in CORNERS]
    parts = {"body": [], "decal": [], "glass": [], "lamp": []}
    for mesh in model.meshes:
        if left_out(mesh):
            continue
        above = [n.upper() for n in mesh.path] + [mesh.name.upper()]
        at = next((k for k, c in enumerate(CORNERS) if c in above), None)
        if at is not None:
            wheels[at].append((mesh, mesh.material))
        else:
            parts[role(model, mesh, M[mesh.material])].append((mesh, mesh.material))
    if not parts["body"]:
        raise SystemExit("the model has no body")
    if not all(wheels):
        raise SystemExit("one of the model's wheels is empty (%s): it is no car, or a script of the mod moves it, which cannot be converted" % ", ".join(c for c, w in zip(CORNERS, wheels) if not w))
    road = min((m.pos @ m.world[:3, :3] + m.world[3, :3])[:, 1].min() for w in wheels for m, _ in w)
    shift = np.array([0.0, -road - TYRE_RADIUS / UNITS, -(front[2] + rear[2]) / 2])
    tex = Textures(model, folder)
    pages = {}
    for mesh, k in parts["body"]:
        pages[k] = pages.get(k, 0) + len(mesh.tris)
    paint = {k for k in pages if "paint" in (M[k].name + M[k].tex.get("txdiffuse", "")).lower() or "skin" in M[k].tex.get("txdiffuse", "").lower()}
    tex.flipped = livery_page(model, parts["body"], paint)
    tell(0.1, "its body")
    print("  liveries: %s" % ("on " + tex.flipped if tex.flipped else "none, its paint is not one sheet"))
    out_meshes, count = [], {}

    def emit(group, got, how):
        pos, nor, uv, mat, tris = got
        for k in np.unique(mat):
            m, sel = M[k], tris[mat == k]
            diffuse = m.tex.get("txdiffuse", "")
            most = page if k in paint else page // 2
            power = int(10000 * (1 - shine(m)))  # (the paint's share)
            used, inv = np.unique(sel, return_inverse=True)
            v, t = vertices(pos[used], nor[used], uv[used]), inv.reshape(-1, 3)
            v["rgba"][:, :3] = light(m)
            if how == "body":
                name, flags, prog = tex.get(diffuse, True, most, tex.detail(m), k in paint and diffuse.lower() == tex.flipped), 0, (CAR, ENV, None, power)
            elif how == "decal":
                name, flags, prog = tex.get(diffuse, False, page // 2), 1, (CAR_BLEND, ENV, "dim", 0)
            elif how == "glass":
                name, flags, prog = "tint", 1, (CAR_BLEND, ENV, "bright", 0)
            elif how == "tyre":
                name, flags, prog = tex.get(diffuse, True, page // 2), 0, (FF, None, None, 0)
            else:  # (a lamp: bright or not by its colour)
                name, flags, prog = tex.get(diffuse, True, 256), 0, (FF, None, None, 0)
                v["rgba"][:, :3] = 255 if how == "lit" else 110
            out_meshes.append((group, name, flags, v, t, prog))
            count[group] = count.get(group, 0) + len(t)

    whole = {how: gather(p, shift, UNITS) for how, p in parts.items() if p}
    solid = whole["body"]
    hidden = unseen(solid[0], solid[4])
    print("  body: %d triangles, %d of them left out, never seen from outside" % (len(hidden), hidden.sum()))
    solid = solid[:3] + (solid[3][~hidden], solid[4][~hidden])
    tell(0.2, "fewer triangles for its body")
    solid = reduce(*solid, body_tris)
    print("  body: %d triangles in the game" % len(solid[4]))
    emit(0, solid, "body")
    if "decal" in whole:
        pos, nor, uv, mat, tris = whole["decal"]
        emit(0, reduce(pos + nor * LIFT, nor, uv, mat, tris, body_tris // 5), "decal")
    if "glass" in whole:
        emit(0, reduce(*whole["glass"], 1200), "glass")
    if "lamp" in whole:
        got = reduce(*whole["lamp"], 400)
        emit(pack.LAMP_OFF, got, "unlit")
        emit(pack.LAMP_ON, got, "unlit")
        emit(pack.BRAKE_STOP, (got[0] + got[1] * 0.05,) + got[1:], "lit")
    for k, w in enumerate(wheels):
        tell(0.35 + 0.05 * k, "its wheels")
        got = gather(w, shift, UNITS)
        hidden = unseen(got[0], got[4])
        got = got[:3] + (got[3][~hidden], got[4][~hidden])
        tread = np.array(["tyre" in (M[i].name + M[i].shader).lower() or "tire" in M[i].name.lower() for i in range(len(M))])
        for base, most in ((WHEEL_MID, wheel_mid), (WHEEL_LOW, wheel_low)):
            r = reduce(*got, most)
            for how, sel in (("tyre", tread[r[3]]), ("body", ~tread[r[3]])):
                if sel.any():
                    emit(base + k, r[:3] + (r[3][sel], r[4][sel]), how)
    all_pos = np.concatenate([solid[0]] + [gather(w, shift, UNITS)[0] for w in wheels])
    print("  wheels: %d triangles from near, %d from far" % tuple(sum(count.get(g + k, 0) for k in range(4)) for g in (WHEEL_MID, WHEEL_LOW)))
    out_meshes.append(shadow(all_pos))
    tex.out[ENV] = env_of(stock) if stock else (128, 128, 0, b"")  # (size 0: borrowed in the game)
    tex.order.append(ENV)
    for name, colour in (("dim", (20, 20, 20, 255)), ("bright", (255, 255, 255, 255)), ("tint", (10, 13, 18, 215))):
        tex.add(name, Image.new("RGBA", (8, 8), colour), 8)
    if tex.missing:
        lost = list(dict.fromkeys(tex.missing))
        print("  textures the mod does not have, or that cannot be read:", ", ".join(lost))
        NOTES.append("%d of its pictures cannot be read: those parts are grey" % len(lost) if len(lost) > 1 else "One of its pictures cannot be read: that part is grey")
    print("  pictures: %d, %.1f MB" % (len(tex.out), sum(len(x[3]) for x in tex.out.values()) / 1e6))
    tell(0.55, "writing the model")
    pack.write(out, tex.out, tex.order, pack.split_by_chunk(out_meshes, 0), 0, lit=True)
    race = sum(n for g, n in count.items() if g not in range(WHEEL_MID, WHEEL_MID + 4) and g != pack.LAMP_OFF)
    print("  in a race: %d triangles; paints: %d (%s)" % (race, max(1, len(tex.skins)), ", ".join(os.path.basename(s) for s in tex.skins)))
    return tex.skins


def convert_runner(folder, out, tris, page):
    """a character: all its stills in one file, the standing one (the menus') with every triangle"""
    model = find_model(folder)
    body, tex, out_meshes = runner.Body(model), Textures(model, folder), []
    stills = runner.poses(body, folder)
    size = lambda name: page if "bdy" in name.lower() or "body" in name.lower() else page // 2
    few = len(body.tris)
    for k, (pos, nor) in enumerate(stills):
        if k < 2:  # (which corners stay is chosen once, for all the moving ones: they are the same mesh)
            p, _, uv, mat, t, kept = reduce(body.pos, body.nor, body.uv, body.mat, body.tris, few if k == 0 else tris, weld=1e-5, kept=True)
        pos = (pos[kept] - [0, TYRE_RADIUS / UNITS, 0]) * UNITS
        for m in np.unique(mat):
            sel = t[mat == m]
            used, inv = np.unique(sel, return_inverse=True)
            v = vertices(pos[used], nor[kept][used], uv[used])
            v["rgba"][:, :3] = light(model.materials[m])
            name = model.materials[m].tex.get("txdiffuse", "")
            out_meshes.append((runner.POSE + k, tex.get(name, True, size(name)), 0, v, inv.reshape(-1, 3), (FF, None, None, 0)))
    a = np.arange(16) * np.pi / 8
    out_meshes.append(shadow(np.c_[2.6 * np.cos(a), 0 * a, 3.6 * np.sin(a)]))
    pack.write(out, tex.out, tex.order, pack.split_by_chunk(out_meshes, 0), 0, lit=True)
    print("  a runner: %d stills of %d triangles, standing %d" % (len(stills) - 1, len(t), few))
    return tex.skins


def plain(text, most):
    """for the game's own letters: ASCII"""
    t = unicodedata.normalize("NFKD", re.sub(r"<[^>]*>", " ", text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t.replace('"', "'").replace("\\", "/")).strip()[:most]


def called(*names_):
    """the first of these names that the menus' font has letters for, and whether that is the first one as it was"""
    got = next(filter(None, map(names.drawable, names_)), names_[-1])
    flat = lambda s: unicodedata.normalize("NFKC", s).split()
    return got, flat(got) == flat(names_[0])


def base_for(gears, power):
    near = min(abs(g - (gears or 6)) for _, _, g, _ in CARS)
    return min((c for c in CARS if abs(c[2] - (gears or 6)) == near), key=lambda c: abs(c[3] - (power or 280)))[0]


def first_picture(folder, *names):
    for f in names:
        try:
            with open(at(folder, f), "rb") as fp:
                im = open_image(fp.read())
        except OSError:
            continue
        if im:
            return im
    return None


def picture_of(skin):
    return first_picture(skin, "livery.png", "preview.jpg", "preview.png") or Image.new("RGBA", (64, 36), (128, 128, 128, 255))


def badge_of(folder):
    """the manufacturer's mark as the mod has it, None without one"""
    return first_picture(folder, "ui/badge.png", "logo.png")


def pack_id(folder):
    """the pack's own short name, from the mod's folder (or another short name)"""
    name = os.path.basename(os.path.abspath(folder))
    return re.sub(r"[^a-z0-9_-]+", "_", plain(name, 40).lower()).strip("_") or "car_%08x" % zlib.crc32(name.encode("utf-8", "replace"))


def make_pack(a):
    info = acdata.ui(a.mod)
    folder = os.path.basename(os.path.abspath(a.mod))
    ident = pack_id(a.id or folder)
    NOTES.clear()
    name, whole = called((a.name or str(info.get("name") or "")).strip() or folder, folder, ident)
    if not whole:
        NOTES.append("The menus do not have all the letters of its name, so it is called %s" % name)
    gears, power = acdata.gears(a.mod), acdata.power(info)
    runs = runner.is_runner(a.mod)
    base = a.base or (base_for(6, 380) if runs else base_for(gears, power))  # (a character's own power would leave it behind the traffic)
    if base not in [c[0] for c in CARS]:
        raise SystemExit("--base %s: not one of %s" % (base, ", ".join(sorted(c[0] for c in CARS))))
    gauge = None if runs else acdata.gauge(a.mod)
    print("%s (%s): %s gears, %d hp, drives as %s" % (name, ident, gears or "?", power, base))
    os.makedirs(a.out, exist_ok=True)
    out = os.path.join(a.out, ident + ".F3DLC")
    with tempfile.TemporaryDirectory() as d:
        tell(0.05, "the model")
        model, pictures = os.path.join(d, "car.wpk"), os.path.join(d, "names.bin")
        skins = convert_runner(a.mod, model, a.runner_tris, a.page) if runs else convert(a.mod, model, None, a.tris, a.wheel_mid, a.wheel_low, a.page)
        tell(0.7, "its dials and name")
        kind = a.dial if a.dial != "auto" or not gauge else acdata.dial(info)
        shown, parts = dials.pictures(gauge, badge_of(a.mod), kind) if gauge else (None, "")
        print("  dials: %s" % (kind if gauge else "none, it runs" if runs else "the base car's, as the mod has no rev limit"))
        if not runs and not gauge:
            NOTES.append("It has the game's dials, as the mod's rev limit cannot be read (does its folder still have its first name?)")
        paints = [called(acdata.skin_name(s), os.path.basename(s).replace("_", " "), "Paint %d" % k) for k, s in enumerate(skins, 1)]
        if not all(whole for _, whole in paints):
            NOTES.append("The menus do not have all the letters of its paints' names, so some are called otherwise")
        names.write(pictures, name, [(p, picture_of(s)) for (p, _), s in zip(paints, skins)] or [("Standard", picture_of(a.mod))], badge_of(a.mod), shown)
        tell(0.8, "its sound")
        engine = None
        if runs:
            engine, own = runner.steps(a.mod, a.sound == "all")
            print("  sound: %s" % ("its footsteps" if own else "none, as it has no footsteps"))
            if not own:
                NOTES.append("It is silent, as the mod has no footsteps")
        elif a.sound != "none":
            try:
                engine, about = sound.make(a.mod, *acdata.revs(a.mod), "engine_" + a.sound)
                print("  engine sound: %s, %.1f MB" % (about, len(engine) / 1e6))
            except sound.NoSound as e:
                print("  engine sound: the base car's, as %s" % e)
                NOTES.append("It has the game's engine sound, as %s" % e)
        manifest = {
            "id": ident, "type": "car", "name": plain(name, 60) or ident, "author": plain(str(info.get("author") or "Unknown"), 40),
            "version": plain(str(info.get("version") or "1.0"), 20), "description": "An Assetto Corsa mod, converted. Drives as %s." % base,
            "car_model": "car.wpk", "car_pictures": "names.bin", "car_base": base, "car_maker": plain(a.maker or str(info.get("brand") or ""), 24), "car_colors": max(1, len(skins)),
            "car_source": source_of(a.mod),
        }
        if runs:
            manifest["car_dial"] = "none"
        if gauge:
            manifest["car_rpm"] = "%(idle)d %(limiter)d" % gauge
            manifest["car_dial"] = parts
            manifest["car_gears"] = gears
        if engine:
            manifest["car_sound"] = "sound.bin"
        tell(0.9, "packing")
        with zipfile.ZipFile(out + ".part", "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(manifest, indent=1))
            z.write(model, "car.wpk"), z.write(pictures, "names.bin")
            if engine:
                z.writestr("sound.bin", engine)
    os.replace(out + ".part", out)
    print("%s: %.1f MB, ID %s" % (out, os.path.getsize(out) / 1e6, short_id(source_of(a.mod))))
    return out


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mod")
    ap.add_argument("out")
    ap.add_argument("--name", help="as the menus show it (else the mod's own)")
    ap.add_argument("--id", help="the pack's own short name, which the saves know the car by (else the mod's folder)")
    ap.add_argument("--maker", help="the manufacturer it is under in the car select (else the mod's own)")
    ap.add_argument("--base", help="the car it drives as, by its model's name")
    ap.add_argument("--sound", choices=("ext", "int", "none", "all"), default="ext", help="the engine as heard from outside, as in the car, or the base car's; a character has its footsteps alone, with all the walls, hits and wind too")
    ap.add_argument("--dial", choices=("auto",) + dials.KINDS, default="auto", help="the kind of dials in the race (auto: formula for a single-seater, else standard; screen, dials and turbo are kaiffu's)")
    ap.add_argument("--stock")
    ap.add_argument("--tris", type=int, default=16000)
    ap.add_argument("--runner-tris", type=int, default=9000, help="a character's, for each still of it")
    ap.add_argument("--wheel-mid", type=int, default=2500)
    ap.add_argument("--wheel-low", type=int, default=1000)
    ap.add_argument("--page", type=int, default=1024)
    return ap


def main():
    a = parser().parse_args()
    try:
        if a.stock:
            convert(a.mod, a.out, a.stock, a.tris, a.wheel_mid, a.wheel_low, a.page)
        else:
            make_pack(a)
    except kn5.BadModel as e:
        raise SystemExit(str(e)) from None


if __name__ == "__main__":
    main()
