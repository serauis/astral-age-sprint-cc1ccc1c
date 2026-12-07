#!/usr/bin/env python3
"""The Last Star Gardener — one minute of 80s New Age star magic.

Original vertical pilot drawn frame by frame with PIL + numpy and piped to
ffmpeg (H.264 + AAC). Eight shots, seven seconds each: a hooded traveller
plants star-crystals across cosmic landscapes; the last crystal blooms into
dawn. The pad score is synthesised from sine partials. Nothing borrowed.

Run:  python3 render.py   ->   video.mp4 (720x1280, 56 s)
"""
import math
import os
import random
import struct
import subprocess
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 720, 1280
FPS = 20
SHOT_LEN = 7.0
N_SHOTS = 8
DURATION = SHOT_LEN * N_SHOTS
HERE = os.path.dirname(os.path.abspath(__file__))

FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
FONT_SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return tuple(int(lerp(a, b, t)) for a, b in zip(c1, c2))


# ---------------------------------------------------------------- backgrounds
def make_bg(top, mid, bottom, blobs, seed):
    """Airbrush nebula: vertical gradient + soft colour clouds + stars."""
    rng = np.random.default_rng(seed)
    small_w, small_h = 180, 320
    yy = np.linspace(0, 1, small_h)[:, None]
    img = np.zeros((small_h, small_w, 3), dtype=np.float32)
    for ch in range(3):
        upper = top[ch] + (mid[ch] - top[ch]) * np.clip(yy * 2, 0, 1)
        lower = mid[ch] + (bottom[ch] - mid[ch]) * np.clip(yy * 2 - 1, 0, 1)
        img[:, :, ch] = np.where(yy < 0.5, upper, lower)
    xs = np.linspace(0, 1, small_w)[None, :]
    for (bx, by, br, col, strength) in blobs:
        d2 = (xs - bx) ** 2 + ((yy - by) * 1.6) ** 2
        g = np.exp(-d2 / (2 * br * br)) * strength
        for ch in range(3):
            img[:, :, ch] += g * col[ch]
    # wispy diagonal nebula band
    band = np.exp(-((yy - 0.25 - 0.45 * xs) ** 2) / 0.012) * 26
    img[:, :, 0] += band * 0.9
    img[:, :, 1] += band * 0.35
    img[:, :, 2] += band * 1.0
    base = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).resize(
        (W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(6))
    d = ImageDraw.Draw(base, "RGBA")
    r = random.Random(seed)
    for _ in range(340):
        x, y = r.uniform(0, W), r.uniform(0, H * 0.92)
        s = r.choice([1, 1, 1, 2, 2, 3])
        a = r.randint(90, 255)
        tint = r.choice([(255, 255, 255), (255, 240, 200), (190, 240, 255),
                         (255, 200, 240)])
        d.ellipse([x - s, y - s, x + s, y + s], fill=tint + (a,))
        if s == 3:  # sparkle cross on the brightest stars
            d.line([x - 9, y, x + 9, y], fill=tint + (110,), width=1)
            d.line([x, y - 9, x, y + 9], fill=tint + (110,), width=1)
    return base


PALETTES = [
    # top, mid, bottom, blobs[(x,y,r,colour,strength)]
    ((16, 4, 48), (74, 16, 110), (10, 30, 70),
     [(0.25, 0.22, 0.30, (150, 30, 130), 0.75), (0.82, 0.40, 0.26, (0, 110, 130), 0.7),
      (0.55, 0.08, 0.22, (90, 40, 180), 0.8)]),
    ((6, 34, 66), (14, 96, 110), (52, 18, 84),
     [(0.8, 0.18, 0.28, (0, 140, 140), 0.65), (0.15, 0.45, 0.26, (140, 40, 140), 0.6)]),
    ((44, 6, 62), (128, 26, 96), (24, 10, 66),
     [(0.75, 0.25, 0.32, (190, 50, 110), 0.7), (0.2, 0.65, 0.26, (30, 90, 170), 0.65)]),
    ((8, 10, 54), (30, 60, 110), (70, 14, 90),
     [(0.3, 0.2, 0.3, (40, 130, 170), 0.65), (0.85, 0.55, 0.26, (160, 40, 150), 0.65)]),
    ((10, 6, 52), (90, 30, 120), (16, 60, 80),
     [(0.5, 0.3, 0.36, (170, 70, 60), 0.55), (0.12, 0.12, 0.24, (60, 60, 190), 0.7)]),
    ((20, 2, 44), (60, 10, 96), (6, 44, 74),
     [(0.5, 0.42, 0.34, (120, 40, 190), 0.8), (0.88, 0.8, 0.24, (0, 130, 140), 0.6)]),
    ((6, 16, 58), (16, 70, 96), (40, 12, 76),
     [(0.22, 0.18, 0.28, (30, 140, 160), 0.6), (0.8, 0.35, 0.26, (150, 50, 140), 0.6)]),
    ((30, 10, 66), (150, 60, 90), (90, 40, 60),
     [(0.5, 0.55, 0.34, (220, 130, 40), 0.75), (0.15, 0.15, 0.26, (110, 50, 180), 0.7)]),
]
BACKGROUNDS = [make_bg(t, m, b, blobs, seed=100 + i)
               for i, (t, m, b, blobs) in enumerate(PALETTES)]


# ------------------------------------------------------------------- elements
def sigil(d, cx, cy, r, rot, colour, width=4, alpha=230):
    """Glowing rune circle: rings, tick runes, rotating inscribed triangle."""
    c = colour + (alpha,)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=c, width=width)
    r2 = r * 0.86
    d.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], outline=c, width=max(2, width - 2))
    for k in range(24):
        a = rot * 0.3 + k * math.tau / 24
        long_tick = (k % 3 == 0)
        r_in = r * (0.90 if long_tick else 0.94)
        d.line([cx + r_in * math.cos(a), cy + r_in * math.sin(a),
                cx + r * 0.99 * math.cos(a), cy + r * 0.99 * math.sin(a)],
               fill=c, width=3 if long_tick else 2)
    pts = [(cx + r2 * math.cos(rot + k * math.tau / 3 - math.pi / 2),
            cy + r2 * math.sin(rot + k * math.tau / 3 - math.pi / 2)) for k in range(3)]
    d.polygon(pts, outline=c, width=max(2, width - 1))
    for (px, py) in pts:
        d.ellipse([px - 7, py - 7, px + 7, py + 7], fill=c)


