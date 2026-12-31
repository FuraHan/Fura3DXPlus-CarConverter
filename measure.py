"""how loud the game's own engines are at full throttle (sound.LOUD); needs the game's converted data"""
import re
import wave
import numpy as np
import sound
from names import GAME
S = open(GAME + "/src/sounddb.h").read()
D = GAME + "/output/data/sound/engine/"
got = []
for m in re.finditer(r'\{ \{ ("\w+"(?:, "\w+"){3}) \}, \{ ("\w+"(?:, "\w+"){3}) \},.*?\n\s*(\{ .*?\}),\n\s*(\{ .*?\}) \}', S):
    p = 0
    revs = np.linspace(2500, 8000, 56)
    for names, bands, k in ((m[1], m[3], 0.30), (m[2], m[4], 0.34)):
        for n, b in zip(re.findall(r'"(\w+)"', names), re.findall(r"\{ (\d+), (\d+), (\d+), (\d+), (\d+) \}", bands)):
            r0, r1, base, r2, r3 = map(int, b)
            w = wave.open(D + n + ".wav")
            x = np.frombuffer(w.readframes(w.getnframes()), "<i2" if w.getsampwidth() == 2 else "u1").astype(float)
            x = x / 32768 if w.getsampwidth() == 2 else (x - 128) / 128
            g = np.where((revs < r0) | (revs > r3), 0, np.where(revs < r1, (revs - r0) / max(r1 - r0, 1), np.where(revs <= r2, 1, (revs - r3) / min(r2 - r3, -1))))
            p = p + (x ** 2).mean() * (k * np.clip(g, 0, 1) ** 0.2778) ** 2
    got.append(np.sqrt(p).mean())
print(len(got), "sets, loudness", np.round(np.percentile(got, [0, 25, 50, 75, 100]), 3))
