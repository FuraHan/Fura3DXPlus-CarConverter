"""The mod's engine sound: sfx/<car>.bank (FMOD Studio) into sound.bin for the game.

A bank says how its author laid the loops out: which plays at which revs, how they fade into each other, how the throttle mixes the ones on the gas and
off it, and the revs each was recorded at. Those are taken over; nothing is guessed from the sound. FSB5's header is read as in kaiffu's
ac_bank_extract.py (github.com/kaiffu207-bit, MIT).

sound.bin: "F3S1", u16 loops, u16 shots, u32 flags (1: keep the base car's turbine and blow-off), f32 idle and limiter revs; a loop: f32 the revs it was
recorded at, f32 x REVS its level from the idle to the limiter, f32 x GAS its level from no throttle to full; then, as a shot (backfires): u32 rate, u32 n, s16 x n."""
import os
import shutil
import struct
import subprocess
import tempfile
import uuid
import wave

import numpy as np

from acdata import at as at_, inside

REVS, GAS, MOST, RATE, LONG = 48, 9, 16, 32000, 3.2
LOUD = 0.21  # what the game's own engines come to at full throttle, the middle one of its 30 sets (measure.py)
RATES = {1: 8000, 2: 11000, 3: 11025, 4: 16000, 5: 22050, 6: 24000, 7: 32000, 8: 44100, 9: 48000, 10: 96000}


class NoSound(ValueError):
    pass


BROKEN = (struct.error, TypeError, IndexError, KeyError, StopIteration, ValueError, RecursionError, OverflowError, MemoryError)


def _chunks(d, p, e):
    out = []
    while p + 8 <= e:
        t, n = d[p:p + 4], struct.unpack_from("<I", d, p + 4)[0]
        if p + 8 + n > e:
            raise NoSound("its bank is cut off")
        out.append((d[p + 8:p + 12].decode("latin1").strip(), _chunks(d, p + 12, p + 8 + n)) if t == b"LIST" else (t.decode("latin1").strip(), d[p + 8:p + 8 + n]))
        p += 8 + n + (n & 1)
    return out


def _items(b, at):
    """an array: twice the count and one, an item's size, the items"""
    n = struct.unpack_from("<H", b, at)[0] >> 1
    if not n:
        return []
    size = struct.unpack_from("<H", b, at + 2)[0]
    return [b[at + 4 + k * size:at + 4 + (k + 1) * size] for k in range(n)]