def planet(d, cx, cy, r, bands, ring_colour=None, ring_tilt=0.32):
    if ring_colour:
        rw, rh = r * 1.85, r * 1.85 * ring_tilt
        for i, wdt in enumerate((16, 9, 5)):
            d.arc([cx - rw, cy - rh, cx + rw, cy + rh], 180, 360,
                  fill=ring_colour + (200 - i * 45,), width=wdt)
    for i in range(24):  # horizontal airbrush bands clipped to the disc
        t0, t1 = i / 24, (i + 1) / 24
        y0, y1 = cy - r + 2 * r * t0, cy - r + 2 * r * t1
        half = r * math.sqrt(max(0.0, 1 - (2 * t0 - 1) ** 2))
        col = bands[min(len(bands) - 1, int(t0 * len(bands)))]
        d.rectangle([cx - half, y0, cx + half, y1 + 1], fill=col + (255,))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 235, 255, 160), width=2)
    # soft crescent shadow on the right limb
    d.pieslice([cx - r, cy - r, cx + r, cy + r], -46, 46, fill=(10, 6, 40, 58))
    if ring_colour:
        rw, rh = r * 1.85, r * 1.85 * ring_tilt
        for i, wdt in enumerate((16, 9, 5)):
            d.arc([cx - rw, cy - rh, cx + rw, cy + rh], 0, 180,
                  fill=ring_colour + (225 - i * 45,), width=wdt)


