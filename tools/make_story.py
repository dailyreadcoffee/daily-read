#!/usr/bin/env python3
"""Make the daily narrated short-story video (1080x1920 MP4, ~40-60 s).

Usage: python3 tools/make_story.py [YYYY-MM-DD]   (default: newest reading)

Reads the reading's "story" field: {"title": str, "lines": [short sentences]}.
Narrates each line with the Piper voice, shows it as a large caption over an
animated night-to-dawn landscape, and mixes in calm original music.
Writes posts/YYYY-MM-DD-story.mp4 and adds "story" to posts/latest.json.

Voice: downloaded once from the Piper GitHub release into tools/.voice/
(not committed). Needs: pillow, numpy, piper-tts, ffmpeg (auto-fallback).
"""
import json, math, os, shutil, subprocess, sys, tarfile, urllib.request, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from make_post import font, wrap, ROOT, INK, SOFT, SUN, SEA  # noqa: E402
from make_music import make_music, SR as MSR  # noqa: E402

W, H, FPS = 1080, 1920, 24
VOICE_DIR = os.path.join(HERE, ".voice")
VOICE = os.path.join(VOICE_DIR, "en-us-lessac-medium.onnx")
VOICE_URL = "https://github.com/rhasspy/piper/releases/download/v0.0.2/voice-en-us-lessac-medium.tar.gz"
INTRO, GAP, OUTRO = 2.6, 0.55, 5.0

def ffmpeg():
    ff = shutil.which("ffmpeg")
    if ff: return ff
    try: import imageio_ffmpeg
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--break-system-packages", "imageio-ffmpeg"], check=True)
        import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def get_voice():
    if not os.path.exists(VOICE):
        os.makedirs(VOICE_DIR, exist_ok=True)
        tgz = os.path.join(VOICE_DIR, "v.tgz")
        urllib.request.urlretrieve(VOICE_URL, tgz)
        with tarfile.open(tgz) as t:
            for m in t.getmembers():
                if m.name.endswith((".onnx", ".onnx.json")):
                    m.name = os.path.basename(m.name); t.extract(m, VOICE_DIR)
        os.remove(tgz)
    try:
        from piper import PiperVoice
        from piper.config import SynthesisConfig
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--break-system-packages", "piper-tts"], check=True)
        from piper import PiperVoice
        from piper.config import SynthesisConfig
    return PiperVoice.load(VOICE), SynthesisConfig(length_scale=1.15, noise_scale=0.6)

def speak(voice, cfg, text, path):
    with wave.open(path, "wb") as w:
        voice.synthesize_wav(text, w, syn_config=cfg)
    with wave.open(path) as r:
        return r.getnframes() / r.getframerate(), r.getframerate()

def ease(t):
    t = max(0.0, min(1.0, t)); return t * t * (3 - 2 * t)