class Bank:
    def __init__(self, path, guids):
        with open(path, "rb") as f:
            d = self.data = f.read()
        self.path, self.tmp, self.alone = path, None, ""
        if d[:4] != b"RIFF" or d[8:12] != b"FEV ":
            raise NoSound("its bank is not FMOD Studio's")
        top = _chunks(d, 12, min(len(d), 8 + struct.unpack_from("<I", d, 4)[0]))
        proj = next((v for k, v in top if k == "PROJ"), [])
        sec = lambda name: [v for k, v in next((v for k, v in proj if k == name), []) if k != "LCNT"]
        self.events = {}
        with open(guids, encoding="utf-8", errors="ignore") as f:
            names = {}
            for line in f:
                a, _, b = line.strip().partition(" ")
                try:
                    names[uuid.UUID(a).bytes_le] = b
                except ValueError:
                    pass
        for e in sec("EVTS"):
            b = dict(e)["EVTB"]
            self.events[names.get(b[:16], "?").rsplit("/", 1)[-1]] = b
        self.params = {}
        for p in sec("PRMS"):
            b = dict(p)["PRMB"]
            n = struct.unpack_from("<H", b, 21)[0]
            self.params[b[:16]] = b[23:23 + n].decode("latin1")
        self.parent = {}
        for s in ("GBSS", "MBSS", "IBSS"):
            for bus in sec(s):
                b = next(v for k, v in bus if k in ("GBSB", "MBSB", "IBSB"))
                self.parent[b[:16]] = b[18:34]
        curves = {b[:16]: [struct.unpack("<ff", x[:8]) for x in _items(b, 32)] for b in sec("CRVS")}
        self.ctrl = {}
        for b in sec("CTRS"):  # (what it changes, by which parameter: 0 the volume in dB, 4 a fade's level)
            self.ctrl.setdefault(b[16:32], []).append((self.params.get(b[32:48], ""), struct.unpack_from("<I", b, 64)[0], curves.get(b[48:64]) or []))
        wavs = {b[:16]: struct.unpack_from("<I", b, 22)[0] for b in sec("WAVS")}
        self.inst = {}
        for w in sec("WAIS"):
            w = dict(w)
            self.inst[w["WAIB"][:16]] = (wavs.get(w["WAIB"][16:32], -1), w["INST"])
        self.lists = [[self.inst[x[:16]][0] for x in _items(dict(m)["PLST"], 8) if x[:16] in self.inst] + [self._bus(dict(m)["INST"])] for m in sec("MUIS")]
        self.layouts = {dict(p)["PMLB"][:16]: _items(dict(p)["PMLB"], 48) for p in sec("PMLS")}
        self.fsb = d.find(b"FSB5")
        if self.fsb < 0:
            raise NoSound("its bank has no samples")
        self._subs()

    @staticmethod
    def _bus(inst):
        return inst[83:99]

    def _subs(self):
        d, at = self.data, self.fsb
        ver, n, heads, names, size, self.mode = struct.unpack_from("<6I", d, at + 4)
        p = at + (60 if ver == 1 else 64)
        self.body, end, self.subs = p + heads + names, p + heads, []
        self.end = self.body + size
        for _ in range(n):
            v = struct.unpack_from("<Q", d, p)[0]
            p += 8
            rate, ch, more = RATES.get(v >> 1 & 15, 44100), 2 if v >> 5 & 1 else 1, v & 1
            while more and p + 4 <= end:
                h = struct.unpack_from("<I", d, p)[0]
                more, size, kind = h & 1, h >> 1 & 0xFFFFFF, h >> 25
                if kind == 1:
                    ch = d[p + 4]
                elif kind == 2:
                    rate = struct.unpack_from("<I", d, p + 4)[0]
                p += 4 + size
            self.subs.append((rate, ch, (v >> 6 & 0xFFFFFFF) * 16, v >> 34))

    def sample(self, k):
        """(rate, samples -1..1, one channel)"""
        rate, ch, off, n = self.subs[k]
        kinds = {1: "u1", 2: "<i2", 4: "<i4", 5: "<f4"}
        if self.mode in kinds:
            x = np.frombuffer(self.data, kinds[self.mode], n * ch, self.body + off).astype(np.float64)
            x = (x - 128) / 128 if self.mode == 1 else x / (32768.0 if self.mode == 2 else 2147483648.0 if self.mode == 4 else 1.0)
            return rate, x.reshape(-1, ch).mean(1)
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vgmstream", "vgmstream-cli")
        tool = next((t for t in (os.environ.get("FURA_VGMSTREAM", ""), here, here + ".exe") if os.path.isfile(t)), None) or shutil.which("vgmstream-cli")  # (Android has it elsewhere)
        if not tool:
            raise NoSound("its sound is compressed: put vgmstream-cli (vgmstream.org) into %s" % os.path.dirname(here))
        fsb = self._fsb()
        out = os.path.join(self.tmp.name, "a.wav")
        try:
            if subprocess.run([tool, "-i", "-s", str(k + 1), "-o", out, fsb], capture_output=True).returncode:  # (-i: once, no loop)
                raise NoSound("vgmstream-cli cannot read its sound")
            with wave.open(out) as w:
                ch, rate = w.getnchannels(), w.getframerate()
                return rate, np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, ch).mean(1) / 32768.0
        finally:
            if os.path.exists(out):  # (the next one must not find this one's)
                os.remove(out)

    def _fsb(self):
        """the bank's samples as a file of their own for vgmstream, written once; close() takes it away"""
        if not self.alone:
            self.tmp = self.tmp or tempfile.TemporaryDirectory()
            path = os.path.join(self.tmp.name, "a.fsb")
            with open(path, "wb") as f:
                f.write(memoryview(self.data)[self.fsb:self.end])  # (vgmstream refuses it with anything behind it)
            self.alone = path
        return self.alone

    def close(self):
        if self.tmp:
            self.tmp.cleanup()
        self.tmp, self.alone = None, ""

    def level(self, what, param, x, up=None):
        """how loud the parameter's curves on an instrument or a bus make it at x (1 where it has none)"""
        db, fade = np.zeros_like(x), np.ones_like(x)
        for name, kind, pts in self.ctrl.get(what, []):
            if name != param or not pts:
                continue
            y = np.interp(x, [p[0] for p in pts], [p[1] for p in pts])
            if kind == 0:
                db = db + np.where(y <= -41.9, -200.0, y)
            elif kind == 4:
                fade = fade * np.sqrt(np.clip(y, 0, 1))  # (Studio's fades are bent towards equal power)
        out = fade * 10 ** (db / 20)
        bus = self.parent.get(what) if up is None else up
        return out * self.level(bus, param, x) if bus in self.parent else out

    def engine(self, event, idle, limiter):
        """[(sample, the revs it was recorded at, level by revs, level by throttle)]"""
        rpm = next((p for p, name in self.params.items() if name == "rpms" and p in self.events.get(event, b"") and self.layouts.get(p)), None)
        if rpm is None:
            return []
        revs, gas = np.linspace(idle, limiter, REVS), np.linspace(0, 1, GAS)
        found = {}
        for item in self.layouts[rpm]:
            wav, inst = self.inst.get(item[:16], (-1, b""))
            if wav < 0 or len(inst) < 99:
                continue
            lo, size = struct.unpack_from("<ff", item, 16)
            bus = self._bus(inst)
            root = struct.unpack_from("<f", inst, 69)[0] if self.params.get(inst[53:69]) == "rpms" else 0.0
            a = np.where((revs >= lo - 1) & (revs <= lo + size + 1), self.level(item[:16], "rpms", revs, bus), 0) * 10 ** (struct.unpack_from("<f", inst, 16)[0] / 20)
            t = self.level(item[:16], "throttle", gas, bus)
            if a.max() < 1e-3 or t.max() < 1e-3:
                continue
            key = (bus, wav)  # (a loop in two pieces one after the other, one of them without the revs' pitch, is one loop)
            if key in found:
                r, b, u = found[key]
                found[key] = (max(r, root), np.maximum(b, a), u)
            else:
                found[key] = (root, a, t)
        # the same loops lie on several tracks, one for each side of the car: of those on the gas one track, of those off it one
        tracks = {}
        for (bus, wav), (root, a, t) in found.items():
            side = 1 if t[-1] > 2 * t[0] else -1 if t[0] > 2 * t[-1] else 0
            tracks.setdefault(side, {}).setdefault(bus, []).append((wav, root or 0.5 * (idle + limiter), a, t))
        best = [max(t.values(), key=lambda l: (sum(x[2] for x in l) > 0.05).sum() * 100 + len(l)) for t in tracks.values()]
        return [x for l in best for x in l]