def chrome_pyramid(d, cx, base_y, w, h, glow=(120, 240, 255)):
    apex = (cx, base_y - h)
    left, right = (cx - w / 2, base_y), (cx + w / 2, base_y)
    mid = (cx, base_y)
    d.polygon([apex, left, mid], fill=(38, 110, 150, 255))     # teal facet
    d.polygon([apex, mid, right], fill=(150, 52, 130, 255))    # magenta facet
    for t in (0.25, 0.5, 0.75):  # chrome strata
        y = lerp(apex[1], base_y, t)
        lx, rx = lerp(apex[0], left[0], t), lerp(apex[0], right[0], t)
        d.line([lx, y, rx, y], fill=(255, 220, 160, 130), width=2)
    d.line([apex, left], fill=glow + (255,), width=4)
    d.line([apex, right], fill=(255, 190, 230, 255), width=4)
    d.line([apex, mid], fill=(255, 240, 200, 220), width=3)
    d.ellipse([apex[0] - 9, apex[1] - 9, apex[0] + 9, apex[1] + 9],
              fill=(255, 246, 200, 255))


def crystal(d, x, y, h, w, colour, lean=0.0):
    tip = (x + lean * h, y - h)
    pts = [(x - w, y), (x - w * 0.55, y - h * 0.62), tip,
           (x + w * 0.55, y - h * 0.62), (x + w, y)]
    d.polygon(pts, fill=colour + (235,))
    d.polygon([pts[0], pts[1], tip, (x, y)], fill=mix(colour, (255, 255, 255), 0.35) + (235,))
    d.line([tip, (x, y)], fill=(255, 255, 255, 200), width=2)
    d.line([pts[1], tip, pts[3]], fill=(255, 255, 255, 230), width=2)


def crystal_cluster(d, x, y, scale, colour, seed=0):
    r = random.Random(seed)
    for dx, h, lean in [(-46, 120, -0.22), (-18, 190, -0.07), (14, 240, 0.05),
                        (44, 150, 0.2), (66, 90, 0.3)]:
        crystal(d, x + dx * scale, y, h * scale * r.uniform(0.9, 1.1),
                20 * scale, colour, lean)


def traveller(d, cx, ground_y, h, t, flip=1, cloak=(26, 16, 66),
              rim=(255, 90, 200), staff=True):
    """Original hooded star-gardener: flared cloak, shadowed hood, glowing
    eyes, gold sash, staff topped with a planted star-crystal."""
    bob = math.sin(t * math.tau * 0.5) * h * 0.008
    top = ground_y - h + bob
    # magenta rim-light silhouette, offset toward the light
    for dx, col, a in [(h * 0.016 * flip, rim, 200), (0, cloak, 255)]:
        pts = [(cx - h * 0.30 + dx, ground_y), (cx - h * 0.20 + dx, top + h * 0.34),
               (cx - h * 0.13 + dx, top + h * 0.10), (cx + dx, top),
               (cx + h * 0.13 + dx, top + h * 0.10),
               (cx + h * 0.20 + dx, top + h * 0.34), (cx + h * 0.30 + dx, ground_y)]
        d.polygon(pts, fill=col + (a,))
    # cloak fold shading
    for fx in (-0.16, -0.05, 0.07, 0.17):
        d.line([cx + fx * h * 0.6, top + h * 0.36, cx + fx * h, ground_y - 4],
               fill=mix(cloak, (120, 80, 220), 0.45) + (170,), width=max(2, int(h * 0.012)))
    # hood + shadowed face
    hr = h * 0.145
    hy = top + hr * 1.05
    d.ellipse([cx - hr, hy - hr, cx + hr, hy + hr * 1.18], fill=mix(cloak, (70, 40, 140), 0.5) + (255,))
    d.ellipse([cx - hr * 0.68, hy - hr * 0.62, cx + hr * 0.68, hy + hr * 0.95],
              fill=(6, 3, 20, 255))
    eye_y = hy + hr * 0.08
    for ex in (-0.30, 0.30):
        er = max(2.0, h * 0.011)
        d.ellipse([cx + ex * hr - er, eye_y - er, cx + ex * hr + er, eye_y + er],
                  fill=(255, 226, 140, 255))
    # gold sash + clasp crystal
    d.line([cx - h * 0.15, top + h * 0.40, cx + h * 0.15, top + h * 0.52],
           fill=(240, 190, 80, 255), width=max(3, int(h * 0.028)))
    cl = h * 0.035
    cy = top + h * 0.335
    d.polygon([(cx, cy - cl), (cx + cl * 0.7, cy), (cx, cy + cl), (cx - cl * 0.7, cy)],
              fill=(120, 245, 255, 255))
    if staff:
        sx = cx + flip * h * 0.30
        d.line([sx, ground_y, sx + flip * h * 0.03, top + h * 0.16],
               fill=(90, 60, 40, 255), width=max(3, int(h * 0.018)))
        pulse = 0.85 + 0.30 * math.sin(t * math.tau)
        crystal(d, sx + flip * h * 0.03, top + h * 0.17, h * 0.17 * pulse,
                h * 0.045, (110, 235, 255), lean=0.08 * flip)


