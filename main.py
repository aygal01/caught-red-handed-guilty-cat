#!/usr/bin/env python3
"""Caught Red-Handed: The Guilty Cat.

A tiny deterministic raster painter (stdlib only) that draws one wordless
cartoon: an orange tabby with airplane ears, a crooked halo and a raised
"wasn't me" paw, sitting beside a freshly toppled mug of coffee whose
puddle carries a trail of paw prints straight back to the culprit.

Renders at 2x and box-downsamples to a smooth 1024x1024 PNG written to
/output/entry.png (falling back to ./entry.png when /output is absent).
"""

import math
import os
import struct
import zlib

SIZE = 1024
SS = 2                      # supersampling factor
W = SIZE * SS
H = SIZE * SS

# --- palette -------------------------------------------------------------
INK = (74, 44, 32)          # warm dark-brown outline
WALL_TOP = (253, 238, 205)
WALL_BOT = (247, 214, 160)
FLOOR_TOP = (196, 138, 88)
FLOOR_BOT = (158, 102, 60)
RUG = (176, 72, 62)
RUG_RING = (222, 158, 110)
FUR = (244, 150, 62)
FUR_DARK = (214, 110, 38)
FUR_DEEP = (188, 86, 30)
CREAM = (255, 236, 205)
PINK = (244, 140, 150)
PINK_DEEP = (224, 100, 116)
EYE_WHITE = (255, 252, 244)
PUPIL = (38, 28, 26)
COFFEE = (96, 52, 28)
COFFEE_LIGHT = (140, 84, 44)
COFFEE_DARK = (66, 34, 18)
MUG = (198, 48, 52)
MUG_DARK = (158, 32, 40)
GOLD = (250, 196, 64)
GOLD_DARK = (214, 152, 30)
SWEAT = (120, 196, 238)
STEAM = (255, 250, 238)
SHADOW = (120, 74, 44)


class Canvas:
    """RGB framebuffer with scanline polygon fills (fast, no per-pixel)."""

    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        row = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        self.px[row:row + n * 3] = bytes(color) * n

    def poly(self, pts, color):
        """Even-odd scanline fill; pts are in final-image coordinates."""
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        y_lo = max(0, int(math.floor(min(ys))))
        y_hi = min(self.h - 1, int(math.ceil(max(ys))))
        edges = list(zip(pts, pts[1:] + pts[:1]))
        for y in range(y_lo, y_hi + 1):
            yc = y + 0.5
            hits = []
            for (ax, ay), (bx, by) in edges:
                if (ay <= yc < by) or (by <= yc < ay):
                    t = (yc - ay) / (by - ay)
                    hits.append(ax + t * (bx - ax))
            hits.sort()
            for i in range(0, len(hits) - 1, 2):
                self.span(y, math.ceil(hits[i] - 0.5),
                          math.floor(hits[i + 1] - 0.5), color)

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0, a0=0.0, a1=360.0):
        steps = 72
        cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            ex, ey = rx * math.cos(a), ry * math.sin(a)
            pts.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
        if a1 - a0 < 360.0:
            pts.append((cx, cy))
        self.poly(pts, color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def capsule(self, x0, y0, x1, y1, r, color):
        """Thick round-capped segment, stamped with discs."""
        dist = math.hypot(x1 - x0, y1 - y0)
        n = max(2, int(dist / max(2.0, r * 0.45)))
        for i in range(n + 1):
            t = i / n
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, color)

    def curve(self, p0, p1, p2, r0, r1, color):
        """Quadratic-bezier stroke with tapering radius."""
        n = 42
        for i in range(n + 1):
            t = i / n
            u = 1.0 - t
            x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
            y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
            self.circle(x, y, r0 + (r1 - r0) * t, color)

    def arc(self, cx, cy, rx, ry, a0, a1, r, color, rot=0.0):
        """Elliptical arc stroke."""
        steps = max(8, int(abs(a1 - a0) / 4))
        cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        prev = None
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            ex, ey = rx * math.cos(a), ry * math.sin(a)
            pt = (cx + ex * cr - ey * sr, cy + ex * sr + ey * cr)
            if prev is not None:
                self.capsule(prev[0], prev[1], pt[0], pt[1], r, color)
            prev = pt

    def gradient(self, y0, y1, top, bot):
        for y in range(int(y0 * SS), min(self.h, int(y1 * SS))):
            t = (y / SS - y0) / max(1.0, (y1 - y0))
            col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self.span(y, 0, self.w - 1, col)


