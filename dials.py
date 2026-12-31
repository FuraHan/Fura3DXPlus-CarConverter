"""The dials a car has in the race, in several kinds: what src/hud.c draws in place of the base car's, and where.

The layouts are learnt from real ones (README.md); every picture is drawn here. Sizes are in points of a screen 768 high, on which the dials' corner is
W x H, with the right edge of all dials at 229: the touch layout has no more room. The pictures are kept twice as large."""
import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from names import fit

FIRST, MOST_PARTS = 45, 8  # (the first one's number in the pack's picture file: PIC_DIAL + 1 in src/cardlc.c)
FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "Saira.ttf")
Z = 4            # drawn this much larger, kept at half of that
W, H = 250, 400  # (the corner's left top is at 774, 262)
K = 1.578        # points of that screen in one of the arcade's
TOP_KMH = 360
WHITE, LABEL = (244, 248, 246), (206, 214, 218)  # (small words: never darker, they must be read at a glance)
RED, LIT = (224, 28, 20), (255, 100, 80)     # a red area; red letters on black
BOOST_BLUE = (64, 206, 255)
KINDS = ("screen", "dials", "turbo", "standard", "formula", "race", "tuner", "digital", "meter", "classic")  # (the first three: kaiffu's)


def z(*a):
    return tuple(v * Z for v in a)


def font(px, weight, wide=100):
    f = ImageFont.truetype(FONT, px)
    f.set_variation_by_axes([weight, wide])
    return f