def particles(d, t, seed, colour=(255, 230, 170), n=46, rise=60):
    r = random.Random(seed)
    for _ in range(n):
        x0, y0 = r.uniform(0, W), r.uniform(0, H)
        speed = r.uniform(0.5, 1.4)
        x = (x0 + math.sin(t * 0.7 + y0) * 14) % W
        y = (y0 - t * rise * speed) % H
        s = r.choice([1.5, 2, 2.5, 3.5])
        a = int(120 + 110 * math.sin(t * 2.2 + x0))
        d.ellipse([x - s, y - s, x + s, y + s], fill=colour + (max(30, a),))


def hills(d, base_y, colour, seed=0, amp=46):
    r = random.Random(seed)
    pts = [(0, H)]
    for i in range(9):
        pts.append((i * W / 8, base_y - r.uniform(0, amp)))
    pts.append((W, H))
    d.polygon(pts, fill=colour + (255,))


def spaced_text(d, cx, y, text, fnt, colour, spacing=10):
    widths = [d.textlength(ch, font=fnt) for ch in text]
    total = sum(widths) + spacing * (len(text) - 1)
    x = cx - total / 2
    for ch, wdt in zip(text, widths):
        d.text((x + 2, y + 2), ch, font=fnt, fill=(10, 2, 30, 200))
        d.text((x, y), ch, font=fnt, fill=colour + (255,))
        x += wdt + spacing


def glow_composite(base, draw_fn, blur=18):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer, "RGBA"))
    base.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur)))
    draw_fn(ImageDraw.Draw(base, "RGBA"))


# ---------------------------------------------------------------------- shots
def shot1(t, gt):
    """Opening grab: traveller before a giant rune ring, ringed planet inside."""
    img = BACKGROUNDS[0].convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    zoom = 1 + 0.05 * t
    glow_composite(img, lambda g: sigil(g, W / 2, 470, 300 * zoom, gt * 0.12,
                                        (255, 200, 90), width=7))
    d = ImageDraw.Draw(img, "RGBA")
    planet(d, W / 2, 470, 128, [(240, 170, 200), (200, 90, 180), (110, 60, 190),
                                (60, 40, 150)], ring_colour=(255, 210, 130))
    hills(d, 1080, (18, 8, 44), seed=1)
    crystal_cluster(d, 92, 1180, 0.9, (90, 220, 240), seed=11)
    crystal_cluster(d, 632, 1196, 1.05, (240, 110, 220), seed=12)
    traveller(d, W / 2, 1252, 470, gt)
    particles(d, gt, seed=21)
    spaced_text(d, W / 2, 66, "ASTRAL AGE", font(FONT_SERIF, 64), (255, 226, 150), 14)
    return img


