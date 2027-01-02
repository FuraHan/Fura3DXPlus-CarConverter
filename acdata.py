"""What an Assetto Corsa mod says about itself: ui_car.json, its skins' names, and the .ini files in data/ or data.acd.

The key of data.acd is worked out as in kaiffu's ac_to_s3dx.py (github.com/kaiffu207-bit, MIT)."""
import json
import os
import re
import struct


def at(folder, name):
    """a mod's file or folder, whatever case its maker wrote it in (Windows does not care, Linux does); the plain path if there is none"""
    for part in name.split("/"):
        path = os.path.join(folder, part)
        if not os.path.exists(path):
            path = next((f for f in inside(folder) if os.path.basename(f).lower() == part.lower()), path)
        folder = path
    return folder


def inside(folder):
    """what is in a folder, sorted; nothing if there is no such folder"""
    try:
        return sorted(os.path.join(folder, f) for f in os.listdir(folder))
    except OSError:
        return []


def _json(path):
    try:
        with open(path, encoding="utf-8-sig", errors="ignore") as f:
            got = json.loads(re.sub(r",\s*([}\]])", r"\1", f.read()), strict=False)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def ui(folder):
    return _json(at(folder, "ui/ui_car.json"))


def skin_name(skin):
    return " ".join(str(_json(at(skin, "ui_skin.json")).get("skinname") or "").split()) or os.path.basename(skin).replace("_", " ")


def power(info):
    """0 if the mod does not say. 1,200 and 1.200 and 1 200 are the same, and the number before the unit is the one ("V12 600bhp")"""
    specs = info.get("specs")
    text = str(specs.get("bhp", "")) if isinstance(specs, dict) else ""
    text = re.sub(r"(?<![\w.,])(\d{1,2})[.,'\s](?=\d{3}(?!\d))", r"\1", text).replace(",", ".")
    number = r"(?<![\w.])(\d+(?:\.\d+)?)"
    m = re.search(number + r"\s*(?:[bw]?hp|ps|cv)\b", text, re.I) or re.search(number, text)
    return float(m[1]) if m else 0.0


def _key(name):
    s = name.lower().encode("latin-1", "ignore")
    n = len(s)
    div = lambda a, b: int(a / b)  # (C's: towards zero)
    a = sum(s)
    b = 0
    for i in range(0, n - 1, 2):
        b = b * s[i] - s[i + 1]
    c = 0
    for i in range(1, n - 3, 3):
        c = div(c * s[i], s[i + 1] + 27) - 27 - s[i - 1]
    d = 0x1683 - sum(s[1:])
    e = 0x42
    for i in range(1, n - 4, 4):
        e = (s[i] + 15) * e * (s[i - 1] + 15) + 22
    f = 0x65 - sum(s[i] for i in range(0, n - 2, 2))
    g = 0xAB
    for i in range(0, n - 2, 2):
        g %= s[i]
    h = 0xAB
    for i in range(n - 1):
        h = div(h, s[i]) + s[i + 1]
    return "-".join(str(x & 0xFF) for x in (a, b, c, d, e, f, g, h)).encode()


def _names(folder):
    """what the car's folder may have been called when data.acd was made: its own name, and what the sounds and the model call it"""
    yield os.path.basename(os.path.abspath(folder))
    try:
        with open(at(folder, "sfx/GUIDs.txt"), encoding="utf-8", errors="ignore") as f:
            yield from dict.fromkeys(re.findall(r"event:/cars/([^/\s]+)/", f.read()))
    except OSError:
        pass
    for f in inside(at(folder, "sfx")) + inside(folder):
        if f.lower().endswith((".bank", ".kn5")):
            yield os.path.splitext(os.path.basename(f))[0]


def _open(raw, folder):
    """an .ini of data.acd as text, by the first of the names that gives a [SECTION]; "" if none does (a wrong key is off by little: most of it looks like text too)"""
    for name in _names(folder):
        key = _key(name)
        text = bytes((c - key[i % len(key)]) & 0xFF for i, c in enumerate(raw))
        if re.search(rb"^[ \t]*\[[A-Z][A-Z0-9_]+\][ \t]*(;.*)?\r?$", text, re.M | re.I):
            return text.decode("utf-8", "ignore")
    return ""


def data_file(folder, name):
    """the text of a file in the mod's data/ or data.acd ("" if there is none, or it cannot be read)"""
    try:
        with open(at(folder, "data/" + name), encoding="utf-8", errors="ignore") as f:
            return f.read()
    except OSError:
        pass
    try:
        with open(at(folder, "data.acd"), "rb") as f:
            d = f.read()
    except OSError:
        return ""
    p = 8 if d[:4] == struct.pack("<i", -1111) else 0
    while p + 8 <= len(d):
        n = struct.unpack_from("<I", d, p)[0]
        if n > 255 or p + 8 + n > len(d):
            break
        entry, size = d[p + 4:p + 4 + n].decode("utf-8", "replace"), struct.unpack_from("<I", d, p + 4 + n)[0]
        p += 8 + n
        if p + 4 * size > len(d):
            break
        if entry.lower() == name:
            return _open(d[p:p + 4 * size:4], folder)
        p += 4 * size
    return ""


def revs(folder):
    """the engine's idle and its limiter, 0 where the mod does not say"""
    t = data_file(folder, "engine.ini")
    got = [re.search(r"^\s*%s\s*=\s*(\d+)" % k, t, re.M) for k in ("MINIMUM", "LIMITER")]
    return [int(m[1]) if m else 0 for m in got]


def number(folder, name, section, key):
    """a number of an .ini file, 0 if it is not there"""
    m = re.search(r"^\s*\[%s\][^\[]*?^\s*%s\s*=\s*(-?\d+(?:\.\d+)?)" % (section, key), data_file(folder, name), re.M | re.S)
    return float(m[1]) if m else 0.0


def gears(folder):
    """how many forward gears, 0 if the mod does not say"""
    n = number(folder, "drivetrain.ini", "GEARS", "COUNT")
    return int(n) if 1 <= n <= 12 else 0


def dial(info):
    """the kind of dials (dials.KINDS) that suits the car: a single-seater has a screen on its wheel"""
    tags = info.get("tags")
    words = " ".join([str(info.get("name", "")), str(info.get("class", ""))] + [str(t) for t in (tags if isinstance(tags, list) else [])])
    return "formula" if re.search(r"\bformula\b|\bf1\b|\bopen.?wheel|\bsingle.?seater", words, re.I) else "standard"


def numbers(idle, limiter, turbo):
    return {"turbo": turbo, "idle": idle, "limiter": limiter, "end": 1000 * -(-(limiter + 1) // 1000), "red": int(0.9 * limiter)}


def gauge(folder):
    """what the rev counter shows: idle, limiter, end (the dial's) and red, where its red part begins. None if the mod has no limiter"""
    idle, limiter = revs(folder)
    if not 2000 <= limiter <= 30000:
        return None
    if not 300 <= idle <= 0.6 * limiter:
        idle = min(1000, limiter // 4)
    turbo = any(float(b) > 0 for b in re.findall(r"^\s*MAX_BOOST\s*=\s*(\d*\.?\d+)", data_file(folder, "engine.ini"), re.I | re.M)) or \
        bool(re.search(r"^\s*\[[^\]]*(TURBO|BOOST)", data_file(folder, "analog_instruments.ini"), re.I | re.M))
    return numbers(idle, limiter, turbo)