def lerp(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

class Scene:
    """Night-to-dawn landscape; progress p in 0..1."""
    def __init__(self, seed):
        rng = np.random.default_rng(seed)
        # keep stars out of the title/caption area (y 330-1000) so text stays clean
        ys = np.concatenate([rng.uniform(0, 330, 60), rng.uniform(1000, 1300, 50)])
        self.stars = [(int(rng.uniform(0, W)), int(y), rng.uniform(1.2, 3.2), rng.uniform(0, 6.28)) for y in ys]
        self.hills = []
        for k, (base, amp, per, col) in enumerate(((1560, 60, 230, (45, 74, 76)), (1680, 36, 280, (34, 57, 59)),
                                                    (1800, 18, 320, (18, 26, 28)))):
            img = Image.new("RGBA", (W + 200, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
            pts = [(x, base - amp * math.sin(x / per + k) - amp * 0.4 * math.sin(x / (per * 0.4) + 1)) for x in range(0, W + 201, 8)]
            d.polygon(pts + [(W + 200, H), (0, H)], fill=col + (255,))
            self.hills.append(img)
        g = Image.new("RGBA", (1400, 1400), (0, 0, 0, 0)); gd = ImageDraw.Draw(g)
        gd.ellipse([370, 370, 1030, 1030], fill=(244, 162, 89, 110))
        self.glow = g.filter(ImageFilter.GaussianBlur(110))
        sk = Image.new("L", (1, H))
        for y in range(H): sk.putpixel((0, y), int(255 * min(1, y / (H * 0.8))))
        self.grad = sk.resize((W, H))

    def frame(self, p, t):
        top = lerp((10, 14, 30), (40, 62, 86), p); bot = lerp((30, 28, 48), (226, 150, 110), p)
        img = Image.composite(Image.new("RGB", (W, H), bot), Image.new("RGB", (W, H), top), self.grad).convert("RGBA")
        d = ImageDraw.Draw(img, "RGBA")
        sa = 1 - ease(p / 0.7)
        if sa > 0:
            for x, y, r, ph in self.stars:
                a = int(255 * sa * (0.55 + 0.45 * math.sin(t * 1.3 + ph)))
                d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 250, 235, a))
        sy = 1900 - 520 * ease(p)
        if p > 0.15:
            ga = self.glow.copy(); ga.putalpha(ga.getchannel("A").point(lambda v: int(v * ease((p - 0.15) / 0.5))))
            img.alpha_composite(ga, (W // 2 + 150 - 700, int(sy - 700)))
        d.ellipse([W // 2 + 150 - 92, sy - 92, W // 2 + 150 + 92, sy + 92], fill=SUN + (255,))
        for k, h in enumerate(self.hills):
            off = int((t * (4 + 4 * k)) % 200)
            img.alpha_composite(h.crop((off, 0, off + W, H)))
        return img

def caption_layer(text, size=58):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    f = font("Literata.ttf", size, 480, 36)
    tw = W - 96 - 190
    lines = wrap(d, text, f, tw)
    lh = int(size * 1.38)
    y0 = 760 - (len(lines) * lh) // 2
    pad = 34
    wmax = max(d.textlength(l, font=f) for l in lines)
    d.rounded_rectangle([96 - pad, y0 - pad, 96 + wmax + pad, y0 + len(lines) * lh + pad - 14], radius=30,
                        fill=(12, 18, 24, 150))
    for i, l in enumerate(lines):
        d.text((96, y0 + i * lh), l, font=f, fill=INK)
    return img

def text_card(top, title, bottom):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.text((96, 420), top, font=font("Inter.ttf", 36, 550), fill=SOFT)
    tf = font("Literata.ttf", 92, 620); y = 490
    for l in wrap(d, title, tf, W - 96 - 190)[:3]:
        d.text((96, y), l, font=tf, fill=INK); y += 106
    if bottom:
        bf = font("Inter.ttf", 38, 500)
        for l in wrap(d, bottom, bf, W - 96 - 190):
            y += 14; d.text((96, y + 30), l, font=bf, fill=INK); y += 52
    return img

def faded(layer, a):
    if a <= 0: return None
    if a >= 1: return layer
    out = layer.copy(); out.putalpha(out.getchannel("A").point(lambda v: int(v * a))); return out

def main():
    data = sorted(json.load(open(os.path.join(ROOT, "readings.json")))["readings"], key=lambda r: r["date"], reverse=True)
    want = sys.argv[1] if len(sys.argv) > 1 else data[0]["date"]
    entry = next(r for r in data if r["date"] == want)
    story = entry.get("story")
    if not story or not story.get("lines"): raise SystemExit("reading has no story")
    outdir = os.path.join(ROOT, "posts"); os.makedirs(outdir, exist_ok=True)
    tmp = os.path.join(outdir, ".tmp-" + want); os.makedirs(tmp, exist_ok=True)
    voice, cfg = get_voice()
    # narration timeline
    segs, t = [], INTRO
    for i, line in enumerate(story["lines"]):
        dur, vsr = speak(voice, cfg, line, os.path.join(tmp, f"l{i}.wav"))
        segs.append((t, dur, line)); t += dur + GAP
    total = t + OUTRO
    # mix narration track
    narr = np.zeros(int(total * vsr), np.float32)
    for i, (st, dur, _) in enumerate(segs):
        with wave.open(os.path.join(tmp, f"l{i}.wav")) as r:
            a = np.frombuffer(r.readframes(r.getnframes()), np.int16).astype(np.float32) / 32767
        s0 = int(st * vsr); narr[s0:s0 + len(a)] += a[: len(narr) - s0]
    nwav = os.path.join(tmp, "narr.wav")
    with wave.open(nwav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(vsr)
        w.writeframes((np.clip(narr, -1, 1) * 32767).astype(np.int16).tobytes())
    mwav = make_music(total, want + "-story", os.path.join(tmp, "music.wav"))
    # visuals
    scene = Scene(int(want.replace("-", "")))
    intro = text_card("A short story  ·  Daily Read", story.get("title", entry["title"]), "")
    outro = text_card("Today's reading", entry["title"],
                      "Full reading at the link in bio · dailyreadcoffee.com. Follow @dailyreadcoffee for tomorrow's story.")
    caps = [caption_layer(s[2]) for s in segs]
    ff = ffmpeg()
    out = os.path.join(outdir, want + "-story.mp4")
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", nwav, "-i", mwav,
           "-filter_complex", "[1:a]aresample=44100,volume=1.3[n];[2:a]volume=0.3[m];[n][m]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.7:level=false[a]",
           "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nfr = int(total * FPS)
    for i in range(nfr):
        tt = i / FPS
        f = scene.frame(min(1, tt / (total - 1.5)), tt)
        a = ease(tt / 0.8) * (1 - ease((tt - (INTRO - 0.5)) / 0.5))
        lay = faded(intro, a)
        if lay is not None: f.alpha_composite(lay)
        for (st, dur, _), cap in zip(segs, caps):
            if st - 0.3 <= tt <= st + dur + GAP:
                ca = ease((tt - (st - 0.3)) / 0.35) * (1 - ease((tt - (st + dur + GAP - 0.3)) / 0.3))
                lay = faded(cap, ca)
                if lay is not None: f.alpha_composite(lay)
        oa = ease((tt - (total - OUTRO + 0.2)) / 0.6)
        lay = faded(outro, oa)
        if lay is not None: f.alpha_composite(lay)
        p.stdin.write(f.convert("RGB").tobytes())
    p.stdin.close()
    if p.wait() != 0: raise SystemExit("ffmpeg failed")
    shutil.rmtree(tmp)
    # cover image (title card) for the website's video player
    subprocess.run([ff, "-y", "-loglevel", "error", "-ss", "1.7", "-i", out, "-frames:v", "1", "-vf", "scale=540:-1",
                    "-q:v", "4", os.path.join(outdir, want + "-story.jpg")], check=True)
    lj = os.path.join(outdir, "latest.json")
    if os.path.exists(lj):
        meta = json.load(open(lj))
        if meta.get("date") == want:
            meta["story"] = "posts/" + want + "-story.mp4"
            meta["story_caption"] = story_caption(entry)
            json.dump(meta, open(lj, "w"), indent=1)
    open(os.path.join(outdir, want + "-story.txt"), "w").write(story_caption(entry))
    print(out, f"{total:.1f}s")

def story_caption(entry):
    s = entry["story"]
    return "\n".join([s.get("title", entry["title"]) + " · a short story", "",
                      " ".join(s["lines"]), "",
                      f"Today's reading: \"{entry['title']}\". Read it in full at the link in bio (dailyreadcoffee.com).",
                      "👉 Follow @dailyreadcoffee for a new reading every morning and a short story every evening.",
                      "💛 Share this with someone who'd like it.", "",
                      "#shortstory #storytime #dailyreflection #mentalwellness #gentlereminder #selfcompassion "
                      "#positivevibes #healingjourney #reelsinstagram"])

if __name__ == "__main__":
    main()