def shot2(t, gt):
    """Crystal causeway to the chrome pyramid, twin moons."""
    img = BACKGROUNDS[1].convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    planet(d, 128, 210, 62, [(220, 240, 250), (150, 210, 230), (90, 150, 210)])
    planet(d, 596, 150, 40, [(255, 230, 200), (240, 180, 150), (200, 120, 140)])
    glow_composite(img, lambda g: sigil(g, W / 2, 560, 262, gt * 0.08,
                                        (120, 245, 255), width=4, alpha=150))
    d = ImageDraw.Draw(img, "RGBA")
    chrome_pyramid(d, W / 2, 880, 560, 470)
    hills(d, 920, (10, 26, 52), seed=2, amp=30)
    # perspective causeway
    d.polygon([(300, 880), (420, 880), (640, 1280), (80, 1280)], fill=(30, 40, 96, 255))
    for i in range(7):
        tt = i / 6
        y = lerp(892, 1264, tt * tt)
        half = lerp(58, 272, tt * tt)
        d.line([W / 2 - half, y, W / 2 + half, y], fill=(120, 245, 255, 190), width=3)
    d.line([300, 880, 80, 1280], fill=(255, 200, 90, 255), width=5)
    d.line([420, 880, 640, 1280], fill=(255, 200, 90, 255), width=5)
    crystal_cluster(d, 84, 1090, 0.8, (240, 110, 220), seed=13)
    crystal_cluster(d, 648, 1120, 0.9, (90, 220, 240), seed=14)
    x = lerp(250, 400, t)
    traveller(d, x, 1150, 300, gt)
    particles(d, gt, seed=22, colour=(170, 245, 255))
    return img


def shot3(t, gt):
    """Close: the traveller plants a crystal; others orbit, sigil blooms."""
    img = BACKGROUNDS[2].convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    glow_composite(img, lambda g: sigil(g, 500, 420, 196, -gt * 0.15,
                                        (255, 170, 220), width=5))
    d = ImageDraw.Draw(img, "RGBA")
    for k in range(7):  # orbiting crystals
        a = gt * 0.55 + k * math.tau / 7
        ox, oy = 500 + 250 * math.cos(a), 420 + 250 * math.sin(a) * 0.82
        crystal(d, ox, oy + 40, 84, 17, (150, 240, 255) if k % 2 else (255, 160, 230),
                lean=0.15 * math.cos(a))
    hills(d, 1060, (30, 6, 48), seed=3)
    traveller(d, 238, 1246, 620, gt)
    # freshly planted crystal, growing with the shot
    grow = 0.55 + 0.75 * t
    glow_composite(img, lambda g: crystal(g, 520, 1230, 300 * grow, 52 * grow,
                                          (255, 214, 110), lean=0.05), blur=22)
    d = ImageDraw.Draw(img, "RGBA")
    particles(d, gt, seed=23, colour=(255, 200, 235), rise=90)
    return img