def outlined_ellipse(c, cx, cy, rx, ry, fill, rot=0.0, width=7.0):
    c.ellipse(cx, cy, rx + width, ry + width, INK, rot=rot)
    c.ellipse(cx, cy, rx, ry, fill, rot=rot)


def outlined_poly(c, pts, fill, width=7.0):
    """Outline by stroking every edge thickly, then filling inside."""
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        c.capsule(ax, ay, bx, by, width, INK)
    c.poly(pts, fill)


def drop(c, cx, cy, s, color, tilt=0.0):
    """Teardrop (sweat bead / coffee splash) pointing up-ish."""
    cr, sr = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    raw = [(0, -1.35), (0.42, -0.55), (0.78, 0.15), (0.68, 0.72),
           (0.3, 1.08), (-0.3, 1.08), (-0.68, 0.72), (-0.78, 0.15),
           (-0.42, -0.55)]
    pts = [(cx + (x * cr - y * sr) * s, cy + (x * sr + y * cr) * s)
           for x, y in raw]
    outlined_poly(c, pts, color, width=max(3.0, s * 0.16))
    c.circle(cx - 0.25 * s, cy + 0.25 * s, 0.18 * s, EYE_WHITE)


def paw_print(c, cx, cy, s, rot, color):
    cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))

    def place(dx, dy, rx, ry):
        c.ellipse(cx + dx * cr - dy * sr, cy + dx * sr + dy * cr,
                  rx, ry, color, rot=rot)

    place(0, 0.35 * s, 0.62 * s, 0.5 * s)          # main pad
    for dx, dy in ((-0.72, -0.28), (-0.26, -0.62), (0.26, -0.62), (0.72, -0.28)):
        place(dx * s, dy * s, 0.24 * s, 0.32 * s)  # toes


def draw_room(c):
    c.gradient(0, 700, WALL_TOP, WALL_BOT)
    c.gradient(700, SIZE, FLOOR_TOP, FLOOR_BOT)
    # floor boards
    for i, y in enumerate((748, 812, 884, 962)):
        c.capsule(0, y, SIZE, y - 14, 3, (146, 94, 54))
    for x in (140, 420, 700, 930):
        c.capsule(x, 712, x - 46, 1024, 3, (150, 98, 58))
    # baseboard
    c.poly([(0, 676), (1024, 676), (1024, 706), (0, 706)], (255, 244, 220))
    c.capsule(0, 678, 1024, 678, 4, INK)
    c.capsule(0, 704, 1024, 704, 4, INK)
    # crooked picture frame, knocked askew in the commotion
    cx, cy, w, h, rot = 848, 208, 210, 160, 9.0
    cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))

    def rp(dx, dy):
        return (cx + dx * cr - dy * sr, cy + dx * sr + dy * cr)

    outlined_poly(c, [rp(-w/2, -h/2), rp(w/2, -h/2), rp(w/2, h/2), rp(-w/2, h/2)],
                  (120, 78, 46), width=6)
    outlined_poly(c, [rp(-w/2+18, -h/2+18), rp(w/2-18, -h/2+18),
                      rp(w/2-18, h/2-18), rp(-w/2+18, h/2-18)],
                  (168, 214, 232), width=4)
    sun = rp(48, -30)
    c.circle(sun[0], sun[1], 24, GOLD)
    hill = [rp(-w/2+18, h/2-18), rp(-30, 6), rp(28, 34), rp(80, 2),
            rp(w/2-18, 40), rp(w/2-18, h/2-18)]
    c.poly(hill, (110, 176, 104))
    # rug
    c.ellipse(512, 892, 470, 116, RUG)
    c.arc(512, 892, 462, 110, 0, 360, 5, INK)
    c.arc(512, 892, 398, 88, 0, 360, 6, RUG_RING)
    c.arc(512, 892, 316, 64, 0, 360, 5, RUG_RING)


