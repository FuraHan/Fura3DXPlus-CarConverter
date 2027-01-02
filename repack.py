"""A pack this converter made, opened again: its name, maker, base car, dials and sound can be changed without the mod. All else goes into the new pack as it is."""
import io
import json
import os
import re
import shutil
import struct
import zipfile
import zlib

from PIL import Image

import acdata
import convert
import dials
import names
from basecars import CARS

MANIFEST, PICTURES, SOUND = "manifest.json", "names.bin", "sound.bin"


class NoPack(Exception):
    """why it cannot be opened, in words"""


class Files:
    """a .F3DLC, or the folder the game unpacked one into"""
    def __init__(self, path):
        self.zip = None
        if os.path.isdir(path):
            self.folder, self.size = path, {e.name: e.stat().st_size for e in os.scandir(path) if e.is_file(follow_symlinks=False)}
            return
        try:
            self.zip = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            raise NoPack("it is no pack, or it is damaged") from None
        self.size = {i.filename: i.file_size for i in self.zip.infolist() if not i.is_dir()}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        if self.zip:
            self.zip.close()

    def open(self, name):
        return self.zip.open(name) if self.zip else open(os.path.join(self.folder, name), "rb")

    def read(self, name, most=1 << 24):
        """a small file; None if it is not there, or too large to be what it says it is"""
        if self.size.get(name, most + 1) > most:
            return None
        with self.open(name) as f:
            return f.read()


def is_pack(path):
    return os.path.isfile(os.path.join(path, MANIFEST)) if os.path.isdir(path) else path.lower().endswith(".f3dlc")


def inside(folder):
    """the packs in a folder that is none itself, such as the game's dlc"""
    return [e.path for e in sorted(os.scandir(folder), key=lambda e: e.name) if not e.is_symlink() and is_pack(e.path)]


def manifest(files):
    """a car pack's manifest; refused if it is none of this converter's"""
    try:
        m = json.loads((files.read(MANIFEST, 1 << 20) or b"").decode("utf-8-sig"))
    except (ValueError, zipfile.BadZipFile, zlib.error, RuntimeError):
        m = None
    if not isinstance(m, dict) or not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", str(m.get("id"))):
        raise NoPack("it is no pack, or it is damaged")
    if m.get("type") == "map":
        raise NoPack("this is a map pack: Fura3DXPlus Map Converter opens the tracks it made")
    # (the first versions wrote no car_source)
    if m.get("type") != "car" or m.get("car_pictures") != PICTURES or m.get("car_base") not in [c[0] for c in CARS]:
        raise NoPack("this pack was not made by this converter, so it cannot be changed here")
    lost = [n for n in (str(m.get("car_model")), PICTURES) if n not in files.size]
    if lost:
        raise NoPack("the pack is not complete (%s is missing)" % lost[0])
    return m


def pictures(files):
    """its menus' pictures by their numbers (names.write's)"""
    b, at, out = files.read(PICTURES, 1 << 26) or b"", 8, {}
    try:
        magic, n = struct.unpack_from("<4sI", b)
        for _ in range(n if magic == b"WMN3" and n <= 64 else 0):
            k, w, h, size = struct.unpack_from("<iHHI", b, at)
            if w > 2048 or h > 2048:
                raise ValueError
            out[k] = Image.frombytes("RGBA", (w, h), zlib.decompressobj().decompress(b[at + 12:at + 12 + size], w * h * 4))
            at += 12 + size
    except (struct.error, ValueError, zlib.error):
        out = {}
    if names.LOGO not in out:
        raise NoPack("the pack is damaged (%s)" % PICTURES)
    return out


def dial_of(m, pics):
    """(the numbers its dials show, which kind they are), found by drawing them again; (None, "") for the game's own or an older version's"""
    try:
        idle, limiter = map(int, str(m.get("car_rpm")).split())
    except ValueError:
        return None, ""
    now = str(m.get("car_dial"))
    turbo = bool(re.search(r"(^|[^a-z])[bh] ", now))
    for g in (acdata.numbers(idle, limiter, turbo), acdata.numbers(idle, limiter, not turbo)) if 0 < idle < limiter <= 30000 else ():
        for kind in dials.KINDS:
            if dials.pictures(g, pics.get(names.BADGE), kind)[1] == now:
                return g, kind
    return None, ""


def make(path, out, name, maker, base, keep_sound, dial):
    """the pack at `path` as `out`, which may be the same file. dial: one of dials.KINDS, or "" for those it has. Returns the manifest and what to tell the person"""
    notes = []
    with Files(path) as files:
        m = manifest(files)
        was = str(m.get("name") or m["id"])
        pics = pictures(files)
        if name != was:
            shown, whole = convert.called(name, was, m["id"])
            if not whole:
                notes.append("The menus do not have all the letters of its name, so it is called %s" % shown)
            m["name"] = convert.plain(shown, 60) or m["id"]
            pics = {k: im for k, im in pics.items() if not names.CARD <= k < names.SWATCH} | names.titles(shown, pics.get(names.BADGE))
        if dial:
            g, kind = dial_of(m, pics)
            if g and kind != dial:
                drawn, m["car_dial"] = dials.pictures(g, pics.get(names.BADGE), dial)
                pics = {k: im for k, im in pics.items() if k < dials.FIRST} | drawn
        if base not in [c[0] for c in CARS]:
            raise NoPack("there is no car %s in the game" % base)
        m["description"] = str(m.get("description") or "").replace("Drives as %s." % m["car_base"], "Drives as %s." % base)
        m["car_maker"], m["car_base"] = convert.plain(maker, 24), base
        if not keep_sound:
            m.pop("car_sound", None)
        b = io.BytesIO()
        names.save(b, pics)
        new = {MANIFEST: json.dumps(m, indent=1), PICTURES: b.getvalue()}
        try:
            with zipfile.ZipFile(out + ".part", "w", zipfile.ZIP_DEFLATED) as z:
                for n, data in new.items():
                    z.writestr(n, data)
                for n in files.size:
                    if n not in new and (n != SOUND or keep_sound):
                        with files.open(n) as a, z.open(n, "w") as f:
                            shutil.copyfileobj(a, f, 1 << 20)
            files.close()  # (Windows replaces no open file)
            os.replace(out + ".part", out)
        except (zipfile.BadZipFile, zlib.error, EOFError):
            raise NoPack("the pack is damaged") from None
        finally:
            if os.path.exists(out + ".part"):
                os.remove(out + ".part")
    return m, notes