def shot4(t, gt):
    """Crystal forest: traveller small among towering magenta/teal shards."""
    img = BACKGROUNDS[3].convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    planet(d, 588, 190, 74, [(200, 170, 250), (140, 100, 220), (80, 60, 180)],
           ring_colour=(150, 240, 255))
    for x, hgt, col, seed in [(70, 760, (70, 190, 230), 31), (170, 560, (220, 90, 210), 32),
                              (560, 640, (220, 90, 210), 33), (662, 840, (70, 190, 230), 34),
                              (268, 420, (120, 120, 240), 35), (462, 460, (120, 220, 200), 36)]:
        sway = math.sin(gt * 0.8 + seed) * 4
        crystal(d, x + sway, 1170, hgt, 44, col, lean=0.05 * math.sin(seed))
    hills(d, 1120, (12, 10, 44), seed=4, amp=26)
    # light beams from crystal tips
    for x, y in [(70, 410), (662, 330), (560, 530)]:
        d.polygon([(x, y), (W / 2 - 60, 1080), (W / 2 + 60, 1080)],
                  fill=(160, 240, 255, 18))
    glow_composite(img, lambda g: g.ellipse([W / 2 - 90, 940, W / 2 + 90, 1120],
                                            fill=(255, 200, 110, 55)), blur=40)
    d = ImageDraw.Draw(img, "RGBA")
    traveller(d, W / 2, 1186, 300, gt)
    crystal(d, W / 2 + 118, 1196, 150 + 40 * t, 26, (255, 214, 110), lean=0.06)
    particles(d, gt, seed=24, rise=110)
    return img


