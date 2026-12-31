"""Reduces a model to a number of triangles with meshoptimizer (meshopt/, MIT), which moves nothing: what is left keeps its own corners, normals
and texture places."""
import ctypes
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PRUNE, PERMISSIVE, FOLDS = 1 << 3, 1 << 5, 1 << 7
PROTECT = 2
_lib = None


def _simplify():
    global _lib
    if _lib is None:
        _lib = ctypes.CDLL(os.path.join(HERE, "meshopt", "simplify.dll" if sys.platform == "win32" else "simplify.so")).meshopt_simplifyWithAttributes
        P, Z = ctypes.c_void_p, ctypes.c_size_t
        _lib.restype, _lib.argtypes = Z, [P, P, Z, P, Z, Z, P, Z, P, Z, P, Z, ctypes.c_float, ctypes.c_uint, P]
    return _lib


def reduce(pos, nor, uv, mat, tris, target, weld=1e-3, w_nor=0.25, w_uv=0.5, options=PRUNE | PERMISSIVE | FOLDS, kept=False):
    """pos, nor, uv by vertex, mat by triangle; returns the same five, with about `target` triangles; kept: with which of the vertices each was, too"""
    corner = tris.reshape(-1)
    place, at = np.unique(np.round(pos[corner] / weld).astype(np.int64), axis=0, return_inverse=True)
    at = at.reshape(-1)
    # one vertex for each place, normal, texture place and material
    skin = np.c_[at, np.round(uv[corner] * 8192).astype(np.int64), np.repeat(mat, 3)]
    _, first, to = np.unique(np.c_[skin, np.round(nor[corner] * 32).astype(np.int64)], axis=0, return_index=True, return_inverse=True)
    f, src = to.reshape(-1, 3), corner[first]
    where = at[first]
    ok = (where[f[:, 0]] != where[f[:, 1]]) & (where[f[:, 1]] != where[f[:, 2]]) & (where[f[:, 0]] != where[f[:, 2]])
    f, mat = f[ok], mat[ok]
    p = (place[where] * weld).astype(np.float32)
    if len(f) > target:
        # a place where the material or the texture jumps stays such a place
        looks = np.unique(skin, axis=0)
        lock = (np.bincount(looks[:, 0], minlength=len(place))[where] > 1).astype(np.uint8) * PROTECT
        attr = np.ascontiguousarray(np.c_[nor[src], uv[src]], np.float32)
        weight = np.array([w_nor] * 3 + [w_uv] * 2, np.float32)
        idx, out, err = f.astype(np.uint32).reshape(-1).copy(), np.zeros(f.size, np.uint32), ctypes.c_float()
        for how in (options, options & ~PRUNE):  # (pruning can throw a whole part away in one step: a wheel was gone)
            n = _simplify()(out.ctypes.data, idx.ctypes.data, idx.size, p.ctypes.data, len(p), 12, attr.ctypes.data, 20, weight.ctypes.data, 5,
                            lock.ctypes.data, int(target) * 3, 1e9, how, ctypes.byref(err))
            if n > target * 3 * 0.8:
                break
        by_vertex = np.zeros(len(p), mat.dtype)
        by_vertex[f.reshape(-1)] = np.repeat(mat, 3)  # (a vertex has one material)
        f = out[:n].reshape(-1, 3).astype(np.int64)
        mat = by_vertex[f[:, 0]]
    used, inv = np.unique(f, return_inverse=True)
    out = p[used].astype(float), nor[src][used], uv[src][used], mat, inv.reshape(-1, 3)
    return out + (src[used],) if kept else out


def unseen(pos, tris, size=260):
    """1 for each triangle that shows from nowhere round or above, nor touches one that does (a z-buffer of points from 17 sides). The coarse picture is on purpose: slivers
    in gaps would take most of the triangles there are to give (measured: a tenth of the picture wrong with a finer one, a fortieth with this)"""
    p = pos - (pos.min(0) + pos.max(0)) / 2
    half = np.linalg.norm(p, axis=1).max()
    a, b, c = (p[tris[:, k]] for k in range(3))
    step = 2 * half / size
    face = np.cross(b - a, c - a)
    # points on each triangle, more on a longer one
    longest = np.sqrt(np.maximum(np.maximum(((b - a) ** 2).sum(1), ((c - a) ** 2).sum(1)), ((c - b) ** 2).sum(1)))
    n = np.clip(np.ceil(1.5 * longest / step).astype(int) + 1, 2, 500)
    pts, own = [], []
    for k in np.unique(n):
        sel = np.nonzero(n == k)[0]
        i, j = np.meshgrid(np.arange(k), np.arange(k))
        keep = i + j < k
        u, v = (i[keep] + 1 / 3) / k, (j[keep] + 1 / 3) / k
        q = a[sel][:, None] * (1 - u - v)[None, :, None] + b[sel][:, None] * u[None, :, None] + c[sel][:, None] * v[None, :, None]
        pts.append(q.reshape(-1, 3))
        own.append(np.repeat(sel, len(u)))
    pts, own = np.concatenate(pts), np.concatenate(own)
    seen = np.zeros(len(tris), bool)
    for x in (-1, 0, 1):
        for y in (-1, 0):  # (the way the eye looks: never up)
            for z in (-1, 0, 1):
                if not (x or y or z):
                    continue
                d = np.array([x, y, z], float) / np.sqrt(x * x + y * y + z * z)
                side = np.cross(d, [0, 1, 0] if abs(d[1]) < 0.9 else [1, 0, 0])
                side /= np.linalg.norm(side)
                up = np.cross(side, d)
                keep = (face @ d < 0)[own]  # (backs are not drawn)
                q, o = pts[keep], own[keep]
                at = ((q @ side + half) / step).astype(int).clip(0, size) * (size + 1) + ((q @ up + half) / step).astype(int).clip(0, size)
                depth = q @ d
                front = np.full((size + 1) ** 2, 9e9)
                np.minimum.at(front, at, depth)
                seen[o[depth <= front[at]]] = True
    # what touches a seen one stays too, else pinholes open between the picture's points
    _, place = np.unique(np.round(pos * 1000).astype(np.int64), axis=0, return_inverse=True)
    corners = place.reshape(-1)[tris]
    touched = np.zeros(corners.max() + 1, bool)
    touched[corners[seen]] = True
    return ~touched[corners].any(axis=1)
