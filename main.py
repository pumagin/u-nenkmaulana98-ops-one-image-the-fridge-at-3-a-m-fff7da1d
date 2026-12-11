#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

Draws a single 1024x1024 PNG with nothing but the Python standard
library: a tiny software rasterizer (shapes, gradients, glow) plus a
hand-rolled PNG encoder. The scene is rendered at 2x and box-filtered
down, which gives clean anti-aliased edges and byte-identical output
on every run.

The story: someone ate a slice of the cake. At 3 a.m. the milk carton,
wearing a detective's hat, interrogates the cake under the fridge bulb
while the ketchup and the pickle jar watch from the shelf. The cake,
one slice missing and crumbs still on the shelf, has its hands up.
"""

import math
import os
import struct
import zlib

SIZE = 1024          # final image is SIZE x SIZE
SCALE = 2            # render at 2x, then downsample

# ---------------------------------------------------------------- palette
INK = (28, 39, 57)          # cartoon outline / near-black navy
NIGHT_TOP = (7, 11, 22)
NIGHT_BOT = (18, 28, 50)
WALL_BACK_TOP = (196, 212, 232)
WALL_BACK_BOT = (126, 149, 178)
WALL_SIDE = (94, 115, 143)
WALL_SIDE_DARK = (76, 95, 121)
SHELF = (169, 194, 218)
SHELF_EDGE = (235, 244, 252)
BULB = (255, 243, 196)
GLOW = (255, 238, 180)
CLOCK_FACE = (246, 248, 251)
CAKE_FROST = (247, 168, 196)
CAKE_FROST_DARK = (232, 130, 170)
SPONGE = (246, 215, 168)
CREAM = (255, 241, 214)
JAM = (198, 62, 78)
CHERRY = (205, 35, 55)
PLATE = (240, 244, 249)
MILK_BODY = (244, 247, 251)
MILK_BLUE = (58, 111, 216)
MILK_BLUE_DARK = (42, 84, 170)
HAT = (96, 74, 54)
HAT_BAND = (58, 44, 34)
KETCHUP = (216, 58, 46)
KETCHUP_DARK = (178, 42, 34)
JAR_GLASS = (205, 232, 216)
PICKLE = (93, 168, 95)
PICKLE_DARK = (70, 138, 74)
LID_GOLD = (201, 162, 39)
CHEESE = (246, 201, 69)
CHEESE_DARK = (222, 168, 44)
JAM_JAR = (150, 52, 84)
CAN = (70, 150, 190)
CRUMB = (222, 184, 128)
SWEAT = (140, 205, 245)
EVIDENCE = (250, 204, 21)
DRAWER = (148, 170, 196)
DRAWER_DARK = (116, 138, 166)
WHITE = (255, 255, 255)


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    """RGB framebuffer with shape fills in 1024-space coordinates."""

    def __init__(self):
        self.w = SIZE * SCALE
        self.h = SIZE * SCALE
        self.buf = bytearray(self.w * self.h * 3)

    # -- low level ------------------------------------------------------
    def _span(self, y, x0, x1, color):
        """Fill one device-pixel row span [x0, x1)."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w, x1)
        if x1 <= x0:
            return
        row = (y * self.w + x0) * 3
        self.buf[row:row + (x1 - x0) * 3] = bytes(color) * (x1 - x0)

    def _blend_span(self, y, x0, x1, color, alpha):
        if y < 0 or y >= self.h or alpha <= 0:
            return
        x0 = max(0, x0)
        x1 = min(self.w, x1)
        buf = self.buf
        ia = 1.0 - alpha
        r, g, b = color[0] * alpha, color[1] * alpha, color[2] * alpha
        i = (y * self.w + x0) * 3
        end = (y * self.w + x1) * 3
        while i < end:
            buf[i] = int(r + buf[i] * ia)
            buf[i + 1] = int(g + buf[i + 1] * ia)
            buf[i + 2] = int(b + buf[i + 2] * ia)
            i += 3

    def _rows(self, y0, y1):
        return range(int(round(y0 * SCALE)), int(round(y1 * SCALE)))

    # -- shapes (coordinates in 1024 space) -----------------------------
    def rect(self, x0, y0, x1, y1, color):
        for y in self._rows(y0, y1):
            self._span(y, int(round(x0 * SCALE)), int(round(x1 * SCALE)), color)

    def gradient_v(self, x0, y0, x1, y1, top, bottom):
        rows = list(self._rows(y0, y1))
        n = max(1, len(rows) - 1)
        for i, y in enumerate(rows):
            self._span(y, int(round(x0 * SCALE)), int(round(x1 * SCALE)),
                       mix(top, bottom, i / n))

    def round_rect(self, x0, y0, x1, y1, r, color, outline=None, lw=5):
        if outline:
            self.round_rect(x0 - lw, y0 - lw, x1 + lw, y1 + lw, r + lw, outline)
        for y in self._rows(y0, y1):
            cy = (y + 0.5) / SCALE
            inset = 0.0
            if cy < y0 + r:
                d = (y0 + r) - cy
                inset = r - math.sqrt(max(0.0, r * r - d * d))
            elif cy > y1 - r:
                d = cy - (y1 - r)
                inset = r - math.sqrt(max(0.0, r * r - d * d))
            self._span(y, int(round((x0 + inset) * SCALE)),
                       int(round((x1 - inset) * SCALE)), color)

    def ellipse(self, cx, cy, rx, ry, color, outline=None, lw=5):
        if outline:
            self.ellipse(cx, cy, rx + lw, ry + lw, outline)
        for y in self._rows(cy - ry, cy + ry):
            dy = ((y + 0.5) / SCALE - cy) / ry
            if abs(dy) >= 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            self._span(y, int(round((cx - dx) * SCALE)),
                       int(round((cx + dx) * SCALE)), color)

    def circle(self, cx, cy, r, color, outline=None, lw=5):
        self.ellipse(cx, cy, r, r, color, outline, lw)

    def polygon(self, points, color, outline=None, lw=5):
        if outline:
            cx = sum(p[0] for p in points) / len(points)
            cy = sum(p[1] for p in points) / len(points)
            grown = []
            for x, y in points:
                vx, vy = x - cx, y - cy
                d = math.hypot(vx, vy) or 1.0
                grown.append((x + vx / d * lw, y + vy / d * lw))
            self.polygon(grown, outline)
        ys = [p[1] for p in points]
        n = len(points)
        for y in self._rows(min(ys), max(ys)):
            cy = (y + 0.5) / SCALE
            xs = []
            for i in range(n):
                x1, y1 = points[i]
                x2, y2 = points[(i + 1) % n]
                if (y1 <= cy < y2) or (y2 <= cy < y1):
                    xs.append(x1 + (cy - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(y, int(round(xs[i] * SCALE)),
                           int(round(xs[i + 1] * SCALE)), color)

    def blend_polygon(self, points, color, alpha):
        ys = [p[1] for p in points]
        n = len(points)
        for y in self._rows(min(ys), max(ys)):
            cy = (y + 0.5) / SCALE
            xs = []
            for i in range(n):
                x1, y1 = points[i]
                x2, y2 = points[(i + 1) % n]
                if (y1 <= cy < y2) or (y2 <= cy < y1):
                    xs.append(x1 + (cy - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._blend_span(y, int(round(xs[i] * SCALE)),
                                 int(round(xs[i + 1] * SCALE)), color, alpha)

    def thick_line(self, x0, y0, x1, y1, width, color):
        dx, dy = x1 - x0, y1 - y0
        d = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / d * width / 2, dx / d * width / 2
        self.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                      (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color)
        self.circle(x0, y0, width / 2, color)
        self.circle(x1, y1, width / 2, color)

    def polyline(self, points, width, color):
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            self.thick_line(x0, y0, x1, y1, width, color)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color):
        steps = 28
        pts = []
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, width, color)

    def glow(self, cx, cy, r, color, max_alpha):
        """Radial falloff light, blended over what is already drawn."""
        for y in self._rows(cy - r, cy + r):
            dy = (y + 0.5) / SCALE - cy
            if abs(dy) >= r:
                continue
            dx = math.sqrt(r * r - dy * dy)
            x0 = int(round((cx - dx) * SCALE))
            x1 = int(round((cx + dx) * SCALE))
            # blend in slices so alpha follows the radius
            steps = 48
            for s in range(steps):
                xa = x0 + (x1 - x0) * s // steps
                xb = x0 + (x1 - x0) * (s + 1) // steps
                mx = ((xa + xb) / 2) / SCALE - cx
                t = math.hypot(mx, dy) / r
                alpha = max_alpha * max(0.0, 1.0 - t) ** 2
                if alpha > 0.003:
                    self._blend_span(y, xa, xb, color, alpha)

    # -- output ----------------------------------------------------------
    def downsample(self):
        out = bytearray(SIZE * SIZE * 3)
        src, w = self.buf, self.w
        for y in range(SIZE):
            row0 = (2 * y) * w * 3
            row1 = row0 + w * 3
            dst = y * SIZE * 3
            for x in range(SIZE):
                i = row0 + x * 6
                j = row1 + x * 6
                o = dst + x * 3
                out[o] = (src[i] + src[i + 3] + src[j] + src[j + 3]) // 4
                out[o + 1] = (src[i + 1] + src[i + 4] + src[j + 1] + src[j + 4]) // 4
                out[o + 2] = (src[i + 2] + src[i + 5] + src[j + 2] + src[j + 5]) // 4
        return out


def write_png(path, pixels):
    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(1)  # Sub filter: flat illustration compresses well
        row = pixels[y * stride:(y + 1) * stride]
        prev = bytearray(3)
        for i in range(0, stride, 3):
            raw += bytes(((row[i] - prev[0]) & 255,
                          (row[i + 1] - prev[1]) & 255,
                          (row[i + 2] - prev[2]) & 255))
            prev = row[i:i + 3]
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


# ------------------------------------------------------------------- faces
def eye(cv, cx, cy, rx, ry, look_x=0.0, look_y=0.0, lid=0.0):
    """Cartoon eye; lid in [0,1] droops an eyelid from the top."""
    cv.ellipse(cx, cy, rx, ry, WHITE, outline=INK, lw=4)
    px, py = cx + look_x * rx * 0.45, cy + look_y * ry * 0.45
    cv.circle(px, py, min(rx, ry) * 0.42, INK)
    cv.circle(px - rx * 0.14, py - ry * 0.16, min(rx, ry) * 0.15, WHITE)
    if lid > 0:
        # lid: a band of ink across the top of the eye
        top = cy - ry
        bottom = top + 2 * ry * lid
        for y in cv._rows(top, bottom):
            cyy = (y + 0.5) / SCALE
            dy = (cyy - cy) / ry
            if abs(dy) >= 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            cv._span(y, int(round((cx - dx) * SCALE)),
                     int(round((cx + dx) * SCALE)), INK)


def sweat_drop(cv, cx, cy, s):
    cv.circle(cx, cy + s * 0.35, s * 0.62, SWEAT, outline=INK, lw=3)
    cv.polygon([(cx - s * 0.55, cy + s * 0.35), (cx + s * 0.55, cy + s * 0.35),
                (cx, cy - s)], SWEAT)
    cv.circle(cx - s * 0.2, cy + s * 0.3, s * 0.16, WHITE)


# ------------------------------------------------------------------- scene
def draw_fridge(cv):
    cv.gradient_v(0, 0, SIZE, SIZE, NIGHT_TOP, NIGHT_BOT)
    # faint stars / kitchen darkness sparkle outside the fridge
    for x, y, r in [(48, 120, 3), (70, 300, 2), (40, 560, 3), (966, 180, 3),
                    (982, 430, 2), (952, 700, 3), (60, 860, 2), (975, 900, 2)]:
        cv.circle(x, y, r, (120, 140, 180))

    # fridge opening: outer frame, then interior
    cv.round_rect(84, 54, 940, 970, 36, (52, 66, 88), outline=INK, lw=6)
    cv.gradient_v(112, 82, 912, 942, WALL_BACK_TOP, WALL_BACK_BOT)
    # side walls for depth
    cv.polygon([(112, 82), (168, 130), (168, 894), (112, 942)], WALL_SIDE)
    cv.polygon([(912, 82), (856, 130), (856, 894), (912, 942)], WALL_SIDE_DARK)
    cv.polygon([(112, 82), (912, 82), (856, 130), (168, 130)], (150, 170, 198))
    cv.polygon([(112, 942), (168, 894), (856, 894), (912, 942)], (104, 126, 154))

    # bulb fixture + bulb
    cv.rect(486, 82, 538, 104, INK)
    cv.circle(512, 128, 30, BULB, outline=INK, lw=5)
    cv.circle(502, 118, 9, WHITE)

    # shelves (glass slabs with a bright front edge)
    for sy in (402, 668):
        cv.rect(168, sy, 856, sy + 14, SHELF)
        cv.rect(168, sy + 14, 856, sy + 20, (120, 146, 176))
        cv.rect(168, sy, 856, sy + 4, SHELF_EDGE)


def draw_clock(cv):
    cx, cy, r = 772, 208, 54
    cv.circle(cx, cy, r, CLOCK_FACE, outline=INK, lw=6)
    for k in range(12):
        a = k * math.pi / 6
        x0, y0 = cx + (r - 12) * math.sin(a), cy - (r - 12) * math.cos(a)
        x1, y1 = cx + (r - 5) * math.sin(a), cy - (r - 5) * math.cos(a)
        cv.thick_line(x0, y0, x1, y1, 4, INK)
    cv.thick_line(cx, cy, cx + 30, cy, 8, INK)        # hour hand -> 3
    cv.thick_line(cx, cy, cx, cy - 40, 6, INK)        # minute hand -> 12
    cv.circle(cx, cy, 6, JAM, outline=INK, lw=3)


def draw_top_shelf_sleepers(cv):
    """Dim sleepers on the top shelf so the interrogation owns the light."""
    dim = lambda c: mix(c, (70, 86, 112), 0.45)
    # cheese wedge asleep, Zzz drifting up
    cv.polygon([(318, 402), (436, 402), (436, 318)], dim(CHEESE), outline=INK, lw=5)
    cv.circle(402, 372, 13, dim(CHEESE_DARK))
    cv.circle(372, 388, 9, dim(CHEESE_DARK))
    eye(cv, 410, 344, 11, 4, lid=0.85)
    for x, y, s in [(452, 316, 12), (476, 284, 16), (504, 246, 20)]:
        cv.polyline([(x - s, y - s), (x + s, y - s), (x - s, y + s),
                     (x + s, y + s)], 6, (210, 224, 242))
    # jam jar with a nightcap
    cv.round_rect(560, 300, 648, 402, 16, dim(JAM_JAR), outline=INK, lw=5)
    cv.rect(556, 282, 652, 304, dim(LID_GOLD))
    cv.polygon([(604, 282), (660, 250), (648, 282)], dim(MILK_BLUE))
    cv.circle(662, 248, 11, WHITE)
    eye(cv, 588, 344, 10, 4, lid=0.85)
    eye(cv, 620, 344, 10, 4, lid=0.85)
    cv.arc(604, 362, 12, 8, math.pi * 0.15, math.pi * 0.85, 4, INK)
    # soda can tipped on its side
    cv.round_rect(700, 356, 812, 402, 14, dim(CAN), outline=INK, lw=5)
    cv.rect(700, 356, 724, 402, dim((200, 214, 226)))
    cv.rect(748, 356, 776, 402, dim(WHITE))
    cv.circle(712, 379, 7, dim((140, 158, 176)))
    eye(cv, 768, 372, 10, 4, lid=0.85)


def draw_cake(cv):
    """The suspect: pink cake, one slice gone, hands up, sweating."""
    cx, shelf = 512, 668
    # plate
    cv.ellipse(cx, shelf - 6, 168, 26, PLATE, outline=INK, lw=5)
    cv.ellipse(cx, shelf - 12, 128, 18, mix(PLATE, INK, 0.12))
    # body
    cv.round_rect(cx - 128, shelf - 168, cx + 128, shelf - 14, 26,
                  CAKE_FROST, outline=INK, lw=6)
    # frosting drips along the top edge
    for dx, drip in [(-104, 34), (-66, 52), (-26, 30), (14, 56),
                     (54, 34), (92, 48)]:
        cv.circle(cx + dx, shelf - 158, 21, CAKE_FROST)
        cv.round_rect(cx + dx - 13, shelf - 168, cx + dx + 13,
                      shelf - 168 + drip, 12, CAKE_FROST)
    cv.ellipse(cx, shelf - 168, 128, 30, mix(CAKE_FROST, WHITE, 0.25),
               outline=INK, lw=5)
    # the missing slice: a wedge cut into the right side, layers showing
    cut = [(cx + 8, shelf - 164), (cx + 126, shelf - 122),
           (cx + 126, shelf - 36), (cx + 8, shelf - 66)]
    cv.polygon(cut, SPONGE, outline=INK, lw=5)
    cv.polygon([(cx + 8, shelf - 116), (cx + 126, shelf - 90),
                (cx + 126, shelf - 74), (cx + 8, shelf - 98)], JAM)
    cv.polygon([(cx + 8, shelf - 82), (cx + 126, shelf - 62),
                (cx + 126, shelf - 48), (cx + 8, shelf - 70)], CREAM)
    # cherry that survived
    cv.thick_line(cx - 58, shelf - 196, cx - 44, shelf - 222, 6, (90, 60, 40))
    cv.circle(cx - 62, shelf - 188, 24, CHERRY, outline=INK, lw=5)
    cv.circle(cx - 70, shelf - 196, 7, WHITE)
    # arms up in surrender, steep enough not to tangle with the pointing
    cv.thick_line(cx - 118, shelf - 112, cx - 156, shelf - 240, 15, INK)
    cv.thick_line(cx + 110, shelf - 128, cx + 172, shelf - 228, 15, INK)
    cv.circle(cx - 160, shelf - 248, 19, WHITE, outline=INK, lw=5)
    cv.circle(cx + 176, shelf - 236, 19, WHITE, outline=INK, lw=5)
    # guilty face: eyes darting left toward the detective, wavy mouth
    eye(cv, cx - 52, shelf - 104, 27, 31, look_x=-0.9, look_y=0.25)
    eye(cv, cx + 6, shelf - 104, 27, 31, look_x=-0.9, look_y=0.25)
    cv.thick_line(cx - 82, shelf - 146, cx - 30, shelf - 136, 7, INK)
    cv.thick_line(cx - 20, shelf - 136, cx + 30, shelf - 146, 7, INK)
    wave = [(cx - 52 + i * 13, shelf - 52 + (7 if i % 2 else -7))
            for i in range(6)]
    cv.polyline(wave, 6, INK)
    # blush + sweat
    cv.ellipse(cx - 92, shelf - 66, 17, 10, CAKE_FROST_DARK)
    sweat_drop(cv, cx - 118, shelf - 176, 17)
    sweat_drop(cv, cx + 66, shelf - 196, 14)
    # crumbs escaping to the right
    for x, y, r in [(700, 656, 9), (736, 662, 7), (768, 654, 6),
                    (806, 660, 5), (664, 662, 6)]:
        cv.circle(x, y, r, CRUMB, outline=INK, lw=3)


# 5x7 bitmap glyphs, just enough for the milk carton's label
FONT = {
    "M": ("10001", "11011", "10101", "10001", "10001", "10001", "10001"),
    "I": ("11111", "00100", "00100", "00100", "00100", "00100", "11111"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
}


def draw_text(cv, cx, y, text, scale, color):
    width = (len(text) * 6 - 1) * scale
    x = cx - width / 2
    for ch in text:
        for row_i, row in enumerate(FONT[ch]):
            for col_i, bit in enumerate(row):
                if bit == "1":
                    cv.rect(x + col_i * scale, y + row_i * scale,
                            x + (col_i + 1) * scale, y + (row_i + 1) * scale,
                            color)
        x += 6 * scale


def draw_milk_detective(cv):
    """Milk carton in a fedora, pointing the accusation."""
    x0, x1, shelf = 196, 322, 668
    cx = (x0 + x1) // 2
    # shadow
    cv.ellipse(cx, shelf + 4, 78, 13, mix(WALL_BACK_BOT, INK, 0.35))
    # body + blue band
    cv.round_rect(x0, shelf - 212, x1, shelf, 10, MILK_BODY, outline=INK, lw=6)
    cv.rect(x0 + 4, shelf - 96, x1 - 4, shelf - 52, MILK_BLUE)
    draw_text(cv, cx, shelf - 88, "MILK", 4, WHITE)
    # carton roof
    cv.polygon([(x0, shelf - 212), (cx, shelf - 262), (x1, shelf - 212)],
               MILK_BLUE, outline=INK, lw=6)
    cv.thick_line(cx, shelf - 262, cx, shelf - 212, 5, MILK_BLUE_DARK)
    # fedora tilted over the roof
    cv.ellipse(cx - 6, shelf - 252, 96, 20, HAT, outline=INK, lw=5)
    cv.round_rect(cx - 52, shelf - 308, cx + 40, shelf - 252, 16, HAT,
                  outline=INK, lw=5)
    cv.rect(cx - 52, shelf - 272, cx + 40, shelf - 252, HAT_BAND)
    # narrowed accusing eyes, flat mouth
    eye(cv, cx - 30, shelf - 168, 20, 22, look_x=0.9, lid=0.42)
    eye(cv, cx + 30, shelf - 168, 20, 22, look_x=0.9, lid=0.42)
    cv.thick_line(cx - 52, shelf - 198, cx - 12, shelf - 188, 8, INK)
    cv.thick_line(cx + 52, shelf - 198, cx + 12, shelf - 188, 8, INK)
    cv.thick_line(cx - 20, shelf - 122, cx + 22, shelf - 126, 6, INK)
    # pointing arm toward the cake, other hand on hip
    cv.thick_line(x1 - 8, shelf - 138, x1 + 70, shelf - 152, 15, INK)
    cv.circle(x1 + 76, shelf - 154, 17, WHITE, outline=INK, lw=5)
    cv.thick_line(x1 + 84, shelf - 160, x1 + 110, shelf - 168, 9, WHITE)
    cv.thick_line(x0 + 8, shelf - 146, x0 - 34, shelf - 96, 15, INK)
    cv.circle(x0 - 36, shelf - 92, 16, WHITE, outline=INK, lw=5)


def draw_witnesses(cv):
    shelf = 668
    # ketchup bottle, hands over mouth
    cx = 758
    cv.ellipse(cx, shelf + 4, 56, 11, mix(WALL_BACK_BOT, INK, 0.35))
    cv.round_rect(cx - 44, shelf - 150, cx + 44, shelf, 26, KETCHUP,
                  outline=INK, lw=6)
    cv.polygon([(cx - 30, shelf - 148), (cx - 14, shelf - 196),
                (cx + 14, shelf - 196), (cx + 30, shelf - 148)],
               KETCHUP_DARK, outline=INK, lw=5)
    cv.round_rect(cx - 16, shelf - 224, cx + 16, shelf - 194, 6, WHITE,
                  outline=INK, lw=5)
    cv.round_rect(cx - 34, shelf - 104, cx + 34, shelf - 44, 10, CREAM,
                  outline=INK, lw=4)
    cv.circle(cx, shelf - 74, 13, KETCHUP)
    eye(cv, cx - 20, shelf - 128, 15, 18, look_x=-0.8)
    eye(cv, cx + 20, shelf - 128, 15, 18, look_x=-0.8)
    cv.circle(cx - 13, shelf - 40, 14, WHITE, outline=INK, lw=4)
    cv.circle(cx + 13, shelf - 40, 14, WHITE, outline=INK, lw=4)
    # pickle jar peeking, pickles pressed to the glass
    jx = 866
    cv.ellipse(jx, shelf + 4, 48, 10, mix(WALL_BACK_BOT, INK, 0.35))
    cv.round_rect(jx - 46, shelf - 128, jx + 46, shelf, 18, JAR_GLASS,
                  outline=INK, lw=6)
    cv.round_rect(jx - 50, shelf - 150, jx + 50, shelf - 126, 8, LID_GOLD,
                  outline=INK, lw=5)
    for dx, dy, rx, ry in [(-24, -52, 15, 44), (4, -46, 16, 50),
                           (28, -56, 13, 40)]:
        cv.ellipse(jx + dx, shelf + dy, rx, ry, PICKLE, outline=PICKLE_DARK, lw=3)
    eye(cv, jx - 4, shelf - 96, 14, 17, look_x=-0.9)
    eye(cv, jx + 30, shelf - 92, 12, 15, look_x=-0.9)


def draw_evidence(cv):
    shelf = 668
    # the fork, frosting still on it, with an evidence tent marker
    cv.thick_line(356, shelf - 10, 428, shelf - 34, 10, (104, 124, 152))
    for i in range(4):
        cv.thick_line(428 + i * 3, shelf - 34 - i * 6,
                      452 + i * 3, shelf - 52 - i * 6, 7, (104, 124, 152))
    cv.circle(446, shelf - 58, 13, CAKE_FROST)
    cv.circle(460, shelf - 48, 9, CAKE_FROST)
    cv.polygon([(318, shelf), (356, shelf), (337, shelf - 44)], EVIDENCE,
               outline=INK, lw=4)
    cv.thick_line(337, shelf - 34, 337, shelf - 16, 6, INK)
    cv.circle(337, shelf - 9, 4, INK)


def draw_bottom(cv):
    # crisper drawer front below the interrogation shelf
    cv.round_rect(196, 716, 828, 884, 22, DRAWER, outline=INK, lw=6)
    cv.round_rect(196, 716, 828, 764, 22, DRAWER_DARK)
    cv.round_rect(442, 730, 582, 750, 10, mix(DRAWER_DARK, INK, 0.3))
    # vegetable silhouettes behind the frosted drawer
    cv.circle(330, 826, 34, mix(PICKLE, DRAWER, 0.45))
    cv.polygon([(560, 856), (596, 788), (632, 856)],
               mix((232, 126, 52), DRAWER, 0.4))
    cv.circle(706, 832, 28, mix(JAM, DRAWER, 0.45))
    # a lone egg that rolled away from it all
    cv.ellipse(862, 884, 26, 34, CREAM, outline=INK, lw=5)
    eye(cv, 854, 878, 8, 10, look_x=-0.6)
    eye(cv, 874, 878, 8, 10, look_x=-0.6)


def render():
    cv = Canvas()
    draw_fridge(cv)
    draw_clock(cv)
    draw_top_shelf_sleepers(cv)
    # interrogation light: cone from the bulb onto the cake
    cv.blend_polygon([(512, 150), (330, 668), (694, 668)], GLOW, 0.16)
    cv.blend_polygon([(512, 150), (392, 668), (632, 668)], GLOW, 0.14)
    cv.ellipse(512, 664, 210, 30, mix(SHELF, BULB, 0.55))
    draw_bottom(cv)
    draw_witnesses(cv)
    draw_cake(cv)
    # detective last, so his pointing arm reads over the cake's raised arm
    draw_milk_detective(cv)
    draw_evidence(cv)
    cv.glow(512, 128, 300, GLOW, 0.5)
    cv.glow(512, 540, 330, GLOW, 0.18)
    return cv


def output_dir():
    raw = os.environ.get("MAKEFUN_OUTPUT_DIR")
    if not raw:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
    if os.path.isabs(raw):
        return raw
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), raw)


def main():
    out = output_dir()
    os.makedirs(out, exist_ok=True)
    pixels = render().downsample()
    size = write_png(os.path.join(out, "entry.png"), pixels)
    print(f"entry.png written: {SIZE}x{SIZE}, {size} bytes")


if __name__ == "__main__":
    main()
