"""The pictures a car needs in the menus, in the sizes and the look of the game's own: the file src/cardlc.c reads (its numbers are there)."""
import functools
import os
import struct
import unicodedata
import zlib

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.realpath(os.environ.get("FURA3DXPLUS") or os.path.join(HERE, "..", "Fura3DXPlus"))  # the game's own folder: its model writer and its font are used (the packages hold both)
FONT = next((f for f in (os.path.join(d, "LibreFranklin[wght].ttf") for d in (HERE, os.path.join(GAME, "tools", "headline", "fonts"))) if os.path.isfile(f)), None)
if not FONT:
    raise SystemExit("Fura3DXPlus is not beside this folder: clone it there, or give its folder in FURA3DXPLUS")
LOGO, BGLOGO, PLATE, BADGE, CARD, SWATCH, COLOR, CARD_COLOR = 0, 1, 2, 3, 4, 8, 20, 32
Z = 4  # drawn this much larger, then made smaller


def font(px, weight):
    f = ImageFont.truetype(FONT, px)
    f.set_variation_by_axes([weight])
    return f


@functools.cache
def _has(c):
    """whether the font has this letter: one it lacks is drawn as the same empty box as U+FFFF, which is no letter"""
    f = font(32, 900)
    return bytes(f.getmask(c)) != bytes(f.getmask("\uffff"))


def drawable(text):
    """what the font can draw of it, in one line; "" if no letter or number is left"""
    text = "".join(c if _has(c) else "".join(filter(_has, unicodedata.normalize("NFKC", c))) for c in " ".join(text.split()))
    return " ".join(text.split()) if any(c.isalnum() for c in text) else ""


def split(words):
    """in two lines, as even as they get"""
    cut = min(range(1, len(words)), key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:]))))
    return [" ".join(words[:cut]), " ".join(words[cut:])]


def fitted(lines, w, h, px, weight):
    """the lines' mask, the biggest letters up to px high that fit w x h, in the middle of it"""
    for size in range(px * Z, 4 * Z, -1):
        f = font(size, weight)
        boxes = [f.getbbox(t, anchor="ls") for t in lines]
        step = int(size * 0.95)
        if max(b[2] - b[0] for b in boxes) <= w * Z and step * (len(lines) - 1) + size * 0.75 <= h * Z:
            break
    im = Image.new("L", (w * Z, h * Z))
    d = ImageDraw.Draw(im)
    top = (h * Z - step * (len(lines) - 1) - size * 0.72) / 2 + size * 0.72
    for k, t in enumerate(lines):
        d.text((w * Z / 2, top + k * step), t, 255, f, anchor="ms")
    return im, size


def title(name, w, h, px, weight):
    one, size = fitted([name], w, h, px, weight)
    if size < 0.7 * px * Z and " " in name:
        two, size2 = fitted(split(name.split()), w, h, px, weight)
        if size2 > size:
            return two
    return one


def paint(size, mask, fill, at, edge=None, wide=0):
    """a mask as a picture of `size`: its colour (or a grey from top to bottom), over an edge around it"""
    full = Image.new("L", (size[0] * Z, size[1] * Z))
    full.paste(mask, (at[0] * Z, at[1] * Z))
    out = Image.new("RGBA", full.size, tuple(edge or (fill if isinstance(fill, tuple) else (150, 150, 150))) + (0,))
    if edge:
        out.paste(tuple(edge) + (255,), (0, 0), full.filter(ImageFilter.MaxFilter(2 * wide + 1)))
    if not isinstance(fill, tuple):
        fill = fill.resize(full.size).convert("RGBA")
    else:
        fill = Image.new("RGBA", full.size, fill + (255,))
    fill.putalpha(255)
    out = Image.composite(fill, out, full) if edge else Image.merge("RGBA", fill.split()[:3] + (full,))
    return out.resize(size, Image.LANCZOS)


def strip(text, h, most):
    """one line of a card or of the colour select: dark letters with a light edge"""
    f = font(int(h * 0.8) * Z, 700)
    w = min(most, -(-f.getbbox(text)[2] // Z) + 8)
    mask, _ = fitted([text], w - 4, h - 3, int(h * 0.8), 700)
    return paint((w, h), mask, (24, 24, 28), (2, 1), (240, 240, 240), 5)


def swatch(picture):
    """the colour's button: the skin's own little picture under the game's gloss"""
    w, h = 64 * Z, 36 * Z
    im = picture.convert("RGBA")
    flat = Image.new("RGBA", im.size, (128, 128, 128, 255))
    flat.alpha_composite(im)
    k = min(w / im.width, h / im.height)
    small = flat.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS).convert("RGB")
    im = Image.new("RGB", (w, h), small.getpixel((small.width // 2, 2)))
    im.paste(small, ((w - small.width) // 2, (h - small.height) // 2))
    gloss = Image.new("L", (1, h))
    for y in range(h):
        t = y / h
        gloss.putpixel((0, y), int(255 * (0.55 - 0.5 * t if t < 0.36 else 0.0)))
    im = Image.composite(Image.new("RGB", im.size, (255, 255, 255)), im, gloss.resize((w, h)))
    shape = Image.new("L", (w, h))
    ImageDraw.Draw(shape).rounded_rectangle((0, 0, w - 1, h - 1), 6 * Z, 255)
    im.putalpha(shape)
    out = Image.new("RGBA", (128 * Z, 64 * Z))
    out.paste(im, (32 * Z, 14 * Z))
    return out.resize((128, 64), Image.LANCZOS)


def fit(picture, size):
    """a picture as large as goes into size x size, in the middle"""
    im = picture.crop(picture.getbbox() or (0, 0) + picture.size)
    k = size / max(im.size)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", (size, size))
    out.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
    return out


def titles(name, badge=None):
    """the pictures that have the car's name; badge: the manufacturer's mark"""
    grey = Image.linear_gradient("L").point(lambda v: 85 + v * 110 // 255)
    pics = {
        LOGO: paint((256, 64), title(name, 206, 52, 46, 900), (0, 32, 128), (25, 6)),
        BGLOGO: paint((512, 128), title(name, 360, 100, 60, 900), grey, (76, 14)),
        PLATE: paint((128, 32), title(name, 80, 24, 20, 900), (255, 255, 255), (24, 4), (0, 0, 0), 5),
    }
    if badge:  # (beside the car's name too)
        pics[BADGE] = fit(badge, 128)
        pics[LOGO] = paint((256, 64), title(name, 154, 52, 46, 900), (0, 32, 128), (77, 6))
        pics[LOGO].alpha_composite(fit(badge, 46), (27, 9))
    words = name.split()
    lines = split(words) if len(words) > 1 and len(name) > 14 else [name]
    for k, t in enumerate(lines):
        pics[CARD + k] = strip(t, 20, 200)
    return pics


def save(f, pics):
    f.write(struct.pack("<4sI", b"WMN3", len(pics)))
    for k, im in pics.items():
        z = zlib.compress(im.tobytes(), 9)
        f.write(struct.pack("<iHHI", k, *im.size, len(z)) + z)


def write(path, name, colours, badge=None, more=None):
    """colours: (name, picture of it) for each; badge: the manufacturer's mark; more: other pictures by their numbers"""
    pics = titles(name, badge)
    for k, (colour, picture) in enumerate(colours):
        pics[SWATCH + k], pics[COLOR + k], pics[CARD_COLOR + k] = swatch(picture), strip(colour, 15, 200), strip(colour, 20, 200)
    pics.update(more or {})
    with open(path, "wb") as f:
        save(f, pics)
    return pics
