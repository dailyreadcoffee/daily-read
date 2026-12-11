#!/usr/bin/env python3
"""Calm, original ambient music for the videos, made from scratch (no samples).

make_music(seconds, seed, path) writes a 44.1 kHz stereo WAV: a slow pad
moving through four soft chords, a gentle low drone, sparse bell-like notes,
and a long reverb-style tail. The seed (e.g. the date) picks the key and
chord order, so each day sounds a little different.
"""
import hashlib, math, sys, wave
import numpy as np

SR = 44100
KEYS = [57, 59, 60, 62, 64, 65]          # A3 B3 C4 D4 E4 F4 (MIDI) roots
PROGS = [[0, 5, 3, 4], [0, 3, 5, 4], [0, 4, 5, 3], [5, 3, 0, 4]]   # scale degrees
MAJOR = [0, 2, 4, 5, 7, 9, 11]

def hz(m): return 440.0 * 2 ** ((m - 69) / 12)

def chord(root, degree):
    notes = []
    for k in (0, 2, 4, 6):  # 7th chord, soft
        idx = degree + k
        notes.append(root + MAJOR[idx % 7] + 12 * (idx // 7))
    return notes

def env(n, attack, release):
    e = np.ones(n)
    a, r = int(attack * SR), int(release * SR)
    if a: e[:a] = np.linspace(0, 1, a) ** 2
    if r: e[-r:] *= np.linspace(1, 0, r) ** 2
    return e

def pad_voice(f, n, rng):
    t = np.arange(n) / SR
    det = 1 + rng.uniform(-0.002, 0.002)
    s = (np.sin(2 * math.pi * f * t) + 0.5 * np.sin(2 * math.pi * f * det * 2 * t + 1.3)
         + 0.25 * np.sin(2 * math.pi * f * 3 * t + 0.7))
    trem = 0.85 + 0.15 * np.sin(2 * math.pi * rng.uniform(0.08, 0.2) * t + rng.uniform(0, 6))
    return s * trem

def reverb(x, decay=0.5):
    out = x.copy()
    for d, g in ((0.029, 0.5), (0.037, 0.45), (0.041, 0.42), (0.053, 0.38), (0.087, 0.3), (0.131, 0.25)):
        k = int(d * SR)
        y = np.zeros_like(x)
        y[k:] = x[:-k] * g
        for _ in range(3):  # a few feedback passes
            y[k:] += y[:-k] * decay * g
        out += y
    return out

def make_music(seconds, seed, path):
    rng = np.random.default_rng(int(hashlib.sha256(str(seed).encode()).hexdigest()[:8], 16))
    root = int(rng.choice(KEYS)) - 12
    prog = PROGS[int(rng.integers(len(PROGS)))]
    n = int(seconds * SR)
    L = np.zeros(n); R = np.zeros(n)
    seg = max(3.0, seconds / 4)
    # pad chords, overlapping crossfades
    t0 = 0.0; i = 0
    while t0 < seconds:
        notes = chord(root, prog[i % 4])
        dur = min(seg + 2.5, seconds - t0)
        m = int(dur * SR); s0 = int(t0 * SR)
        e = env(m, 2.2, min(2.5, dur * 0.45))
        for j, note in enumerate(notes):
            v = pad_voice(hz(note), m, rng) * e * 0.06
            pan = 0.35 + 0.3 * (j / 3)
            L[s0:s0 + m] += v * (1 - pan); R[s0:s0 + m] += v * pan
        t0 += seg; i += 1
    # low drone
    t = np.arange(n) / SR
    drone = np.sin(2 * math.pi * hz(root - 12) * t) * 0.05 * env(n, 3, 3)
    L += drone; R += drone
    # sparse soft bells from the scale
    bt = 1.5
    while bt < seconds - 2:
        note = root + 24 + MAJOR[int(rng.integers(7))]
        m = int(2.5 * SR); s0 = int(bt * SR)
        tt = np.arange(m) / SR
        bell = (np.sin(2 * math.pi * hz(note) * tt) + 0.3 * np.sin(2 * math.pi * hz(note) * 2.01 * tt)) \
            * np.exp(-tt * 1.8) * 0.045
        bell[: int(0.01 * SR)] *= np.linspace(0, 1, int(0.01 * SR))
        end = min(n, s0 + m); bell = bell[: end - s0]
        pan = rng.uniform(0.2, 0.8)
        L[s0:end] += bell * (1 - pan); R[s0:end] += bell * pan
        bt += rng.uniform(2.2, 4.0)
    L, R = reverb(L), reverb(R)
    # simple low-pass smoothing for warmth
    k = np.ones(6) / 6
    L, R = np.convolve(L, k, "same"), np.convolve(R, k, "same")
    fade = env(n, 1.5, 2.0); L *= fade; R *= fade
    peak = max(np.abs(L).max(), np.abs(R).max(), 1e-9)
    L, R = L / peak * 0.5, R / peak * 0.5
    data = (np.stack([L, R], 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(data.tobytes())
    return path

if __name__ == "__main__":
    make_music(float(sys.argv[1]) if len(sys.argv) > 1 else 15, sys.argv[2] if len(sys.argv) > 2 else "demo",
               sys.argv[3] if len(sys.argv) > 3 else "/tmp/music.wav")