def shot5(t, gt):
    """Ringed giant over the horizon; traveller on a cliff, comet crossing."""
    img = BACKGROUNDS[4].convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    planet(d, W / 2, 430, 252, [(255, 214, 170), (240, 150, 140), (190, 90, 170),
                                (120, 70, 180), (70, 50, 150)],
           ring_colour=(255, 224, 150))
    # comet
    cx = lerp(-80, W + 80, t)
    cy = 190 + 130 * t
    for i in range(14):
        d.line([cx - i * 13, cy - i * 7, cx - (i + 1) * 13, cy - (i + 1) * 7],
               fill=(170, 245, 255, max(0, 220 - i * 16)), width=max(1, 7 - i // 2))
    d.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=(255, 255, 240, 255))
    hills(d, 1010, (24, 10, 52), seed=5, amp=70)
    d.polygon([(430, 1280), (560, 1006), (720, 1030), (720, 1280)], fill=(14, 6, 38, 255))
    crystal_cluster(d, 120, 1210, 0.85, (90, 220, 240), seed=15)
    traveller(d, 592, 1032, 250, gt, flip=-1)
    crystal(d, 492, 1064, 120 + 50 * t, 22, (255, 214, 110), lean=-0.06)
    particles(d, gt, seed=25, colour=(255, 220, 190))
    return img


def shot6(t, gt):
    """The sigil gate: traveller steps through a swirling rune portal."""
    img = BACKGROUNDS[5].convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    cx, cy = W / 2, 560
    for k in range(5):  # portal swirl rings
        r = 300 - k * 46
        start = math.degrees(gt * (0.5 + k * 0.22)) + k * 70
        col = [(255, 200, 90), (255, 110, 210), (120, 245, 255),
               (170, 140, 255), (255, 240, 200)][k]
        d.arc([cx - r, cy - r, cx + r, cy + r], start, start + 250,
              fill=col + (235,), width=13 - k)
    glow_composite(img, lambda g: sigil(g, cx, cy, 322, gt * 0.1,
                                        (255, 220, 140), width=6))
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([cx - 86, cy - 86, cx + 86, cy + 86], fill=(255, 246, 220, 235))
    d.ellipse([cx - 52, cy - 52, cx + 52, cy + 52], fill=(255, 255, 255, 255))
    hills(d, 1086, (12, 6, 40), seed=6)
    crystal_cluster(d, 80, 1200, 1.0, (150, 120, 255), seed=16)
    crystal_cluster(d, 644, 1216, 1.1, (90, 220, 240), seed=17)
    scale = lerp(0.72, 1.0, t)
    traveller(d, cx, 1248, 430 * scale, gt)
    particles(d, gt, seed=26, rise=150)
    return img


def shot7(t, gt):
    """Cosmic ocean: boat under an inverted chrome pyramid, mirrored stars."""
    img = BACKGROUNDS[6].convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    planet(d, 140, 196, 66, [(230, 245, 255), (170, 220, 240), (110, 170, 220)])
    glow_composite(img, lambda g: sigil(g, 540, 300, 128, gt * 0.12,
                                        (255, 200, 90), width=4, alpha=190))
    d = ImageDraw.Draw(img, "RGBA")
    # inverted floating pyramid
    apex_y, base_y = 700, 470
    d.polygon([(W / 2, apex_y), (W / 2 - 230, base_y), (W / 2, base_y)],
              fill=(150, 52, 130, 255))
    d.polygon([(W / 2, apex_y), (W / 2, base_y), (W / 2 + 230, base_y)],
              fill=(38, 110, 150, 255))
    d.line([(W / 2 - 230, base_y), (W / 2, apex_y), (W / 2 + 230, base_y)],
           fill=(255, 220, 160, 255), width=4)
    crystal(d, W / 2, base_y - 6, 130, 30, (255, 214, 110))
    # ocean
    d.rectangle([0, 880, W, H], fill=(8, 34, 74, 235))
    r = random.Random(41)
    for i in range(90):
        y = 896 + (i / 90) * 360 + r.uniform(-4, 4)
        x = r.uniform(0, W)
        ln = r.uniform(18, 90) * (0.4 + (y - 880) / 400)
        col = r.choice([(120, 245, 255), (255, 200, 235), (255, 226, 150)])
        d.line([x - ln / 2, y, x + ln / 2, y], fill=col + (r.randint(60, 170),), width=3)
    # boat + traveller, gentle bob
    bob = math.sin(gt * math.tau * 0.4) * 8
    bx = lerp(300, 430, t)
    by = 1052 + bob
    d.polygon([(bx - 160, by), (bx + 160, by), (bx + 100, by + 64), (bx - 100, by + 64)],
              fill=(96, 44, 130, 255))
    d.line([bx - 160, by, bx + 160, by], fill=(255, 200, 90, 255), width=7)
    d.line([bx - 130, by + 30, bx + 130, by + 30], fill=(120, 245, 255, 200), width=4)
    traveller(d, bx - 30, by + 6, 240, gt)
    crystal(d, bx + 84, by + 4, 120 + 30 * t, 22, (110, 235, 255), lean=0.08)
    particles(d, gt, seed=27, colour=(190, 245, 255))
    return img


def shot8(t, gt):
    """Return: the last crystal blooms into dawn behind the traveller."""
    img = BACKGROUNDS[7].convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    cx, cy = W / 2, 520
    bloom = 0.8 + 0.25 * t
    glow_composite(img, lambda g: g.ellipse(
        [cx - 300 * bloom, cy - 300 * bloom, cx + 300 * bloom, cy + 300 * bloom],
        fill=(255, 190, 90, 150)), blur=60)
    d = ImageDraw.Draw(img, "RGBA")
    for k in range(12):  # dawn rays
        a = k * math.tau / 12 + gt * 0.05
        d.polygon([(cx + 120 * math.cos(a), cy + 120 * math.sin(a)),
                   (cx + 330 * bloom * math.cos(a + 0.05), cy + 330 * bloom * math.sin(a + 0.05)),
                   (cx + 330 * bloom * math.cos(a - 0.05), cy + 330 * bloom * math.sin(a - 0.05))],
                  fill=(255, 214, 130, 90))
    glow_composite(img, lambda g: sigil(g, cx, cy, 262, -gt * 0.08,
                                        (255, 226, 150), width=6))
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([cx - 118, cy - 118, cx + 118, cy + 118], fill=(255, 238, 190, 255))
    crystal(d, cx, cy + 118, 236, 54, (255, 190, 90))
    hills(d, 1040, (36, 14, 52), seed=8)
    crystal_cluster(d, 88, 1186, 0.95, (255, 180, 120), seed=18)
    crystal_cluster(d, 636, 1202, 1.05, (240, 130, 200), seed=19)
    traveller(d, cx, 1256, 500, gt)
    particles(d, gt, seed=28, rise=80)
    spaced_text(d, W / 2, 1188, "THE LAST STAR GARDENER",
                font(FONT_SANS, 30), (255, 236, 190), 5)
    return img


SHOTS = [shot1, shot2, shot3, shot4, shot5, shot6, shot7, shot8]


# ---------------------------------------------------------------------- audio
def make_audio(path):
    """Original New Age pad: slow chords, sine partials, soft bell arpeggio."""
    sr = 22050
    n = int(sr * DURATION)
    t = np.arange(n) / sr
    audio = np.zeros(n, dtype=np.float64)
    chords = [  # A minor, F, C, G — two bars each, 7 s per shot
        [110.0, 164.81, 220.0, 261.63], [87.31, 130.81, 174.61, 220.0],
        [130.81, 196.0, 261.63, 329.63], [98.0, 146.83, 196.0, 246.94],
        [110.0, 164.81, 220.0, 329.63], [87.31, 130.81, 220.0, 261.63],
        [130.81, 196.0, 246.94, 329.63], [110.0, 164.81, 261.63, 440.0],
    ]
    for i, chord in enumerate(chords):
        start, end = int(i * SHOT_LEN * sr), int((i + 1) * SHOT_LEN * sr)
        seg_t = t[start:end] - i * SHOT_LEN
        env = np.minimum(1, seg_t / 1.6) * np.minimum(1, (SHOT_LEN - seg_t) / 1.6)
        seg = np.zeros(end - start)
        for f in chord:
            seg += 0.16 * np.sin(2 * np.pi * f * seg_t)
            seg += 0.05 * np.sin(2 * np.pi * f * 2 * seg_t + 0.4)
            seg += 0.02 * np.sin(2 * np.pi * f * 3 * seg_t + 1.1)
        seg *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.11 * seg_t)  # slow breathing
        audio[start:end] += seg * env
        for k in range(7):  # bell arpeggio, one note a second
            f = chord[k % len(chord)] * 4
            b0 = start + int(k * sr)
            blen = min(int(1.8 * sr), n - b0)
            bt = np.arange(blen) / sr
            audio[b0:b0 + blen] += (0.07 * np.sin(2 * np.pi * f * bt)
                                    * np.exp(-bt * 2.2))
    audio *= np.minimum(1, t / 2.0) * np.minimum(1, (DURATION - t) / 2.5)
    audio = np.clip(audio / max(1e-9, np.max(np.abs(audio))) * 0.82, -1, 1)
    pcm = (audio * 32767).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


