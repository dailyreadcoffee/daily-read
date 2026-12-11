#!/usr/bin/env python3
"""Make a 17-second vertical Reel (reading, then a follow / link-in-bio end card) (1080x1920, MP4) for a day's reading.

Usage: python3 tools/make_reel.py [YYYY-MM-DD]   (default: newest reading)

Writes posts/YYYY-MM-DD.mp4 and adds "reel" to posts/latest.json when that
file is for the same date. Needs ffmpeg on PATH. Includes original uplifting music from make_music.py.
"""
import json, math, os, subprocess, sys
from datetime import date
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_music import make_music  # noqa: E402
from make_post import font, wrap, excerpt, ROOT, INK, SOFT, SUN, SEA  # noqa: E402

W, H, FPS, SECS = 1080, 1920, 24, 17
X, TW = 96, W - 96 - 170  # keep clear of Instagram's right-side buttons

def ease(t):  # 0..1 smooth
    t = max(0.0, min(1.0, t)); return t * t * (3 - 2 * t)

def sky():
    img = Image.new("RGB", (W, H)); d = ImageDraw.Draw(img)
    top, bot = (22, 34, 48), (58, 51, 64)
    for y in range(H):
        t = min(1, y / (H * 0.8))
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    return img.convert("RGBA")

def sun_layer():
    s = 900; img = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.ellipse([s/2 - 330, s/2 - 330, s/2 + 330, s/2 + 330], fill=(244, 162, 89, 95))
    img = img.filter(ImageFilter.GaussianBlur(100)); d = ImageDraw.Draw(img)
    d.ellipse([s/2 - 95, s/2 - 95, s/2 + 95, s/2 + 95], fill=SUN + (255,))
    return img

def hills():
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    def hill(pts, c): d.polygon(pts + [(W, H), (0, H)], fill=c)
    hill([(x, 1600 - 55 * math.sin(x / 210) - 22 * math.sin(x / 90 + 1)) for x in range(0, W + 1, 8)], (45, 74, 76, 255))
    hill([(x, 1700 - 32 * math.sin(x / 260 + 2)) for x in range(0, W + 1, 8)], (34, 57, 59, 255))
    hill([(x, 1800 - 16 * math.sin(x / 300 + 4)) for x in range(0, W + 1, 8)], (18, 26, 28, 255))
    return img

def text_layer(draw_fn):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); draw_fn(ImageDraw.Draw(img)); return img

def faded(layer, a, dy=0):
    if a <= 0: return None
    out = layer if a >= 1 else layer.copy()
    if a < 1:
        al = out.getchannel("A").point(lambda v: int(v * a)); out.putalpha(al)
    if dy:
        moved = Image.new("RGBA", (W, H), (0, 0, 0, 0)); moved.paste(out, (0, int(dy))); out = moved
    return out