def draw_spill(c):
    # soft contact shadow only under cat and mug, rug still shows
    c.ellipse(400, 952, 300, 46, SHADOW)
    c.ellipse(800, 918, 170, 36, SHADOW)
    # coffee puddle: a round blobby spill spreading from mug toward cat
    puddle = [(640, 862), (700, 838), (786, 832), (862, 844), (916, 876),
              (928, 912), (884, 944), (800, 960), (712, 956), (652, 934),
              (620, 900)]
    outlined_poly(c, puddle, COFFEE, width=6)
    c.ellipse(780, 894, 124, 38, COFFEE_LIGHT)
    c.ellipse(706, 888, 58, 20, COFFEE_DARK)
    c.arc(782, 894, 88, 26, 15, 165, 5, (196, 128, 74))
    c.arc(726, 910, 48, 15, 200, 340, 4, (196, 128, 74))
    c.ellipse(848, 878, 34, 10, (226, 170, 112))
    # splash droplets flung outward
    for (x, y, r) in ((586, 838, 13), (560, 884, 9), (620, 946, 11),
                      (952, 838, 10), (972, 906, 8), (888, 972, 9),
                      (540, 934, 7), (660, 806, 8)):
        c.circle(x, y, r + 3, INK)
        c.circle(x, y, r, COFFEE)
    # the smoking gun: wet paw prints trailing from puddle to culprit,
    # marching across the front of the rug where nobody can miss them
    paw_print(c, 640, 950, 25, -32, COFFEE_DARK)
    paw_print(c, 568, 982, 24, 18, COFFEE_DARK)
    paw_print(c, 498, 956, 23, -22, COFFEE_DARK)


def draw_mug(c):
    """Red mug on its side, mouth facing the cat, handle kicked up."""
    # handle first (behind body): a clear loop kicked up into the air,
    # its hole showing against the wall above the mug's back
    c.arc(812, 706, 54, 62, -125, 95, 18, INK)
    c.arc(812, 706, 54, 62, -125, 95, 11, MUG)
    c.arc(812, 706, 54, 62, -125, -30, 4, (236, 120, 118))
    # body: tapered barrel lying sideways
    body = [(700, 742), (852, 716), (884, 758), (884, 842),
            (852, 880), (700, 862)]
    outlined_poly(c, body, MUG, width=7)
    # cream band + paw emblem (no letters, ever)
    c.poly([(788, 728), (822, 722), (824, 872), (790, 876)], CREAM)
    paw_print(c, 806, 800, 21, 90, MUG_DARK)
    # glossy highlight
    c.capsule(726, 764, 842, 742, 9, (236, 120, 118))
    # open mouth of the mug, coffee still sloshing at the lip
    outlined_ellipse(c, 702, 802, 30, 60, MUG_DARK, width=7)
    c.ellipse(702, 802, 21, 49, COFFEE_DARK)
    c.ellipse(697, 786, 10, 28, COFFEE_LIGHT)
    c.arc(702, 802, 26, 56, 120, 250, 4, (255, 240, 220))
    # drip running from the lip into the puddle
    c.curve((686, 852), (668, 884), (664, 912), 10, 5, COFFEE)
    c.circle(664, 922, 9, COFFEE)
    # base rim at the far end
    c.arc(880, 800, 16, 46, -80, 80, 6, MUG_DARK)
    # fresh steam curling up from mug and puddle
    for (x, y, s) in ((706, 700, 1.0), (792, 756, 0.8), (660, 790, 0.7)):
        c.curve((x, y), (x - 26 * s, y - 52 * s), (x + 8 * s, y - 104 * s),
                7 * s, 3.5 * s, STEAM)
        c.curve((x + 34 * s, y - 6), (x + 58 * s, y - 50 * s),
                (x + 30 * s, y - 96 * s), 6 * s, 3 * s, STEAM)


