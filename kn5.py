"""Reads Assetto Corsa .kn5 models (version 5 and 6). The layout is taken from the v55 converter's tools/ac_to_s3dx.py."""
import mmap
import struct
from dataclasses import dataclass, field

import numpy as np


class BadModel(ValueError):
    pass


@dataclass
class Material:
    name: str
    shader: str
    blend: int
    alpha_test: bool
    tex: dict       # slot (lower case) -> texture name
    props: dict     # name -> its first number


@dataclass
class Mesh:
    name: str
    path: tuple     # the names of the nodes above it
    material: int
    pos: np.ndarray
    nor: np.ndarray
    uv: np.ndarray
    tris: np.ndarray
    world: np.ndarray          # row-vector matrix of its node
    bones: list = field(default_factory=list)   # a skinned mesh's: (node name, inverse bind matrix)
    weights: np.ndarray = None
    joints: np.ndarray = None


@dataclass
class Model:
    version: int
    textures: dict   # name -> file bytes (a view into the mapped model)
    materials: list
    meshes: list
    nodes: dict      # name -> world matrix (the first of a name)
    tree: list       # (name, parent index, local matrix)


class _Reader:
    def __init__(self, data):
        self.d, self.o = data, 0

    def take(self, n):
        if n < 0 or self.o + n > len(self.d):
            raise BadModel("the model is cut off or damaged")
        b = self.d[self.o:self.o + n]
        self.o += n
        return b

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def count(self, most):
        n = self.u32()
        if n > most:
            raise BadModel("the model is damaged (a count of %d)" % n)
        return n

    def text(self):
        return str(self.take(self.count(4096)), "utf-8", "replace")

    def floats(self, n):
        return np.frombuffer(self.take(4 * n), "<f4")


def read(path):
    with open(path, "rb") as f:
        try:  # (mapped, not read: the pictures are most of it, and stay in the file until one is opened)
            r = _Reader(memoryview(mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)))
        except ValueError:  # (an empty file cannot be mapped)
            raise BadModel("the model is empty") from None
    if b"__AC_SHADERS_PATCH_KN5ENC" in bytes(r.d[-64:]):  # (the rest reads like any model, but its corners and normals are scrambled)
        raise BadModel("its maker has locked this model (encrypted with Custom Shaders Patch), so it cannot be converted")
    if r.take(6) != b"sc6969":
        raise BadModel("not a .kn5 model, or one its maker has locked")
    version = r.u32()
    if version > 5:
        r.u32()
    textures = {}
    for _ in range(r.count(4096)):
        r.u32()
        name = r.text()
        textures[name] = r.take(r.u32())
    materials = []
    for _ in range(r.count(4096)):
        name, shader = r.text(), r.text()
        blend, test = r.take(2)
        r.u32()
        props = {}
        for _ in range(r.count(4096)):
            key = r.text()
            props[key] = float(r.floats(10)[0])
        tex = {}
        for _ in range(r.count(256)):
            slot = r.text().lower()
            r.u32()
            tex[slot] = r.text()
        materials.append(Material(name, shader, blend, bool(test), tex, props))
    meshes, nodes, tree = [], {}, []

    def node(parent, at, path, shown):
        if len(path) > 200:
            raise BadModel("the model is damaged (nodes too deep)")
        kind, name, children = r.u32(), r.text(), r.count(65536)
        shown = r.take(1)[0] != 0 and shown  # (in this order: the byte is there under a hidden part too)
        world, me = parent, at
        if kind == 1:
            local = r.floats(16).reshape(4, 4).astype(np.float64)
            world, me = local @ parent, len(tree)
            tree.append((name, at, local))
            nodes.setdefault(name, world)
        elif kind in (2, 3):
            _, visible, _ = r.take(3)
            bones = [(r.text(), r.floats(16).reshape(4, 4).astype(np.float64)) for _ in range(r.count(4096))] if kind == 3 else []
            wide = 19 if kind == 3 else 11
            n = r.count(1 << 22)
            v = np.nan_to_num(r.floats(n * wide).reshape(n, wide), posinf=0.0, neginf=0.0)
            tris = np.frombuffer(r.take(2 * r.count(1 << 24)), "<u2")
            tris = tris[:len(tris) // 3 * 3].reshape(-1, 3).astype(np.int64)
            material = r.u32()
            r.take(12)
            drawn = 1
            if kind == 2:
                r.take(16)
                drawn = r.take(1)[0]
            if len(tris) and (tris.max() >= n or material >= len(materials)):
                raise BadModel("the model is damaged (mesh %s)" % name)
            if shown and visible and drawn and len(tris):
                meshes.append(Mesh(name, path, material, v[:, :3].astype(np.float64), v[:, 3:6].astype(np.float64), v[:, 6:8].copy(), tris,
                                   world, bones, v[:, 11:15].copy() if bones else None, np.clip(v[:, 15:19], -1, 65535).astype(np.int64) if bones else None))
        else:
            raise BadModel("the model is damaged (node kind %d)" % kind)
        for _ in range(children):
            node(world, me, path + (name,), shown)

    node(np.eye(4), -1, (), True)
    return Model(version, textures, materials, meshes, nodes, tree)