def build(entry):
    y_, m_, d_ = map(int, entry["date"].split("-"))
    label = "dailyreadcoffee.com  ·  " + date(y_, m_, d_).strftime("%A, %B %-d")
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    tf, bf, pf = font("Literata.ttf", 92, 620), font("Literata.ttf", 50, 420, 30), font("Inter.ttf", 36, 450)
    tlines = wrap(probe, entry["title"], tf, TW)[:3]
    y = 360  # below Instagram's top bar
    lab = text_layer(lambda d: d.text((X, y - 70), label, font=font("Inter.ttf", 34, 500), fill=SOFT))
    def draw_title(d):
        yy = y
        for l in tlines: d.text((X, yy), l, font=tf, fill=INK); yy += 106
    title = text_layer(draw_title)
    yb = y + 106 * len(tlines) + 60
    plines = wrap(probe, entry.get("practice", ""), pf, TW - 64)[:3] if entry.get("practice") else []
    boxh = 84 + 50 * len(plines) if plines else 0
    max_body = max(3, min(12, int((1420 - yb - boxh - 50) // 72)))
    blines = excerpt(entry["body"][0], probe, bf, TW, max_body)
    def draw_body(d):
        yy = yb
        for l in blines: d.text((X, yy), l, font=bf, fill=INK); yy += 72
    body = text_layer(draw_body)
    yp = yb + 72 * len(blines) + 50
    def draw_practice(d):
        if not plines: return
        d.rounded_rectangle([X - 4, yp, X + TW + 4, yp + boxh], radius=28, fill=(31, 50, 48, 235))
        d.text((X + 32, yp + 26), "Try this", font=font("Inter.ttf", 32, 650), fill=SEA)
        yy = yp + 74
        for l in plines: d.text((X + 32, yy), l, font=pf, fill=INK); yy += 50
    practice = text_layer(draw_practice)
    def draw_cta(d):
        cx = lambda txt, f: (W - d.textlength(txt, font=f)) / 2
        f1, f2, f3, f4 = font("Inter.ttf", 38, 500), font("Literata.ttf", 78, 640), font("Inter.ttf", 40, 500), font("Inter.ttf", 42, 650)
        lines = [("A new read every morning", f1, SOFT, 620), ("Follow", f2, INK, 700), ("@dailyreadcoffee", f2, INK, 800),
                 ("Full reading at the link in bio", f3, INK, 960), ("dailyreadcoffee.com", f4, SEA, 1030)]
        for txt, f, col, yy in lines: d.text((cx(txt, f), yy), txt, font=f, fill=col)
    url = text_layer(draw_cta)
    return lab, title, body, practice, url

def render(entry, out):
    base, sun, hl = sky(), sun_layer(), hills()
    lab, title, body, practice, url = build(entry)
    import shutil
    ff = shutil.which("ffmpeg")
    if not ff:
        try:
            import imageio_ffmpeg
        except ImportError:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--break-system-packages", "imageio-ffmpeg"], check=True)
            import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
    wav = out[:-4] + ".wav"
    make_music(SECS, entry["date"], wav)
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(FPS * SECS):
        t = i / FPS
        f = base.copy()
        sy = 1780 - 330 * ease(t / 7)
        f.alpha_composite(sun, (W // 2 + 180 - 450, int(sy - 450)))
        f.alpha_composite(hl)
        out_a = 1 - ease((t - 11.6) / 0.7)          # reading fades out...
        for layer, start, dy in ((lab, 0.6, 0), (title, 1.1, 24), (body, 2.6, 18), (practice, 7.5, 14)):
            a = ease((t - start) / 1.0) * out_a
            fl = faded(layer, a, dy * (1 - ease((t - start) / 1.0)))
            if fl is not None: f.alpha_composite(fl)
        fl = faded(url, ease((t - 12.3) / 0.8), 20 * (1 - ease((t - 12.3) / 0.8)))   # ...then the follow card
        if fl is not None: f.alpha_composite(fl)
        if t > SECS - 0.6:  # soft fade to the last frame's dark for a clean loop
            f = Image.blend(f, Image.new("RGBA", (W, H), (18, 26, 28, 255)), ease((t - (SECS - 0.6)) / 0.6) * 0.5)
        p.stdin.write(f.convert("RGB").tobytes())
    p.stdin.close()
    if p.wait() != 0: raise SystemExit("ffmpeg failed")
    os.remove(wav)

def main():
    data = sorted(json.load(open(os.path.join(ROOT, "readings.json")))["readings"], key=lambda r: r["date"], reverse=True)
    want = sys.argv[1] if len(sys.argv) > 1 else data[0]["date"]
    entry = next(r for r in data if r["date"] == want)
    outdir = os.path.join(ROOT, "posts"); os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, entry["date"] + ".mp4")
    render(entry, out)
    lj = os.path.join(outdir, "latest.json")
    if os.path.exists(lj):
        meta = json.load(open(lj))
        if meta.get("date") == entry["date"]:
            meta["reel"] = "posts/" + entry["date"] + ".mp4"
            json.dump(meta, open(lj, "w"), indent=1)
    print(out)

if __name__ == "__main__":
    main()