def _resample(x, rate):
    n = max(2, round(len(x) * RATE / rate))
    return np.fft.irfft(np.fft.rfft(x)[:n // 2 + 1], n) * n / len(x)


def _loop(rate, x):
    """a loop as the game takes it: not longer than LONG, its last sample the first again"""
    most, over = int(LONG * rate), int(0.12 * rate)
    if len(x) > most + 2 * over:
        at = min(rate, len(x) - most - over)
        y, k = x[at:at + most].copy(), np.sqrt(np.linspace(0, 1, over))
        y[-over:] = y[-over:] * k[::-1] + x[at - over:at] * k  # (its end goes over into what comes before its start)
        x = y
    x = _resample(x, rate)
    return np.append(x, x[0])


def _data(x):
    return struct.pack("<II", RATE, len(x)) + (np.clip(x, -1, 1) * 32767).round().astype("<i2").tobytes()


def loudness(loops):
    """of [(samples, revs' levels, throttle's levels)] at full throttle, over the revs"""
    return float(np.sqrt(sum((x ** 2).mean() * (a * t[-1]) ** 2 for x, a, t in loops)).mean())


def plan(folder, idle, limiter, event):
    """the mod's bank and how its engine is laid out there; NoSound where it has none that can be used"""
    sfx = at_(folder, "sfx")
    banks = [f for f in inside(sfx) if f.lower().endswith(".bank")]
    guids = at_(sfx, "GUIDs.txt")
    if not banks or not os.path.isfile(guids):
        raise NoSound("it has none of its own")
    if not 0 < idle < limiter:
        raise NoSound("its idle and limiter revs cannot be read")
    try:
        bank = Bank(max(banks, key=os.path.getsize), guids)
        loops = bank.engine(event, idle, limiter)
    except BROKEN as e:
        raise e if isinstance(e, NoSound) else NoSound("its bank cannot be read (%s)" % e)
    if not loops:
        raise NoSound("its engine's loops are not laid out by revs")
    return bank, sorted(loops, key=lambda l: -l[2].max() * l[3].max())[:MOST]


def make(folder, idle, limiter, event="engine_ext"):
    """sound.bin's bytes and a line about them; the engine as heard inside where there is no other"""
    try:
        bank, laid = plan(folder, idle, limiter, event)
    except NoSound:
        bank, laid = plan(folder, idle, limiter, "engine_int")
    try:
        loops = [(_loop(*bank.sample(w)), root, a, t) for w, root, a, t in laid]
        mix = loudness([(x, a, t) for x, _, a, t in loops])
        k = LOUD / max(mix, 1e-4)
        bangs = next((l[:-1] for l in bank.lists if l[-1] in _buses(bank, "backfire_ext")), [])
        shots = [_resample(x[:int(1.2 * r)], r) for r, x in (bank.sample(w) for w in bangs[:4] if w >= 0)]
        shots = [x * 0.7 / max(np.abs(x).max(), 1e-4) for x in shots]
    except BROKEN as e:
        raise e if isinstance(e, NoSound) else NoSound("its bank cannot be read (%s)" % e)
    finally:
        bank.close()
    turbo = any(name.startswith("bov") for l in bank.ctrl.values() for name, _, _ in l)
    out = [struct.pack("<4sHHIff", b"F3S1", len(loops), len(shots), int(turbo), idle, limiter)]
    for x, root, a, t in loops:
        out.append(struct.pack("<f", root) + (a * k).astype("<f4").tobytes() + t.astype("<f4").tobytes() + _data(x))
    out += [_data(x) for x in shots]
    return b"".join(out), "%d loops, %d backfires, %d to %d rpm" % (len(loops), len(shots), idle, limiter)


def _buses(bank, event):
    """the tracks that lead to an event"""
    b = bank.events.get(event, b"")
    ends = {bus for bus in bank.parent if bus in b}
    out = set()
    for bus in bank.parent:
        at = bus
        for _ in range(12):
            if at in ends:
                out.add(bus)
            at = bank.parent.get(at, b"")
    return out


def preview(data, out, seconds=16):
    """sound.bin as the game plays it, up through the gears and off the throttle, into a wav"""
    n, _, _, idle, limiter = struct.unpack_from("<HHIff", data, 4)
    at, sr = 20, 44100
    t = np.arange(int(seconds * sr)) / sr
    x, start = np.zeros_like(t), idle / limiter
    for a, b, lo, hi in [(0, 1, start, start), (1, 3.2, start, 1), (3.3, 5.4, .72, 1), (5.5, 8, .78, 1), (8.1, 11, .82, 1), (11, 14.5, 1, start), (14.5, 99, start, start)]:
        x = np.where((t >= a) & (t < b), lo + (hi - lo) * (t - a) / (b - a), x)
    x = np.where(x == 0, .8, x)
    gas = np.convolve(((t > 1) & (t < 11) & (np.abs(t - 3.25) > .05) & (np.abs(t - 5.45) > .05) & (np.abs(t - 8.05) > .05)).astype(float), np.ones(1500) / 1500, "same")
    revs, place, mix = x * limiter, (x * limiter - idle) / (limiter - idle), np.zeros_like(t)
    for _ in range(n):
        f = np.frombuffer(data, "<f4", 1 + REVS + GAS, at)
        rate, k = struct.unpack_from("<II", data, at + 4 * len(f))
        at += 4 * len(f) + 8
        s = np.frombuffer(data, "<i2", k, at) / 32768
        at += 2 * k
        pos = np.cumsum(revs / f[0] * rate / sr) % (k - 1)
        mix += np.interp(pos, np.arange(k), s) * np.interp(place, np.linspace(0, 1, REVS), f[1:1 + REVS]) * np.interp(gas, np.linspace(0, 1, GAS), f[1 + REVS:])
    with wave.open(out, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(sr)
        w.writeframes((np.tanh(mix) * 32767).astype("<i2").tobytes())
    return t, revs, mix


if __name__ == "__main__":
    import sys
    import acdata
    if len(sys.argv) not in (3, 4):
        raise SystemExit("sound.py <mod folder> <out.wav> [ext or int]: the engine to listen to, up through the gears and back")
    got, line = make(sys.argv[1], *acdata.revs(sys.argv[1]), "engine_" + (sys.argv[3] if len(sys.argv) == 4 else "ext"))
    preview(got, sys.argv[2])
    print(line)