def dark(c, by=5):
    return tuple(v // by + 8 for v in c)


def canvas(w, h):
    im = Image.new("RGBA", (int(w * Z), int(h * Z)))
    return im, ImageDraw.Draw(im)


def text(im, x, y, s, px, col, weight=800, lean=0.0, anchor="mm", wide=100):
    f = font(int(px * Z), weight, wide)
    b = f.getbbox(s, anchor=anchor)
    m = int(px * Z)
    t = Image.new("L", (int(b[2] - b[0] + 2 * m), int(b[3] - b[1] + 2 * m)))
    ImageDraw.Draw(t).text((m - b[0], m - b[1]), s, 255, f, anchor=anchor)
    if lean:  # (the font has no leaning letters)
        t = t.transform(t.size, Image.AFFINE, (1, lean, -lean * (m - b[1]), 0, 1, 0), Image.BICUBIC)
    c = Image.new("RGBA", t.size, tuple(col[:3]) + (255,))
    c.putalpha(t)
    full = Image.new("RGBA", im.size)
    full.paste(c, (int(x * Z - m + b[0]), int(y * Z - m + b[1])))
    im.alpha_composite(full)


def polar(cx, cy, deg, r):
    a = math.radians(deg)
    return cx + r * math.sin(a), cy - r * math.cos(a)


def ring(d, cx, cy, r1, r2, a, b, fill):
    n = max(2, int(abs(b - a) / 2))
    out = [polar(cx, cy, a + (b - a) * k / n, r2) for k in range(n + 1)] + [polar(cx, cy, b - (b - a) * k / n, r1) for k in range(n + 1)]
    d.polygon([z(*p) for p in out], fill=fill)


def disc(d, cx, cy, r, **k):
    if "width" in k:
        k["width"] = int(k["width"] * Z)
    d.ellipse(z(cx - r, cy - r, cx + r, cy + r), **k)


def shade(w, h, top, bottom):
    """one colour turning into another downwards"""
    g = Image.linear_gradient("L").resize((int(w * Z), int(h * Z)))
    return Image.merge("RGBA", [g.point(lambda v, a=a, b=b: a + (b - a) * v // 255) for a, b in zip(top, bottom)])


def plate(im, x1, y1, x2, y2, r, top, bottom):
    s = shade(x2 - x1, y2 - y1, top, bottom)
    m = Image.new("L", s.size)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, s.width - 1, s.height - 1), r * Z, fill=255)
    im.paste(s, (int(x1 * Z), int(y1 * Z)), m)


def panel(w, h, r):
    """a screen's case: a rim with the light from above, a dark face"""
    im, _ = canvas(w, h)
    plate(im, 0.5, 0.5, w - 0.5, h - 0.5, r, (222, 228, 230, 255), (78, 84, 88, 255))
    plate(im, 2.3, 2.3, w - 2.3, h - 2.3, r - 1.8, (0, 0, 0, 255), (0, 0, 0, 255))
    plate(im, 3.3, 3.3, w - 3.3, h - 3.3, r - 2.8, (48, 52, 57, 255), (15, 16, 18, 255))
    return im


def hoop(im, cx, cy, r1, r2, top, bottom):
    """a round dial's rim, as panel's"""
    s = shade(2 * r2, 2 * r2, top + (255,), bottom + (255,))
    m = Image.new("L", s.size)
    d, e = ImageDraw.Draw(m), int((r2 - r1) * Z)
    d.ellipse((0, 0, s.width - 1, s.height - 1), fill=255)
    d.ellipse((e, e, s.width - 1 - e, s.height - 1 - e), fill=0)
    im.paste(s, (int((cx - r2) * Z), int((cy - r2) * Z)), m)


def track(im, x, y, w, ink=None):
    """the boost's empty bar from x on, y its middle, with its word to the left"""
    if ink:
        text(im, x - 5, y, "BOOST", 12, ink, 650, 0, "rm", 80)
    ImageDraw.Draw(im).rounded_rectangle(z(x - 1, y - 4.5, x + w + 1, y + 4.5), 2 * Z, (20, 30, 38, 255), (128, 136, 142, 255), int(0.8 * Z))


def glow(im, x, y, r, col):
    g, m = Image.new("RGBA", im.size, tuple(col) + (0,)), Image.new("L", im.size)
    ImageDraw.Draw(m).ellipse(z(x - r, y - r, x + r, y + r), fill=170)
    g.putalpha(m.filter(ImageFilter.GaussianBlur(r * Z * 0.45)))
    im.alpha_composite(g)


def mark(im, badge, x, y, size):
    if badge:
        b = fit(badge, int(size * Z))
        im.alpha_composite(b, (int(x * Z - b.width / 2), int(y * Z - b.height / 2)))


def scale(end):
    """the rev dial's numbers: every 1000, or every 2000 of a long one"""
    return range(0, int(end) + 1, 1 if end <= 10 else 2)


SEG = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg", "N": "ceg", "": ""}


def seven(im, x, y, c, h, col, off=None, lean=0.06):
    """a digit of seven bars, its middle at x, y"""
    w, t, g = h * 0.55, h * 0.13, h * 0.02
    e, l, r, a, b = t / 2, x - h * 0.275 + t / 2, x + h * 0.275 - t / 2, y - h / 2 + t / 2, y + h / 2 - t / 2
    d = ImageDraw.Draw(im)
    for n, (x1, y1, x2, y2) in dict(a=(l, a, r, a), b=(r, a, r, y), c=(r, y, r, b), d=(l, b, r, b), e=(l, y, l, b), f=(l, a, l, y), g=(l, y, r, y)).items():
        if n not in SEG[c] and off is None:
            continue
        p = [(x1 + g, y1), (x1 + g + e, y1 - e), (x2 - g - e, y1 - e), (x2 - g, y1), (x2 - g - e, y1 + e), (x1 + g + e, y1 + e)] if y1 == y2 else \
            [(x1, y1 + g), (x1 + e, y1 + g + e), (x1 + e, y2 - g - e), (x1, y2 - g), (x1 - e, y2 - g - e), (x1 - e, y1 + g + e)]
        d.polygon([z(u - lean * (v - y), v) for u, v in p], fill=col if n in SEG[c] else off)


class Dial:
    """the pictures by their numbers and the parts, in the order they are drawn"""

    def __init__(self):
        self.pics, self.parts = {}, []

    def pic(self, im):
        n = FIRST + len(self.pics)
        self.pics[n] = im.resize(((im.width + 1) // 2, (im.height + 1) // 2), Image.LANCZOS)
        return n

    def put(self, kind, pic, x, y, a=0.0, b=0.0, lo=0.0, hi=0.0, lo2=0.0, n=0, inside=None):
        """x, y: its middle in the corner; inside: how far it moves in the first person view, against the rest"""
        self.parts.append([kind, pic, x, y, a, b, lo, hi, lo2, n, inside or (0, 0)])

    def digits(self, px, col, weight=850, lean=0.0, segments=False, high=None, wide=100):
        """a row of 0 to 9 and N; returns its number and how far apart two digits are. high: the revs' row, once more in this colour"""
        if segments:
            step, cell = px * 0.76, px * 1.0
        else:
            f = font(int(px * Z), weight, wide)
            step = max(f.getlength(str(c)) for c in range(10)) / Z
            cell = step + px * (0.1 + 0.7 * abs(lean))
        im, _ = canvas((22 if high else 11) * math.ceil(cell), px * 1.12)
        for k, c in enumerate("0123456789N" * (2 if high else 1)):
            col = high if k > 10 else col
            at = (k + 0.5) * math.ceil(cell)
            if segments:
                seven(im, at, px * 0.56, c, px, col)
            else:
                text(im, at, px * 0.56 + px * 0.36, c, px, col, weight, lean, "ms", wide)
        return self.pic(im), step / K

    def unit(self, px, col, weight=750, lean=0.0, words=("km/h", "MPH"), wide=100):
        im, _ = canvas(2 * math.ceil(px * 3.2), px * 1.5)
        for k, t in enumerate(words):
            text(im, (k + 0.5) * math.ceil(px * 3.2), px * 0.75, t, px, col, weight, lean, wide=wide)
        return self.pic(im)

    def gear(self, x, y, px, col, w=0, h=0, r=0, segments=False, plate=False, inside=None):
        """the gear, wide and leaning as on the game's shifter. w, h, r: its plate, which turns red with a white edge at the limit (plate: draw it unlit too)"""
        for kind, edge, fill in (("p", (128, 134, 138), (8, 8, 9)), ("i", (255, 255, 255), (178, 10, 6)))[0 if plate else 1:]:
            if w:
                im, d = canvas(w + 2, h + 2)
                d.rounded_rectangle(z(1, 1, w + 1, h + 1), r * Z, fill + (255,), edge + (255,), int((1 if kind == "p" else 2.4) * Z))
                self.put(kind, self.pic(im), x, y, inside=inside)
        pic, step = self.digits(px, col, segments=True) if segments else self.digits(px, col, 700, 0.2, wide=115)
        self.put("g", pic, x, y, b=step, n=2, inside=inside)

    def boost(self, x, y, w, col=BOOST_BLUE, inside=None):
        """the bar on track's"""
        im, d = canvas(w, 7)
        d.rounded_rectangle(z(0, 0, w - 0.2, 6.8), 1.5 * Z, col + (255,))
        self.put("h", self.pic(im), x + w / 2, y, 1, lo=0, hi=2, inside=inside)

    def lines(self):
        """the manifest's car_dial. In the first person view the dials are in the screen's middle, low"""
        faces = [(p, self.pics[p[1]]) for p in self.parts if p[0] == "p"]
        box = [(p[2] + p[10][0], p[3] + p[10][1], im.width / 4, im.height / 4) for p, im in faces]
        mid = (min(x - w for x, _, w, _ in box) + max(x + w for x, _, w, _ in box)) / 2
        low = max(y + h for _, y, _, h in box)
        out = []
        for kind, pic, x, y, a, b, lo, hi, lo2, n, (ix, iy) in self.parts:
            at = (560 + (774 + x - 895.5) / K, 228 + (262 + y - 365) / K, 320 + (x + ix - mid) / K, 452 + (y + iy - low) / K)
            out.append("%s %d %s %d" % (kind, pic - FIRST + 1, " ".join("%g" % round(v, 2) for v in (*at, a, b, lo, hi, lo2)), n))
        return ";".join(out)


def _round(g, D, x, y, R, end, value, label, small, red, words, look, badge=None, inside=None, kind="r", gear=False, boost=False):
    """a round dial with its needle, and with gear the plate for its number in the middle. look: face (middle, edge, how solid), ink, red ink, how wide the
    rim, needle, hub, number size"""
    face, ink, warn, rim, needle, hub, px = look
    s = 2 * R + 4
    im, d = canvas(s, s)
    c, turn = s / 2, lambda v: -135 + 270 * v / end
    grad = Image.radial_gradient("L").resize((int(2 * R * Z),) * 2)
    f = Image.merge("RGB", [grad.point(lambda q, i=i: face[0][i] + (face[1][i] - face[0][i]) * min(q, 180) // 180) for i in range(3)]).convert("RGBA")
    m = Image.new("L", f.size)
    ImageDraw.Draw(m).ellipse((0, 0, f.width - 1, f.height - 1), fill=face[2])
    im.paste(f, (int((c - R) * Z), int((c - R) * Z)), m)
    hoop(im, c, c, R * (1 - rim), R, (236, 240, 240), (92, 98, 102))
    hoop(im, c, c, R * (1 - rim) - 1.6, R * (1 - rim), (12, 13, 14), (120, 126, 130))
    d = ImageDraw.Draw(im)
    if red < end:
        ring(d, c, c, R * 0.82, R * 0.92, turn(red), turn(end), RED + (255,))
    n = round(end / label) * small
    for k in range(n + 1):
        v, long = k * label / small, k % small == 0
        d.line(z(*polar(c, c, turn(v), R * 0.92), *polar(c, c, turn(v), R * (0.79 if long else 0.86))), ink + (255,), int((2.6 if long else 1.2) * Z * (0.4 + R / 170)))
    for k in range(round(end / label) + 1):
        text(im, *polar(c, c, turn(k * label), R * 0.64), str(k * label), px, warn if k * label >= red else ink, 750, wide=80)
    text(im, c, c + R * (-0.4 if gear else 0.3), words, max(12.5, R * 0.13), ink, 650, wide=80)
    mark(im, badge, c, c + R * (0.52 if gear else 0.6), R * 0.31)
    if boost:
        track(im, c - 12, c + R * 0.79, 54, ink)
    D.put("p", D.pic(im), x, y, inside=inside)
    hole = 0.27 if gear else 0.13
    im, d = canvas(R * 0.6, s)
    q, tail = R * 0.3, 0 if gear else 0.2
    for side, col in ((-1, needle), (1, tuple(v * 3 // 4 for v in needle))):  # (one half darker: it looks folded)
        d.polygon([z(*p) for p in ((q, c + R * tail), (q + side * R * 0.034, c + R * tail), (q + side * 1.0, c - R * 0.85), (q, c - R * 0.85))], fill=col + (255,))
    disc(d, q, c, R * hole, fill=tuple(v + 74 for v in hub) + (255,))
    disc(d, q, c, R * hole - 1.6, fill=hub + (255,))
    if not gear:
        disc(d, q, c, R * 0.055, fill=tuple(v + 60 for v in hub) + (255,))
    D.put(kind, D.pic(im), x, y, -135, 270, 0, value, inside=inside)
    if gear:
        D.gear(x, y, R * 0.42, (250, 252, 250), 2 * hole * R - 2, 2 * hole * R - 2, hole * R, inside=inside)
    if boost:
        D.boost(x - 12, y + R * 0.79, 54, inside=inside)


def _pair(g, D, badge, look, low, high, inside, middle=True):
    end = g["end"] / 1000
    few = end <= 10
    _round(g, D, *high, TOP_KMH, TOP_KMH, 60, 6, 1e9, "km/h", look[0], None if middle else badge, inside=inside, kind="s")
    _round(g, D, *low, end, g["end"], 1 if few else 2, 5 if few else 4, g["red"] / 1000, "x1000 r/min", look[1], badge if middle else None, gear=middle, boost=g["turbo"])


def standard(g, D, badge):
    """a street car's: two dark dials you can see the road through, as the arcade's, the gear in the middle of the revs"""
    look = [(((26, 28, 28), (8, 9, 9), 222), WHITE, LIT, 0.035, (255, 84, 40), (24, 25, 27), px) for px in (20, 25)]
    _pair(g, D, badge, look, (125, 292, 104), (147, 104, 82), (-213, 202))


def classic(g, D, badge):
    """an old car's: black faces, cream numbers, chrome rings, the gear in a small window"""
    cream = (248, 238, 208)
    look = [(((34, 33, 31), (12, 12, 12), 255), cream, (255, 116, 88), 0.06, (252, 240, 206), (52, 50, 47), px) for px in (21, 24)]
    x, y, R = low = (131, 292, 98)
    _pair(g, D, badge, look, low, (131, 104, 88), (-191, 192), False)
    D.gear(x, y + R * 0.53, 27, cream, 27, 27, 3, plate=True)


def meter(g, D, badge):
    """added meters: a big white rev counter with a shift lamp, a small speed dial by it"""
    look = [(((254, 254, 252), (212, 217, 220), 255), (16, 17, 19), (186, 12, 8), 0.055, (230, 34, 22), (30, 31, 34), px) for px in (16, 25)]
    _pair(g, D, badge, look, (127, 284, 102), (170, 122, 58), (-209, 200))
    D.parts = [p for p in D.parts if p[0] != "i"]  # (the lamp says it here)
    for lit in (False, True):
        im, d = canvas(80, 80)
        c = (255, 120, 20)
        if lit:
            glow(im, 40, 40, 23, c)
        hoop(im, 40, 40, 15, 19, (240, 242, 242), (104, 110, 114))
        d = ImageDraw.Draw(im)
        disc(d, 40, 40, 15.3, fill=(c if lit else (70, 32, 14)) + (255,))
        disc(d, 40, 40, 9 if lit else 5, fill=(255, 236, 190, 255) if lit else (104, 54, 30, 255))
        D.put("i" if lit else "o", D.pic(im), 38, 172, inside=(211, 36))


PANEL, BADGE, ALERT, BLUE, PALE = (10, 13, 20, 194), (41, 56, 82, 242), (242, 31, 26, 242), (64, 217, 255), (190, 214, 245)
BOOST = dict(lo=-0.5, hi=2.0)  # (bar)


def screen(g, D, badge):
    """kaiffu's digital one (v57, draw_ac_custom_meter): a bar of twenty, the speed, the gear on a plate that lights up, the revs, the boost"""
    w, h, n = 216, 102, 20
    x, y, step = 13 + w / 2, 280 + h / 2, (w - 24) / n
    im, d = canvas(w, h)
    d.rounded_rectangle(z(0, 0, w - 0.5, h - 0.5), 10 * Z, PANEL)
    d.rounded_rectangle(z(0, 0, w - 0.5, 3), 1.5 * Z, (255, 115, 20, 242))
    bar, b = canvas(w - 24, 14)
    for k in range(n):
        f = (k + 1) / n
        c = (255, 38, 26) if f > 0.84 else (255, 140, 26) if f > 0.65 else BLUE
        d.rounded_rectangle(z(12 + k * step, 11, 12 + (k + 1) * step - 2, 25), 1.5 * Z, tuple(int(v * 0.18 + q * 0.82) for v, q in zip(c, PANEL)) + (205,))
        b.rounded_rectangle(z(k * step, 0, (k + 1) * step - 2, 14), 1.5 * Z, c + (245,))
    d.rounded_rectangle(z(w - 48, 34, w - 12, 72), 6 * Z, BADGE)
    text(im, 60, 86, "RPM", 11, PALE, 650, anchor="lm")
    if g["turbo"]:
        d.rounded_rectangle(z(110, 82, 202, 91), 3 * Z, (38, 46, 61, 230))
        text(im, 202, 77, "BOOST", 8, BLUE, 650, anchor="rm")
    D.put("p", D.pic(im), x, y)
    lamp, d = canvas(w, h)
    d.rounded_rectangle(z(0, 0, w - 0.5, 3), 1.5 * Z, (255, 38, 30, 255))
    d.rounded_rectangle(z(w - 48, 34, w - 12, 72), 6 * Z, ALERT)
    D.put("i", D.pic(lamp), x, y)
    D.put("l", D.pic(bar), x, y - h / 2 + 18, 1, lo=0, hi=0.98 * g["limiter"], n=n)
    ox, oy = x - w / 2, y - h / 2
    pic, step = D.digits(38, (255, 255, 255), 600)
    D.put("k", pic, ox + 84, oy + 53, a=1, b=step, n=3)
    D.put("u", D.unit(13, PALE, 650, words=("KM/H", "MPH")), ox + 108, oy + 61)
    pic, step = D.digits(31, (255, 255, 255), 650)
    D.put("g", pic, ox + w - 30, oy + 53, b=step, n=2)
    pic, step = D.digits(13, PALE, 650, high=(255, 56, 38))
    D.put("v", pic, ox + 56, oy + 86, a=1, b=step, lo2=0.86 * g["limiter"], n=5)
    if g["turbo"]:
        im, d = canvas(92, 9)
        d.rounded_rectangle(z(0, 0, 91.5, 8.5), 3 * Z, BLUE + (245,))
        D.put("h", D.pic(im), ox + 156, oy + 86.5, 1, **BOOST)


def dials(g, D, badge, turbo=False):
    """kaiffu's round ones: rings of dots, the revs with the gear in them, the speed with its number, the boost of a turbo"""
    left = 0 if turbo else 89  # (where the picture begins, on a strip 330 wide that ends with the corner)
    w, h, sx = 328 - left, 128, -97 + left
    x, y = sx + w / 2, 260 + h / 2
    at = lambda px, py: (px + 97 - left, py - 260)  # (from the corner to the picture)
    im, d = canvas(w, h)
    whole = [("r", 168, 324, 54, None), ("s", 50, 328, 48, None)] + ([("b", -52, 338, 38, None)] if turbo else [])

    def dots(d, cx, cy, r, thick, a, b, n, col):
        for k in range(n):
            disc(d, *polar(cx, cy, -135 + 270 * (a + (b - a) * k / (n - 1)), r), thick / 2, fill=col)
    for kind, px, py, r, _ in whole:
        layer, e = canvas(w, h)
        c = at(px, py)
        disc(e, *c, r + (6 if kind == "b" else 8), fill=PANEL)
        im.alpha_composite(layer)
        d = ImageDraw.Draw(im)
        dots(d, *c, r, *((4.5, 0, 0.83, 22, (122, 129, 142, 255)) if kind == "r" else (4.2, 0, 1, 22, (118, 129, 146, 255)) if kind == "s" else (3.5, 0, 1, 18, (45, 142, 170, 255))))
    c = at(168, 324)
    dots(d, *c, 54, 5.5, 0.83, 1, 7, (244, 36, 26, 255))
    d.rounded_rectangle(z(c[0] - 13, c[1] + 10, c[0] + 13, c[1] + 36), 5 * Z, BADGE)
    text(im, c[0], c[1] - 21, "RPM", 11, PALE, 650)
    if turbo:
        text(im, *at(-52, 338 + 15), "TURBO", 9, BLUE, 700)
    D.put("p", D.pic(im), x, y)
    lamp, e = canvas(w, h)
    dots(e, *c, 54, 5.5, 0.83, 1, 7, (255, 105, 50, 255))
    e.rounded_rectangle(z(c[0] - 13, c[1] + 10, c[0] + 13, c[1] + 36), 5 * Z, ALERT)
    D.put("i", D.pic(lamp), x, y)
    for kind, px, py, r, _ in whole:
        long, thick, col = {"r": (46, 4, (255, 82, 26, 255)), "s": (41, 3.8, (255, 242, 242, 255)), "b": (32, 3.2, (64, 235, 255, 255))}[kind]
        im, e = canvas(8, 2 * long + 4)
        e.rounded_rectangle(z(4 - thick / 2, 2, 4 + thick / 2, long), thick / 2 * Z, col)
        D.put(kind, D.pic(im), px, py, -135, 270, **(BOOST if kind == "b" else dict(lo=0, hi=g["limiter"] if kind == "r" else TOP_KMH)))
    pic, step = D.digits(20, (255, 255, 255), 650)
    D.put("g", pic, 168, 347, b=step, n=2)
    D.put("k", pic, 50, 349, b=step, n=3)
    D.put("u", D.unit(10, PALE, 650, words=("KM/H", "MPH")), 50, 366)


def turbo(g, D, badge):
    dials(g, D, badge, True)


def formula(g, D, badge):
    """a single-seater's steering wheel screen: lamps, the gear in the middle, speed and revs beside it, a bar"""
    w, h, n, bars = 226, 168, 15, 28
    x, y, ox, oy = 3 + w / 2, 216 + h / 2, 3, 216
    im = panel(w, h, 13)
    plate(im, 9, 27, w - 9, h - 9, 4, (0, 0, 0, 255), (8, 10, 12, 255))
    d = ImageDraw.Draw(im)
    colour, step = lambda k: ((40, 235, 80), (255, 48, 40), (72, 128, 255))[k // 5], (w - 36) / (n - 1)
    lit, _ = canvas(n * step, 24)
    for k in range(n):
        disc(d, 18 + k * step, 15, 5.2, fill=(0, 0, 0, 255))
        disc(d, 18 + k * step, 15, 4.4, fill=dark(colour(k), 4) + (255,))
        glow(lit, (k + 0.5) * step, 12, 7, colour(k))
    for k in range(n):
        e = ImageDraw.Draw(lit)
        disc(e, (k + 0.5) * step, 12, 4.8, fill=colour(k) + (255,))
        disc(e, (k + 0.5) * step, 11, 2.2, fill=tuple(v + (255 - v) * 2 // 3 for v in colour(k)) + (255,))
    top = h - 45 if g["turbo"] else h - 33
    for q in (w / 2 - 37, w / 2 + 37):
        d.line(z(q, 34, q, top - 9), (86, 94, 100, 255), Z)
    d.line(z(14, top - 5, w - 14, top - 5), (86, 94, 100, 255), Z)
    text(im, w - 43, 43, "r/min", 14, LABEL, 650, wide=85)
    bw = (w - 30) / bars
    bar, b = canvas(w - 30, 16)
    for k in range(bars):
        r = g["end"] * (k + 1) / bars
        c = (255, 56, 44) if r > g["red"] else (255, 200, 40) if r > 0.85 * g["red"] else (61, 237, 90)
        up = 0 if r > g["red"] else 4  # (its red end stands higher)
        d.rectangle(z(15 + k * bw + 0.6, top + up, 15 + (k + 1) * bw - 0.6, top + 16), fill=dark(c, 5) + (255,))
        b.rectangle(z(k * bw + 0.6, up, (k + 1) * bw - 0.6, 16), fill=c + (255,))
    if g["turbo"]:
        track(im, 50, h - 18, w - 65, LABEL)
    mid = (34 + top - 9) / 2
    D.put("p", D.pic(im), x, y)
    D.put("l", D.pic(lit), x, oy + 15, 1, lo=0.8 * g["red"], hi=0.5 * (g["red"] + g["limiter"]), lo2=1, n=n)
    D.put("l", D.pic(bar), x, oy + top + 8, 1, lo=0, hi=g["end"], n=bars)
    D.gear(x, oy + mid, 70, WHITE)
    pic, step = D.digits(43, WHITE, 750, wide=75)
    D.put("k", pic, ox + 43, oy + mid + 9, b=step, n=3)
    pic, step = D.digits(26, WHITE, 750, high=LIT, wide=75)
    D.put("v", pic, ox + w - 43, oy + mid + 9, b=step, lo2=g["red"], n=5)
    D.put("u", D.unit(14, LABEL, 650, wide=85), ox + 43, oy + 43)
    if g["turbo"]:
        D.boost(ox + 50, oy + h - 18, w - 65)


def race(g, D, badge):
    """a touring car's screen: a sweep that opens to the right, big numbers, lamps from both ends"""
    w, h, n, end = 230, 168, 5, g["end"] / 1000
    x, y, ox, oy = w / 2 - 1, 216 + h / 2, -1, 216
    im = panel(w, h, 9)
    d = ImageDraw.Draw(im)
    colours, step = [(50, 235, 80), (50, 235, 80), (255, 196, 30), (255, 196, 30), (255, 50, 40)], (w - 56) / (2 * n - 1)
    lit, _ = canvas(n * step, 24)
    for k, c in enumerate(colours):
        for q in (k, 2 * n - 1 - k):
            d.rounded_rectangle(z(28 + q * step - 7, 7.4, 28 + q * step + 7, 15.4), 2 * Z, fill=(0, 0, 0, 255))
            d.rounded_rectangle(z(28 + q * step - 6, 8.4, 28 + q * step + 6, 14.4), 2 * Z, fill=dark(c, 4) + (255,))
        glow(lit, (k + 0.5) * step, 12, 8, c)
    for k, c in enumerate(colours):
        ImageDraw.Draw(lit).rounded_rectangle(z((k + 0.5) * step - 6.4, 8.2, (k + 0.5) * step + 6.4, 15.8), 2 * Z, c + (255,))
    plate(im, 8, 22, w - 8, h - 8, 4, (250, 252, 250, 255), (196, 202, 204, 255))
    d = ImageDraw.Draw(im)
    long = 194
    top = lambda t: (t * long, 62 - 58 * math.sin(t * math.pi / 2) ** 0.9)
    low = lambda t: (t * long, 62 - 32 * math.sin(t * math.pi / 2) ** 0.8)

    def band(d, ox, oy, a, b, col):
        t = [a + (b - a) * i / 60 for i in range(61)]
        d.polygon([z(p[0] + ox, p[1] + oy) for p in [top(v) for v in t] + [low(v) for v in reversed(t)]], fill=col)
    bar, b = canvas(long, 64)
    red = g["red"] / g["end"]
    band(b, 0, 0, 0, red, (28, 32, 38, 255))
    band(b, 0, 0, red, 1, (222, 22, 14, 255))
    bx, by = 18, 46
    band(d, bx, by, 0, 1, (178, 184, 188, 255))
    band(d, bx, by, red, 1, (240, 160, 152, 255))
    for v in range(int(end) + 1):
        p, q = top(v / end), low(v / end)
        for e, sx, sy in ((d, bx, by), (b, 0, 0)):
            e.line(z(p[0] + sx, p[1] + sy, q[0] + sx, q[1] + sy), (236, 240, 240, 255), int(1.4 * Z))
        if v in scale(end):
            text(im, p[0] + bx + (3 if v == 0 else 0), p[1] + by - 9, str(v), 17, (176, 10, 6) if v * 1000 >= g["red"] else (14, 15, 17), 750, 0.15, wide=80)
    text(im, 15, 35, "x1000 r/min", 13, (48, 52, 56), 650, 0.15, "lm", wide=80)
    if g["turbo"]:
        track(im, 116, h - 18, w - 132, (48, 52, 56))
    D.put("p", D.pic(im), x, y)
    halves = D.pic(lit), D.pic(lit.transpose(Image.FLIP_LEFT_RIGHT))
    for k, way in enumerate((1, -1)):
        D.put("l", halves[k], x - way * n * step / 2, oy + 11.4, way, lo=0.75 * g["red"], hi=0.5 * (g["red"] + g["limiter"]), lo2=1, n=n)
    D.put("l", D.pic(bar), ox + bx + long / 2, oy + by + 32, 1, lo=0, hi=g["end"])
    ink, mid = (14, 15, 17), 119 if g["turbo"] else 130
    D.gear(ox + 44, oy + 132, 58, ink)
    pic, step = D.digits(52, ink, 800, 0.15, wide=80)
    D.put("k", pic, ox + 166, oy + mid, a=1, b=step, n=3)
    D.put("u", D.unit(14, (48, 52, 56), 700, 0.15, wide=80), ox + 202, oy + mid + 13)
    if g["turbo"]:
        D.boost(ox + 116, oy + h - 18, w - 132, (0, 104, 190))


def tuner(g, D, badge, col=(255, 200, 40)):
    """a tuned car's screen: a coloured ring, and a window in the corner that has no numbers"""
    R, end = 113, g["end"] / 1000
    x, y, s = 116, 266, 2 * R + 4
    c, turn = s / 2, lambda v: 180 + 270 * v / end
    im, d = canvas(s, s)
    red = g["red"] / 1000
    disc(d, c, c, R - 1, fill=(16, 17, 18, 255))
    ring(d, c, c, 70, R - 5, 180, 450, col + (255,))
    ring(d, c, c, 70, R - 5, turn(red), 450, (206, 16, 12, 255))
    ring(d, c, c, 60, 65, 180, 450, (74, 62, 24, 255))
    hoop(im, c, c, R - 5, R, (236, 240, 240), (84, 90, 94))
    d = ImageDraw.Draw(im)
    for v in scale(end):
        for k in range(5):
            q, long = v + k * (scale(end).step) / 5, k == 0
            if q <= end:
                d.line(z(*polar(c, c, turn(q), R - 5), *polar(c, c, turn(q), R - (14 if long else 10))), (WHITE if q >= red else (12, 12, 12)) + (255,), int((2.4 if long else 1.2) * Z))
        text(im, *polar(c, c, turn(v) + (6 if v == 0 else -6 if v == end else 0), R - 27), str(v), 25, WHITE if v >= red else (14, 14, 14), 750, wide=80)
    mark(im, badge, c, c - 34, 34)
    if g["turbo"]:
        text(im, c - 25, c + 24, "BOOST", 12, LABEL, 650, wide=80)
        track(im, c - 43, c + 36, 36)
    D.put("p", D.pic(im), x, y)
    lit, b = canvas(s, s)
    ring(b, c, c, 56, 70, 180, 450, (255, 255, 255, 255))
    ring(b, c, c, 58, 68, 180, 450, (255, 40, 28, 255))
    D.put("i", D.pic(lit), x, y)
    im, d = canvas(30, s)
    for side, q in ((-1, (255, 255, 255, 255)), (1, (196, 200, 204, 255))):
        d.polygon([z(*p) for p in ((15, c + 14), (15 + side * 3.2, c + 14), (15 + side * 1.1, c - R + 9), (15, c - R + 9))], fill=q)
    disc(d, 15, c, 14, fill=(112, 118, 122, 255))
    disc(d, 15, c, 12.6, fill=(26, 27, 29, 255))
    D.put("r", D.pic(im), x, y, 180, 270, 0, g["end"])
    a = R - 1  # the window: a quarter of the dial, over the needle
    im, d = canvas(a, a)
    d.pieslice(z(4 - a, 4 - a, a - 1, a - 1), 0, 90, fill=(8, 9, 10, 255))
    d.line(z(4, a - 5, 4, 4, a - 5, 4), (170, 174, 176, 255), int(1.5 * Z), joint="curve")
    text(im, 28, 92, "GEAR", 12, LABEL, 650, wide=80)
    D.put("p", D.pic(im), x + a / 2, y + a / 2)
    pic, step = D.digits(45, WHITE, 750, wide=80)
    D.put("k", pic, x + 90, y + 30, a=1, b=step, n=3)
    D.gear(x + 28, y + 70, 38, WHITE)
    D.put("u", D.unit(14, col, 650, wide=80), x + 74, y + 59)
    if g["turbo"]:
        D.boost(x - 43, y + 36, 36)


def digital(g, D, badge):
    """a digital cluster of the 80s and 90s: a flat bow of bars, red digits of seven bars"""
    R, n, end, w, h = 150, 45, g["end"] / 1000, 238, 160
    x, y = w / 2 - 9, 224 + h / 2
    ox, oy = x - w / 2, y - h / 2
    c, cy, turn = w / 2, 168, lambda v: -42 + 84 * v / end
    im = canvas(w, h)[0]
    out = [z(*polar(c, cy, a, R + 16)) for a in range(-46, 47, 2)] + [z(w - 1, h - 1), z(1, h - 1)]
    m = Image.new("L", im.size)
    ImageDraw.Draw(m).polygon(out, fill=255)
    im.paste(shade(w, h, (34, 36, 40, 255), (8, 8, 10, 255)), (0, 0), m)
    d = ImageDraw.Draw(im)
    d.line(out + out[:1], (150, 156, 160, 255), int(2 * Z), joint="curve")
    lit, b = canvas(w, 60)
    for k in range(n):
        v = k * end / n
        hot = v * 1000 >= g["red"]
        q = (255, 58, 40) if hot else (255, 170, 40)
        for e, up, f in ((d, 0, dark(q)), (b, -5, q)):
            ring(e, c, cy + up, R - 9, R + (11 if hot else 7), turn(v) + 0.22, turn(v + end / n) - 0.22, f + (255,))
    for v in scale(end):
        text(im, *polar(c, cy, turn(v), R - 21), str(v), 18, LIT if v * 1000 >= g["red"] else WHITE, 700, wide=80)
    red, amber, big, top = (255, 82, 56, 255), (255, 184, 64, 255), 45, 66
    for x1, x2, q in ((43, 151, (40, 5, 4, 255)), (157, 195, (38, 22, 4, 255))):
        d.rounded_rectangle(z(x1, top, x2, top + 56), 3 * Z, q, (92, 98, 102, 255), Z)
    for k in range(3):
        seven(im, 132 - k * big * 0.76, top + 28, "", big, red, (66, 12, 10, 255))
    seven(im, 176, top + 28, "", big, amber, (62, 38, 10, 255))
    text(im, 176, top + 66, "GEAR", 13, LABEL, 650, wide=80)
    text(im, 14, h - 13, "x1000 r/min", 13, LABEL, 650, 0, "lm", wide=80)
    if g["turbo"]:
        track(im, 128, h - 13, w - 144, LABEL)
    D.put("p", D.pic(im), x, y)
    D.put("c", D.pic(lit), x, oy + 5 + 30, -42, 84, 0, g["end"], lo2=(cy - 5 - 30) / K, n=n)
    pic, step = D.digits(big, red, segments=True)
    D.put("k", pic, ox + 132 + big * 0.38, oy + top + 28, a=1, b=step, n=3)
    D.gear(ox + 176, oy + top + 28, big, amber, 38, 56, 3, segments=True)
    D.put("u", D.unit(13, LABEL, 650, wide=80), ox + 98, oy + top + 66)
    if g["turbo"]:
        D.boost(ox + 128, oy + h - 13, w - 144)


def pictures(gauge, badge=None, kind="standard"):
    """gauge: acdata.gauge's; returns the pictures and the manifest's car_dial"""
    D = Dial()
    globals()[kind](gauge, D, badge)
    return D.pics, D.lines()


def preview(gauge, badge=None, kind="standard", gear=4, kmh=183):
    """the dials as the race shows them (src/hud.c own_part), at four fifths of the revs"""
    D = Dial()
    globals()[kind](gauge, D, badge)
    revs = 0.8 * gauge["limiter"]
    place = lambda p, im: (p[2] * 2 - im.width / 2, p[3] * 2 - im.height / 2)
    faces = [(place(p, D.pics[p[1]]), D.pics[p[1]].size) for p in D.parts if p[0] == "p"]
    x0, y0 = (int(min(at[i] for at, _ in faces)) - 8 for i in (0, 1))
    out = Image.new("RGBA", tuple(int(max(at[i] + size[i] for at, size in faces)) + 8 - (x0, y0)[i] for i in (0, 1)))

    def lay(im, x, y):
        full = Image.new("RGBA", out.size)
        full.paste(im, (round(x) - x0, round(y) - y0))
        out.alpha_composite(full)
    for p in D.parts:
        what, im, (x, y), (a, b, lo, hi, lo2, n) = p[0], D.pics[p[1]], place(p, D.pics[p[1]]), p[4:10]
        t = min(1.0, max(0.0, ((kmh if what == "s" else 0.6 if what in "bh" else revs) - lo) / (hi - lo))) if hi > lo else 0.0
        if what in "po":
            lay(im, x, y)
        elif what in "srb":
            big = im.rotate(-(a + b * t), Image.BICUBIC, expand=True)
            lay(big, p[2] * 2 - big.width / 2, p[3] * 2 - big.height / 2)
        elif what in "lhc":
            t = math.floor(t * n + 0.001) / n if n else t
            keep = Image.new("L", im.size)
            if what == "c":
                cx, cy, r = im.width / 2, im.height / 2 + lo2 * K * 2, im.width + im.height
                ImageDraw.Draw(keep).pieslice((cx - r, cy - r, cx + r, cy + r), a - 90, a + b * t - 90, 255)
            else:
                w = im.width * t
                ImageDraw.Draw(keep).rectangle((im.width - w, 0, im.width, im.height) if a < 0 else (0, 0, w - 1, im.height), 255)
            lay(Image.composite(im, Image.new("RGBA", im.size), keep), x, y)
        elif what in "kvgu":
            cells = {"v": 22, "u": 2}.get(what, 11)
            w, s = im.width / cells, "0" if what == "u" else str({"k": kmh, "v": int(revs / 50 + 0.5) * 50, "g": gear}[what])
            right = p[2] * 2 + b * K * 2 * (-0.5 if a > 0 else 0.5 * (len(s) - 1))
            for q, c in enumerate(reversed(s)):
                c = int(c) + (11 if what == "v" and 0 < lo2 < revs else 0)
                lay(im.crop((round(c * w), 0, round((c + 1) * w), im.height)), right - q * b * K * 2 - w / 2, y)
    return out
