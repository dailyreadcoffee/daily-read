#!/usr/bin/env python3
"""Make the Instagram post for a day's reading.

Usage: python3 tools/make_post.py [YYYY-MM-DD]   (default: newest reading)

Writes posts/YYYY-MM-DD.png (1080x1350), posts/YYYY-MM-DD.txt (caption),
and updates posts/latest.json, which the private ig.html page reads.
"""
import json, os, sys, textwrap
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "tools", "fonts")
W, H = 1080, 1350
INK, SOFT, SUN, SEA = (231, 239, 236), (157, 181, 176), (244, 162, 89), (124, 199, 187)

def font(name, size, wght, opsz=None):
    f = ImageFont.truetype(os.path.join(FONTS, name), size)
    f.set_variation_by_axes([opsz or min(size, 72 if name.startswith("Lit") else 32), wght])
    return f

def wrap(draw, text, f, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=f) <= width: cur = t
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines

def excerpt(text, draw, f, width, max_lines):
    """Whole sentences that fit in max_lines; ellipsis only if one sentence is too long."""
    sents, out = [s.strip() for s in text.replace("? ", "?|").replace(". ", ".|").replace("! ", "!|").split("|")], ""
    for s in sents:
        t = (out + " " + s).strip()
        if len(wrap(draw, t, f, width)) <= max_lines: out = t
        else: break
    if not out:
        lines = wrap(draw, text, f, width)[:max_lines]
        out = " ".join(lines).rstrip(",.;: ") + "…"
    return wrap(draw, out, f, width)

def background():
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    top, bot = (22, 34, 48), (58, 51, 64)
    for y in range(H):
        t = min(1, y / (H * 0.78))
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx, cy = 760, 1150
    gd.ellipse([cx - 300, cy - 300, cx + 300, cy + 300], fill=(244, 162, 89, 90))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    img = Image.alpha_composite(img.convert("RGBA"), glow)
    d = ImageDraw.Draw(img)
    d.ellipse([cx - 70, cy - 70, cx + 70, cy + 70], fill=SUN)
    def hill(pts, color):
        d.polygon(pts + [(W, H), (0, H)], fill=color)
    import math
    hill([(x, 1155 - 40 * math.sin(x / 210) - 18 * math.sin(x / 90 + 1)) for x in range(0, W + 1, 10)], (45, 74, 76))
    hill([(x, 1225 - 26 * math.sin(x / 260 + 2)) for x in range(0, W + 1, 10)], (34, 57, 59))
    hill([(x, 1290 - 14 * math.sin(x / 300 + 4)) for x in range(0, W + 1, 10)], (18, 26, 28))
    return img

def make(entry, outdir):
    img = background()
    d = ImageDraw.Draw(img)
    X, TW = 96, W - 192
    from datetime import date
    y_, m_, dd = map(int, entry["date"].split("-"))
    label = date(y_, m_, dd).strftime("%A, %B %-d")
    d.text((X, 96), "Daily Read  ·  " + label, font=font("Inter.ttf", 30, 500), fill=SOFT)
    tf = font("Literata.ttf", 84, 620)
    y = 160
    for line in wrap(d, entry["title"], tf, TW)[:3]:
        d.text((X, y), line, font=tf, fill=INK); y += 96
    y += 48
    bf = font("Literata.ttf", 38, 400, 24)
    pf = font("Inter.ttf", 31, 450)
    plines = wrap(d, entry["practice"], pf, TW - 64)[:3] if entry.get("practice") else []
    boxh = (76 + 44 * len(plines) + 30) if plines else 0
    limit = 1080  # keep clear of the hills
    max_body = max(3, min(11, int((limit - y - boxh) // 56)))
    for line in excerpt(entry["body"][0], d, bf, TW, max_body):
        d.text((X, y), line, font=bf, fill=INK); y += 56
    if plines:
        y += 30
        d.rounded_rectangle([X - 4, y, X + TW + 4, y + boxh - 30], radius=26, fill=(31, 50, 48))
        d.text((X + 30, y + 24), "Try this", font=font("Inter.ttf", 28, 650), fill=SEA)
        yy = y + 64
        for line in plines:
            d.text((X + 30, yy), line, font=pf, fill=INK); yy += 44
    ff = font("Inter.ttf", 32, 600)
    url = "dailyreadcoffee.com"
    d.text(((W - d.textlength(url, font=ff)) / 2, H - 82), url, font=ff, fill=INK)
    path = os.path.join(outdir, entry["date"] + ".png")
    img.convert("RGB").save(path)
    return path

def caption(entry):
    parts = [entry["title"], ""]
    for para in entry["body"]: parts += [para, ""]
    if entry.get("practice"): parts += ["Try this: " + entry["practice"], ""]
    parts += ["💛 Save this for a harder day, and send it to someone who might need it.",
              "👉 Follow @dailyreadcoffee for a new two-minute read every morning.",
              "📖 Full reading, past days and tonight's short story: link in bio (dailyreadcoffee.com)",
              "",
              "#dailyreflection #mentalwellness #selfcare #mindfulness #mentalhealthawareness #gentlereminder "
              "#selfcompassion #healingjourney #morningmotivation #positivevibes #wellbeing #reelsinstagram"]
    return "\n".join(parts)

def main():
    data = json.load(open(os.path.join(ROOT, "readings.json")))["readings"]
    data.sort(key=lambda r: r["date"], reverse=True)
    want = sys.argv[1] if len(sys.argv) > 1 else data[0]["date"]
    entry = next(r for r in data if r["date"] == want)
    outdir = os.path.join(ROOT, "posts"); os.makedirs(outdir, exist_ok=True)
    png = make(entry, outdir)
    import shutil
    shutil.copy(png, os.path.join(outdir, "latest.png"))  # link-preview image for the site
    cap = caption(entry)
    open(os.path.join(outdir, entry["date"] + ".txt"), "w").write(cap)
    json.dump({"date": entry["date"], "title": entry["title"], "image": "posts/" + entry["date"] + ".png",
               "caption": cap}, open(os.path.join(outdir, "latest.json"), "w"), indent=1)
    print(png)

if __name__ == "__main__":
    main()
