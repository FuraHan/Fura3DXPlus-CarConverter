"""A mod that is a character who runs (Formula Uma): its bones are worked out here, and the game gets one still for each moment of a step.

The model's groups POSE + k are the stills: 0 standing, then STEPS each of the walk, the jog and the run, a whole step (left and right) from where one
foot lands, 0, the other one at 0.458 of it (src/app.c shows them by the way run and the speed). What the clips' phases mean is from the mod's own
settings, as kaiffu's ac_ksanim.c has them.

Another kind has no clips: a script of the mod moves its fourteen parts while it drives (BAF's Sonic). That one gets a walk, a jog and a run of our own."""
import mmap
import os
import re
import struct
import wave

import numpy as np

from acdata import at, inside

POSE, STEPS = 0xF000, 24                       # (WPK_POSE and RUN_STEPS in src/render.h)
GAITS = (("walk", 2 / 48), ("jog", 3 / 36), ("run", 27 / 36))  # and where in the clip the first foot lands
PARTS = ["BODY", "HEAD"] + [s + p for s in "LR" for p in ("THIGH", "SHIN", "BOOT", "BICEP", "FORE", "GLOVE")]


def parts_of(names):
    """part -> its node, for a character in parts (SP_LTHIGH and so on); None for anything else"""
    for n in names:
        if n.endswith("LTHIGH") and all(n[:-6] + p in names for p in PARTS):
            return {p: n[:-6] + p for p in PARTS}


def in_parts(folder):
    """parts_of() without reading the whole model: this is asked for every mod"""
    for f in inside(folder):
        if f.lower().endswith(".kn5") and os.path.getsize(f):
            with open(f, "rb") as h, mmap.mmap(h.fileno(), 0, access=mmap.ACCESS_READ) as d:
                k = d.find(b"LTHIGH")
                name = re.search(rb"\w*$", d[max(0, k - 32):k])[0] if k >= 0 else b""
                if k >= 0 and all(d.find(name + p.encode()) >= 0 for p in PARTS):
                    return True
    return False


def is_runner(folder):
    return in_parts(folder) or all(os.path.isfile(at(folder, "animations/uma_%s.ksanim" % g)) for g in ("idle", "walk", "jog", "run"))


def clip(path):
    """bone name -> its matrices, one for each frame"""
    with open(path, "rb") as f:
        d = f.read()
    try:
        version, count = struct.unpack_from("<ii", d)
        if version != 1 or not 0 < count <= 4096:
            raise ValueError
        at, out = 8, {}
        for _ in range(count):
            n, = struct.unpack_from("<i", d, at)
            name = d[at + 4:at + 4 + n].decode("utf-8", "replace")
            at += 4 + n
            frames, = struct.unpack_from("<i", d, at)
            if n < 0 or not 0 <= frames <= 8192:
                raise ValueError
            out[name] = np.nan_to_num(np.frombuffer(d, "<f4", 16 * frames, at + 4)).reshape(-1, 4, 4).astype(float)
            at += 4 + 64 * frames
        return out
    except (struct.error, ValueError):
        raise SystemExit(os.path.basename(path) + " is damaged, or of a kind this tool does not know") from None