# ----------------------------------------------------------------------- main
def frame_at(gt):
    idx = min(N_SHOTS - 1, int(gt // SHOT_LEN))
    local = (gt - idx * SHOT_LEN) / SHOT_LEN
    img = SHOTS[idx](local, gt)
    fade = 0.45  # crossfade into the next shot
    if idx < N_SHOTS - 1 and gt - idx * SHOT_LEN > SHOT_LEN - fade:
        a = (gt - idx * SHOT_LEN - (SHOT_LEN - fade)) / fade
        nxt = SHOTS[idx + 1](0.0, gt)
        img = Image.blend(img, nxt, a * 0.85)
    return img.convert("RGB")


def main():
    wav = os.path.join(HERE, "score.wav")
    make_audio(wav)
    out = os.path.join(HERE, "video.mp4")
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", wav,
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19",
           "-preset", "medium", "-c:a", "aac", "-b:a", "128k",
           "-shortest", "-movflags", "+faststart", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total = int(DURATION * FPS)
    for i in range(total):
        proc.stdin.write(frame_at(i / FPS).tobytes())
        if i % 140 == 0:
            print(f"frame {i}/{total}", flush=True)
    proc.stdin.close()
    proc.wait()
    os.remove(wav)
    print(out)


if __name__ == "__main__":
    main()