def draw_cat(c):
    # tail curled around the front, tip thumping guiltily on the rug
    c.curve((238, 856), (150, 940), (330, 968), 34, 26, INK)
    c.curve((238, 856), (150, 940), (330, 968), 26, 19, FUR)
    c.curve((330, 968), (420, 982), (492, 962), 24, 20, INK)
    c.curve((330, 968), (420, 982), (492, 962), 17, 13, FUR)
    for (x, y) in ((206, 922), (268, 952), (356, 968), (438, 970)):
        c.capsule(x, y - 18, x + 10, y + 14, 8, FUR_DEEP)
    # motion ticks at the thumping tail tip
    for (x0, y0, x1, y1) in ((516, 918, 540, 900), (528, 948, 556, 944),
                             (512, 976, 536, 988)):
        c.capsule(x0, y0, x1, y1, 5, INK)

    # sitting body: big pear, haunches, cream belly
    outlined_ellipse(c, 402, 706, 196, 224, FUR, width=8)
    outlined_ellipse(c, 252, 830, 104, 118, FUR, rot=18, width=8)
    outlined_ellipse(c, 548, 836, 100, 112, FUR, rot=-16, width=8)
    c.ellipse(402, 756, 118, 152, CREAM)
    # body stripes, tucked inside the silhouette
    for (x, y, dx) in ((252, 644, -1), (246, 720, -1), (552, 652, 1), (560, 728, 1)):
        c.capsule(x, y, x + 38 * dx, y + 20, 10, FUR_DEEP)
    # grounded front leg + paw, toes gripping the rug
    c.capsule(330, 742, 322, 884, 40, INK)
    c.capsule(330, 742, 322, 884, 32, FUR)
    outlined_ellipse(c, 322, 912, 58, 36, FUR, width=7)
    for dx in (-30, 0, 30):
        c.capsule(322 + dx, 896, 322 + dx, 926, 4, INK)
    # hind paws peeking out at the sides
    outlined_ellipse(c, 208, 928, 64, 34, FUR, rot=8, width=7)
    outlined_ellipse(c, 596, 930, 62, 34, FUR, rot=-8, width=7)
    for dx in (-28, 2, 32):
        c.capsule(208 + dx, 914, 208 + dx, 940, 4, INK)
        c.capsule(596 + dx, 916, 596 + dx, 942, 4, INK)

    # ---- head ----
    # airplane ears: flattened sideways, the universal guilty semaphore
    left_ear = [(268, 268), (96, 330), (120, 420), (252, 436)]
    right_ear = [(540, 268), (712, 330), (688, 420), (556, 436)]
    outlined_poly(c, left_ear, FUR, width=8)
    outlined_poly(c, right_ear, FUR, width=8)
    c.poly([(240, 312), (142, 348), (156, 400), (238, 402)], PINK)
    c.poly([(568, 312), (666, 348), (652, 400), (570, 402)], PINK)
    # cheek fluff
    outlined_poly(c, [(216, 470), (140, 540), (224, 566), (196, 636), (300, 612)],
                  FUR, width=7)
    outlined_poly(c, [(592, 470), (668, 540), (584, 566), (612, 636), (508, 612)],
                  FUR, width=7)
    outlined_ellipse(c, 404, 420, 222, 196, FUR, width=8)
    # muzzle
    c.ellipse(404, 520, 118, 78, CREAM)
    # forehead tabby stripes
    for dx, tilt in ((-64, -14), (0, 0), (64, 14)):
        c.capsule(404 + dx, 252, 404 + dx + tilt, 322, 11, FUR_DEEP)
    for (x, y, dx) in ((214, 420, -1), (222, 478, -1), (594, 420, 1), (586, 478, 1)):
        c.capsule(x, y, x + 46 * dx, y + 18, 9, FUR_DEEP)

    # worried brows, slanted up toward the middle
    c.capsule(262, 322, 352, 296, 10, INK)
    c.capsule(546, 322, 456, 296, 10, INK)

    # huge eyes, pupils slid hard away from the mug: textbook side-eye
    for cx in (318, 490):
        outlined_ellipse(c, cx, 404, 66, 78, EYE_WHITE, width=7)
    for cx in (318, 490):
        px, py = cx - 40, 400
        c.ellipse(px, py, 24, 38, PUPIL)
        c.circle(px - 8, py - 15, 9, EYE_WHITE)
        c.circle(px + 9, py + 14, 5, EYE_WHITE)
    # heavy upper lids pressing down: caught, and knows it
    for cx in (318, 490):
        c.ellipse(cx, 348, 70, 34, FUR_DARK)
        c.arc(cx, 404, 66, 78, 205, 335, 6, INK)

    # nose + tiny wobbly mouth + one sheepish fang
    outlined_poly(c, [(378, 496), (430, 496), (404, 526)], PINK_DEEP, width=5)
    c.curve((404, 526), (404, 544), (404, 552), 5, 5, INK)
    c.curve((404, 552), (378, 570), (350, 556), 5, 5, INK)
    c.curve((404, 552), (430, 570), (458, 556), 5, 5, INK)
    outlined_poly(c, [(430, 560), (452, 556), (440, 592)], EYE_WHITE, width=4)

    # drooping whiskers
    for (x0, y0, x1, y1) in ((300, 512, 176, 492), (296, 540, 182, 552),
                             (300, 566, 204, 606), (508, 512, 632, 492),
                             (512, 540, 626, 552), (508, 566, 604, 606)):
        c.capsule(x0, y0, x1, y1, 4, (255, 250, 240))
    # embarrassed blush
    c.ellipse(252, 512, 40, 20, PINK, rot=-12)
    c.ellipse(556, 512, 40, 20, PINK, rot=12)

    # ---- raised paw: mid-denial, pad to the viewer, coffee on the toes ----
    c.capsule(520, 700, 618, 586, 42, INK)
    c.capsule(520, 700, 618, 586, 34, FUR)
    c.capsule(560, 648, 596, 668, 9, FUR_DEEP)
    outlined_ellipse(c, 646, 548, 62, 70, FUR, rot=14, width=8)
    # toe beans + main pad facing out
    for (x, y) in ((604, 502), (640, 486), (678, 496), (700, 528)):
        outlined_ellipse(c, x, y, 15, 19, PINK, width=4)
    outlined_ellipse(c, 648, 556, 30, 26, PINK_DEEP, width=4)
    # coffee stains on two toes: the evidence is literally on its paw
    c.circle(640, 486, 9, COFFEE)
    c.circle(700, 528, 8, COFFEE)
    c.circle(622, 596, 7, COFFEE)

    # crooked halo: innocence, attempted; angle, unconvincing
    c.arc(404, 196, 108, 30, 0, 360, 17, INK, rot=-13)
    c.arc(404, 196, 108, 30, 0, 360, 10, GOLD, rot=-13)
    c.arc(404, 196, 108, 30, 150, 250, 4, GOLD_DARK, rot=-13)

    # sweat beads flying off
    drop(c, 168, 300, 26, SWEAT, tilt=-24)
    drop(c, 648, 262, 22, SWEAT, tilt=26)
    drop(c, 590, 176, 17, SWEAT, tilt=14)


def render():
    c = Canvas(W, H)
    draw_room(c)
    draw_spill(c)
    draw_mug(c)
    draw_cat(c)
    return c


def downsample(c):
    """Box-downsample the supersampled framebuffer to SIZE x SIZE."""
    out = bytearray(SIZE * SIZE * 3)
    src = c.px
    for y in range(SIZE):
        r0 = (2 * y) * W * 3
        r1 = r0 + W * 3
        o = y * SIZE * 3
        for x in range(SIZE):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            j = o + 3 * x
            out[j] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[j + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
            out[j + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
    return bytes(out)


def png_bytes(rgb, size):
    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    raw = bytearray()
    stride = size * 3
    for y in range(size):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    data = png_bytes(downsample(render()), SIZE)
    out = "/output/entry.png"
    try:
        os.makedirs("/output", exist_ok=True)
        with open(out, "wb") as fh:
            fh.write(data)
    except OSError:
        with open("entry.png", "wb") as fh:
            fh.write(data)


if __name__ == "__main__":
    main()