class Body:
    """the model's meshes as one, and how they stand in a frame of a clip"""

    def __init__(self, model):
        self.meshes, self.tree = [m for m in model.meshes if m.bones], model.tree
        self.parts = parts_of({name for name, _, _ in self.tree})
        if self.parts:  # (rigid parts hang on one bone, their node; the other things in it, such as Sonic as a ball, stay out)
            own = set(self.parts.values())
            self.meshes = [m for m in model.meshes if (m.path[-1] in own if not m.bones else any(b in own for b, _ in m.bones))]
            for m in self.meshes:
                if not m.bones:
                    m.bones, m.joints, m.weights = [(m.path[-1], np.eye(4))], np.zeros((len(m.pos), 4), int), np.tile([1.0, 0, 0, 0], (len(m.pos), 1))
        if not self.meshes:
            raise SystemExit("the model has no bones to run with")
        place = {}
        for i, (name, _, _) in enumerate(self.tree):
            place.setdefault(name, i)
        self.place = place
        self.uv = np.concatenate([m.uv for m in self.meshes])
        self.mat = np.concatenate([np.full(len(m.tris), m.material) for m in self.meshes])
        base = np.cumsum([0] + [len(m.pos) for m in self.meshes])
        self.tris = np.concatenate([m.tris + b for m, b in zip(self.meshes, base)])
        self.pos, self.nor = np.concatenate([m.pos for m in self.meshes]), np.concatenate([m.nor for m in self.meshes])

    def at(self, moves, frame):
        world = []
        for name, up, local in self.tree:
            m = moves.get(name)
            if m is not None and len(m):
                local = m[min(frame, len(m) - 1)]
            world.append(local @ world[up] if up >= 0 else local)
        pos, nor = [], []
        for m in self.meshes:
            pal = np.array([bind @ world[self.place[bone]] if bone in self.place else np.eye(4) for bone, bind in m.bones])
            w = np.where((m.joints >= 0) & (m.joints < len(pal)), m.weights, 0.0)
            w = w / np.maximum(w.sum(1), 1e-9)[:, None]
            mix = np.einsum("vk,vkij->vij", w, pal[np.clip(m.joints, 0, len(pal) - 1)])
            pos.append(np.einsum("vi,vij->vj", np.c_[m.pos, np.ones(len(m.pos))], mix)[:, :3])
            nor.append(np.einsum("vi,vij->vj", m.nor, mix[:, :3, :3]))
        return np.concatenate(pos), np.concatenate(nor)


# of our own gaits: how long a foot stays down, how far it reaches (parts of the leg's length), how high it swings, how far the hips sink and bounce, the lean,
# the heel's kick, the arms: where they hang, how far they swing, the elbow (radians, forwards)
OWN = {"walk": (0.60, 0.42, 0.16, 0.05, 0.02, 0.04, 0.7, 0.0, 0.45, 0.25), "jog": (0.40, 0.62, 0.42, 0.13, 0.06, 0.16, 1.2, -0.25, 0.7, 1.2),
       "run": (0.30, 0.80, 0.62, 0.20, 0.08, 0.42, 1.5, -1.25, 0.12, 0.15)}


def turn(a):
    """about the x axis; what hangs down swings forwards (+z)"""
    return np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])


def own_step(body, gait, phase):
    """name -> its matrix, at a moment of the step: the left foot lands at 0, the right one at 0.458 as in the clips. Our own, nothing is taken from a mod's script"""
    down, reach, lift, sink, bounce, lean, kick, hang, swing, elbow = OWN[gait]
    world = []
    for _, up, local in body.tree:
        world.append(local @ world[up] if up >= 0 else local)
    rest = {p: world[body.place[n]] for p, n in body.parts.items()}
    joint = {p: m[3, :3] for p, m in rest.items()}
    out = {}

    def put(part, angle, to):
        m = np.eye(4)
        m[:3, :3] = turn(angle)
        m[3, :3] = to - joint[part] @ m[:3, :3]
        name = body.parts[part]
        up = body.tree[body.place[name]][1]
        out[name] = (rest[part] @ m @ np.linalg.inv(world[up] if up >= 0 else np.eye(4)))[None]

    long = np.mean([np.linalg.norm(joint[s + a] - joint[s + b]) for s in "LR" for a, b in (("THIGH", "SHIN"), ("SHIN", "BOOT"))]) * 2
    middle = joint["BODY"] + [0, long * (-sink - bounce * np.cos(4 * np.pi * (phase - down / 2))), 0]
    on_body = lambda p: middle + (joint[p] - joint["BODY"]) @ turn(-lean)
    put("BODY", -lean, middle)
    put("HEAD", -lean * 0.3, on_body("HEAD"))
    for s, q in (("L", phase % 1), ("R", (phase - 0.4583) % 1)):
        air = 1 - down
        keys = [0, down * 0.25, down * 0.7, down, down + air * 0.35, down + air * 0.75, 1]
        pitch = np.interp(q, keys, [0.3, 0, 0, -0.6, -kick, -0.2, 0.3])
        u = max(0.0, (q - down) / air)
        z = reach * long / 2 * (1 - 2 * q / down if q < down else -np.cos(np.pi * u))
        # (the sole's end that is down stays above the ground)
        foot = joint[s + "BOOT"] + [0, long * (lift * np.sin(np.pi * u) + (0.45 if pitch < 0 else 0.3) * abs(np.sin(pitch))), z]
        hip, a, b = on_body(s + "THIGH"), joint[s + "SHIN"] - joint[s + "THIGH"], joint[s + "BOOT"] - joint[s + "SHIN"]
        la, lb = np.hypot(*a[1:]), np.hypot(*b[1:])
        way = lambda v: np.arctan2(v[2], -v[1])
        d = np.clip(np.hypot(*(foot - hip)[1:]), abs(la - lb) * 1.01 + 1e-6, (la + lb) * 0.999)
        thigh = way(foot - hip) + np.arccos(np.clip((la * la + d * d - lb * lb) / (2 * la * d), -1, 1))  # (the knee goes forwards)
        shin = thigh - np.pi + np.arccos(np.clip((la * la + lb * lb - d * d) / (2 * la * lb), -1, 1))
        put(s + "THIGH", thigh - way(a), hip)
        knee = hip + a @ turn(thigh - way(a))
        put(s + "SHIN", shin - way(b), knee)
        put(s + "BOOT", pitch, knee + b @ turn(shin - way(b)))
        arm = hang - swing * np.cos(2 * np.pi * q)
        shoulder = on_body(s + "BICEP")
        put(s + "BICEP", arm, shoulder)
        hand = shoulder + (joint[s + "FORE"] - joint[s + "BICEP"]) @ turn(arm)
        put(s + "FORE", arm + elbow, hand)
        put(s + "GLOVE", arm + elbow, hand + (joint[s + "GLOVE"] - joint[s + "FORE"]) @ turn(arm + elbow))
    return out


def poses(body, folder):
    """each still's corners, the feet on the ground (y 0)"""
    if body.parts:
        out = [body.at({}, 0)]
        for gait, _ in GAITS:
            out += [body.at(own_step(body, gait, k / STEPS), 0) for k in range(STEPS)]
        low = [min(p[:, 1].min() for p, _ in out[a:b]) for a, b in [(0, 1)] + [(1 + g * STEPS, 1 + (g + 1) * STEPS) for g in range(3)]]
        return [(p - [0, low[(k + STEPS - 1) // STEPS], 0], n) for k, (p, n) in enumerate(out)]
    read = lambda g: clip(at(folder, "animations/uma_%s.ksanim" % g))
    pos, nor = body.at(read("idle"), 0)
    out = [(pos - [0, pos[:, 1].min(), 0], nor)]
    for gait, first in GAITS:
        moves = read(gait)
        n = max(len(m) for m in moves.values()) - 1  # (the last frame is the first again)
        frames = [body.at(moves, f) for f in range(n)]
        low = min(p[:, 1].min() for p, _ in frames)
        for k in range(STEPS):
            f = (first + k / STEPS) % 1 * n
            a, b, t = frames[int(f) % n], frames[(int(f) + 1) % n], f % 1
            out.append((a[0] + (b[0] - a[0]) * t - [0, low, 0], a[1] + (b[1] - a[1]) * t))
    return out


def steps(folder, rest=False):
    """sound.bin with the footsteps alone (src/ownsound.h: flag 2; rest: 4 too, the walls, hits and wind are heard): four soft ones, then four hard ones,
    silent ones if the mod has none; and whether it has"""
    shots = []
    for kind in ("soft", "hard"):
        files = [f for f in inside(at(folder, "extension/audio")) if re.fullmatch(r"hoof_%s_.*\.wav" % kind, os.path.basename(f), re.I)][:4]
        for f in files:
            with wave.open(f) as w:
                if w.getsampwidth() != 2:
                    continue
                x = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, w.getnchannels()).mean(1)
                shots.append(struct.pack("<II", w.getframerate(), len(x)) + x.astype("<i2").tobytes())
    f = at(folder, "extension/pasos.wav")
    if not shots and os.path.isfile(f):  # (BAF's characters: four steps in one second; soft ones are the same, more quietly)
        with wave.open(f) as w:
            if w.getsampwidth() == 2:
                x = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, w.getnchannels()).mean(1)
                shots = [struct.pack("<II", w.getframerate(), len(s)) + (s * loud).astype("<i2").tobytes() for loud in (0.5, 1) for s in np.array_split(x, 4)]
    own = len(shots) == 8
    if not own:
        shots = [struct.pack("<II4x", 8000, 2)] * 2
    return struct.pack("<4sHHIff", b"F3S1", 0, len(shots), 6 if rest else 2, 1000, 8500) + b"".join(shots), own
