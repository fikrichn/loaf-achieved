"""Loaf Achieved: a flour-dusted robot's proudest bake.

Pure-stdlib program: draws a tiny earnest kitchen robot, dusted in flour,
proudly holding up a hilariously lopsided sourdough loaf, and writes the
picture as a deterministic PNG to /output/entry.png.

Rendering: shapes are span-filled on a 2048x2048 canvas (2x supersampling),
box-downscaled to 1024x1024 for anti-aliased edges, then encoded as PNG
with zlib + struct. No randomness without a fixed seed, no timestamps:
two runs produce byte-identical output.
"""

import math
import os
import struct
import zlib

OUT_W = 1024
OUT_H = 1024
SS = 2  # supersampling factor
W = OUT_W * SS
H = OUT_H * SS
OUTPUT_PATH = "/output/entry.png"
MAX_BYTES = 1024 * 1024


def rgb(hex_color):
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


# Palette: warm kitchen, teal robot, golden-brown loaf.
CREAM = rgb("#FFF3DC")
WALL_TOP = rgb("#FFE9C9")
WALL_BOT = rgb("#FFDCAE")
TILE_LINE = rgb("#F3C98F")
SUN = rgb("#FFC94D")
WOOD = rgb("#B9793F")
WOOD_DARK = rgb("#96582A")
WOOD_LIGHT = rgb("#D99A58")
TEAL = rgb("#2FA8A0")
TEAL_DARK = rgb("#1E7A78")
TEAL_DEEP = rgb("#155E63")
METAL = rgb("#F7F1E3")
SCREEN = rgb("#22344A")
EYE_WHITE = rgb("#FFFDF4")
PINK = rgb("#FF9DB0")
RED = rgb("#E4574C")
ORANGE = rgb("#F59A3C")
CRUST = rgb("#C47A35")
CRUST_DARK = rgb("#9A5A24")
CRUST_LIGHT = rgb("#E8AC5E")
SCORE = rgb("#F7DFB4")
FLOUR = rgb("#FFFFFF")
TRAY = rgb("#7E93A8")
TRAY_DARK = rgb("#5B7189")
YELLOW = rgb("#FFD94D")
BROWN_OUT = rgb("#6B4423")


class Canvas:
    """RGB canvas in supersampled pixels; coordinates given in output px."""

    def __init__(self):
        self.px = bytearray(W * H * 3)

    def _span(self, y, x0, x1, color, alpha=1.0):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        base = (y * W + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 1.0:
            self.px[base:base + n * 3] = bytes(color) * n
        else:
            inv = 1.0 - alpha
            r, g, b = color
            px = self.px
            for i in range(base, base + n * 3, 3):
                px[i] = int(r * alpha + px[i] * inv)
                px[i + 1] = int(g * alpha + px[i + 1] * inv)
                px[i + 2] = int(b * alpha + px[i + 2] * inv)

    def gradient(self, top, bottom, y0=0, y1=OUT_H):
        for oy in range(y0, y1):
            t = (oy - y0) / max(1, (y1 - y0 - 1))
            color = tuple(int(top[i] + (bottom[i] - top[i]) * t)
                          for i in range(3))
            for sy in range(SS):
                self._span(oy * SS + sy, 0, W - 1, color)

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for y in range(int(y0 * SS), int(y1 * SS)):
            self._span(y, int(x0 * SS), int(x1 * SS) - 1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, tilt_deg=0.0):
        """Filled ellipse, optionally tilted (degrees, clockwise)."""
        th = math.radians(tilt_deg)
        cos_t, sin_t = math.cos(th), math.sin(th)
        # Half-extents of the tilted ellipse's bounding box.
        ex = math.sqrt((rx * cos_t) ** 2 + (ry * sin_t) ** 2)
        ey = math.sqrt((rx * sin_t) ** 2 + (ry * cos_t) ** 2)
        y_lo = int((cy - ey) * SS)
        y_hi = int((cy + ey) * SS)
        a2, b2 = rx * rx, ry * ry
        for sy in range(y_lo, y_hi + 1):
            dy = (sy + 0.5) / SS - cy
            # Solve ((dx cos + dy sin)/rx)^2 + ((-dx sin + dy cos)/ry)^2 = 1
            qa = cos_t * cos_t / a2 + sin_t * sin_t / b2
            qb = 2.0 * dy * sin_t * cos_t * (1.0 / a2 - 1.0 / b2)
            qc = dy * dy * (sin_t * sin_t / a2 + cos_t * cos_t / b2) - 1.0
            disc = qb * qb - 4.0 * qa * qc
            if disc < 0:
                continue
            root = math.sqrt(disc)
            dx0 = (-qb - root) / (2.0 * qa)
            dx1 = (-qb + root) / (2.0 * qa)
            self._span(sy, int((cx + dx0) * SS), int((cx + dx1) * SS),
                       color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def rounded_rect(self, x0, y0, x1, y1, radius, color, alpha=1.0):
        r = min(radius, (x1 - x0) / 2.0, (y1 - y0) / 2.0)
        for sy in range(int(y0 * SS), int(y1 * SS)):
            oy = (sy + 0.5) / SS
            if oy < y0 + r:
                dy = (y0 + r) - oy
            elif oy > y1 - r:
                dy = oy - (y1 - r)
            else:
                dy = 0.0
            inset = r - math.sqrt(max(0.0, r * r - dy * dy)) if dy else 0.0
            self._span(sy, int((x0 + inset) * SS),
                       int((x1 - inset) * SS) - 1, color, alpha)

    def polygon(self, points, color, alpha=1.0):
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        for sy in range(int(min(ys)), int(max(ys)) + 1):
            yc = sy + 0.5
            nodes = []
            for i in range(len(pts)):
                x_a, y_a = pts[i]
                x_b, y_b = pts[(i + 1) % len(pts)]
                if (y_a <= yc < y_b) or (y_b <= yc < y_a):
                    nodes.append(x_a + (yc - y_a) * (x_b - x_a) / (y_b - y_a))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(sy, int(nodes[i]), int(nodes[i + 1]), color, alpha)

    def thick_line(self, x0, y0, x1, y1, width, color, alpha=1.0):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / max(2.0, width / 3.0)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        width / 2.0, color, alpha)

    def polyline(self, points, width, color, alpha=1.0):
        for i in range(len(points) - 1):
            self.thick_line(points[i][0], points[i][1],
                            points[i + 1][0], points[i + 1][1],
                            width, color, alpha)

    def arc(self, cx, cy, rx, ry, start_deg, end_deg, width, color,
            alpha=1.0):
        steps = max(8, int(abs(end_deg - start_deg) / 4))
        prev = None
        for i in range(steps + 1):
            a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.thick_line(prev[0], prev[1], p[0], p[1], width,
                                color, alpha)
            prev = p

    def heart(self, cx, cy, size, color, alpha=1.0):
        self.circle(cx - size * 0.42, cy - size * 0.18, size * 0.46,
                    color, alpha)
        self.circle(cx + size * 0.42, cy - size * 0.18, size * 0.46,
                    color, alpha)
        self.polygon([(cx - size * 0.82, cy - size * 0.05),
                      (cx + size * 0.82, cy - size * 0.05),
                      (cx, cy + size * 0.95)], color, alpha)

    def sparkle(self, cx, cy, size, color, alpha=1.0):
        pts = []
        for i in range(8):
            a = math.pi / 2 + i * math.pi / 4
            r = size if i % 2 == 0 else size * 0.28
            pts.append((cx + r * math.cos(a), cy - r * math.sin(a)))
        self.polygon(pts, color, alpha)

    def downscale(self):
        """Box-average the supersampled canvas to output resolution."""
        out = bytearray(OUT_W * OUT_H * 3)
        px = self.px
        row = W * 3
        for oy in range(OUT_H):
            src = oy * SS * row
            dst = oy * OUT_W * 3
            for ox in range(OUT_W):
                i = src + ox * SS * 3
                j = dst + ox * 3
                out[j] = (px[i] + px[i + 3] + px[i + row] +
                          px[i + row + 3]) >> 2
                out[j + 1] = (px[i + 1] + px[i + 4] + px[i + row + 1] +
                              px[i + row + 4]) >> 2
                out[j + 2] = (px[i + 2] + px[i + 5] + px[i + row + 2] +
                              px[i + row + 5]) >> 2
        return out


def flour_splat(c, cx, cy, scale, alpha=0.92):
    """A little cluster of white flour blobs."""
    for dx, dy, r in ((0, 0, 26), (-24, 8, 16), (24, 6, 18),
                      (-10, -14, 14), (14, -12, 12), (0, 16, 15)):
        c.circle(cx + dx * scale, cy + dy * scale, r * scale, FLOUR, alpha)


def draw():
    c = Canvas()

    # --- Kitchen backdrop -------------------------------------------------
    c.gradient(WALL_TOP, WALL_BOT)
    for ty in range(120, 820, 116):          # faint wall tiles
        c.rect(0, ty, OUT_W, ty + 5, TILE_LINE, alpha=0.55)
    for tx in range(88, OUT_W, 176):
        c.rect(tx, 0, tx + 5, 820, TILE_LINE, alpha=0.35)

    # Sunny round window, top-left.
    c.circle(138, 148, 104, WOOD_DARK)
    c.circle(138, 148, 90, rgb("#BFE8F2"))
    c.circle(112, 122, 34, SUN)
    c.ellipse(168, 178, 52, 20, FLOUR, alpha=0.9)
    c.ellipse(96, 196, 40, 16, FLOUR, alpha=0.85)
    c.rect(133, 58, 143, 238, WOOD_DARK)
    c.rect(48, 143, 228, 153, WOOD_DARK)

    # Bunting across the top-right corner.
    c.polyline([(700, 26), (820, 66), (1024, 40)], 6, WOOD_DARK)
    for bx, by, col in ((748, 44, RED), (830, 60, TEAL), (912, 56, ORANGE),
                        (986, 46, PINK)):
        c.polygon([(bx - 30, by), (bx + 30, by + 4), (bx, by + 62)], col)

    # Wooden counter the robot stands behind / on.
    c.rect(0, 824, OUT_W, OUT_H, WOOD)
    c.rect(0, 824, OUT_W, 856, WOOD_LIGHT)
    for gy in (892, 948):
        c.rect(0, gy, OUT_W, gy + 6, WOOD_DARK, alpha=0.6)
    c.ellipse(512, 872, 320, 42, WOOD_DARK, alpha=0.35)   # robot shadow

    # Flour sack, bottom-right, with a white flour mound.
    c.rounded_rect(806, 742, 968, 918, 34, rgb("#E8D9B8"))
    c.rounded_rect(806, 742, 968, 918, 34, WOOD_DARK, alpha=0.0)
    c.ellipse(887, 748, 84, 30, FLOUR)
    c.ellipse(887, 734, 48, 26, FLOUR)
    c.heart(887, 838, 34, RED, alpha=0.85)
    flour_splat(c, 820, 918, 0.8, alpha=0.8)

    # Rolling pin, bottom-left.
    c.thick_line(84, 916, 268, 884, 44, WOOD_LIGHT)
    c.thick_line(84, 916, 268, 884, 44, WOOD_DARK, alpha=0.0)
    c.thick_line(52, 924, 92, 914, 22, WOOD_DARK)
    c.thick_line(262, 886, 304, 876, 22, WOOD_DARK)
    flour_splat(c, 176, 928, 0.9, alpha=0.75)

    # --- Arms raised high (behind head/body edges, in front of wall) ------
    for sx, hx in ((372, 318), (652, 706)):
        c.thick_line(sx, 618, hx, 282, 62, TEAL_DEEP)      # outline pass
        c.thick_line(sx, 618, hx, 282, 44, TEAL)
        c.circle(sx, 618, 36, TEAL_DARK)                   # shoulder joint
        c.circle(sx, 618, 15, ORANGE)

    # --- Body -------------------------------------------------------------
    c.rounded_rect(356, 548, 668, 862, 96, TEAL_DEEP)      # outline
    c.rounded_rect(366, 558, 658, 852, 88, TEAL)
    # Feet peeking below the body.
    c.rounded_rect(392, 836, 492, 884, 22, TEAL_DEEP)
    c.rounded_rect(532, 836, 632, 884, 22, TEAL_DEEP)
    # Apron.
    c.rounded_rect(428, 606, 596, 836, 44, rgb("#E9DFC8"))
    c.rounded_rect(438, 616, 586, 826, 38, CREAM)
    c.rect(438, 616, 586, 640, PINK, alpha=0.55)           # apron trim
    c.rounded_rect(472, 742, 552, 812, 16, rgb("#F3E3C2"))  # pocket
    c.heart(512, 688, 30, RED)
    # Neckerchief.
    c.polygon([(452, 566), (572, 566), (512, 642)], RED)
    c.circle(512, 574, 17, rgb("#C73E35"))
    # Body buttons / vents.
    for bx in (398, 626):
        c.circle(bx, 668, 11, ORANGE)
        c.circle(bx, 716, 11, YELLOW)

    # --- Head -------------------------------------------------------------
    c.circle(344, 470, 40, TEAL_DEEP)                      # ear knobs
    c.circle(680, 470, 40, TEAL_DEEP)
    c.circle(344, 470, 26, ORANGE)
    c.circle(680, 470, 26, ORANGE)
    c.circle(344, 470, 11, TEAL_DEEP)
    c.circle(680, 470, 11, TEAL_DEEP)
    c.rounded_rect(342, 312, 682, 592, 104, TEAL_DEEP)     # outline
    c.rounded_rect(352, 322, 672, 582, 96, METAL)
    # Tiny tilted chef hat on the top-left of the head.
    for hx, hy, hr in ((404, 318, 44), (452, 296, 52), (498, 314, 42)):
        c.circle(hx, hy, hr, rgb("#E9DFC8"))
        c.circle(hx - 4, hy - 5, hr - 7, FLOUR)
    c.polygon([(372, 338), (528, 322), (522, 366), (378, 380)], FLOUR)
    c.polygon([(372, 338), (528, 322), (526, 344), (374, 358)],
              rgb("#E9DFC8"))
    # Face screen.
    c.rounded_rect(392, 372, 632, 552, 72, SCREEN)
    c.ellipse(452, 404, 66, 26, FLOUR, alpha=0.14)        # screen gloss
    # Big eyes looking UP at the loaf, full of pride.
    for ex in (462, 562):
        c.ellipse(ex, 448, 37, 46, EYE_WHITE)
        c.circle(ex, 428, 19, SCREEN)                      # pupil, raised
        c.circle(ex - 7, 420, 7, FLOUR)                    # highlight
        c.circle(ex + 8, 438, 4, FLOUR)
    # Raised happy brows.
    c.arc(462, 398, 34, 20, 200, 340, 9, FLOUR)
    c.arc(562, 398, 34, 20, 200, 340, 9, FLOUR)
    # Rosy cheeks and a small open proud smile.
    c.ellipse(428, 502, 26, 15, PINK, alpha=0.85)
    c.ellipse(596, 502, 26, 15, PINK, alpha=0.85)
    c.ellipse(512, 508, 27, 21, rgb("#7A3327"))
    c.ellipse(512, 518, 17, 10, PINK)
    c.rect(488, 488, 536, 500, SCREEN)                     # flatten smile top

    # Flour dusted all over the robot.
    flour_splat(c, 622, 348, 0.85)
    flour_splat(c, 386, 560, 0.7)
    flour_splat(c, 640, 790, 0.9)
    flour_splat(c, 404, 792, 0.75)
    flour_splat(c, 566, 650, 0.55, alpha=0.8)
    flour_splat(c, 330, 430, 0.6, alpha=0.85)
    flour_splat(c, 700, 470, 0.6, alpha=0.85)

    # --- Tray held overhead, mitten hands gripping its underside ----------
    c.polygon([(238, 252), (786, 252), (730, 292), (294, 292)], TRAY_DARK)
    c.ellipse(512, 252, 274, 30, TRAY)
    c.ellipse(512, 246, 252, 24, rgb("#9DB4C8"))
    for hx in (318, 706):
        c.circle(hx, 282, 34, TEAL_DEEP)
        c.circle(hx, 282, 25, METAL)
        flour_splat(c, hx, 272, 0.45, alpha=0.9)

    # --- The lopsided loaf: one huge bulge, one droopy side ---------------
    tilt = -7.0
    # Crust outline pass (slightly larger, darker).
    c.ellipse(512, 168, 272, 102, CRUST_DARK, tilt_deg=tilt)
    c.ellipse(382, 132, 158, 104, CRUST_DARK, tilt_deg=tilt)
    c.ellipse(664, 188, 132, 76, CRUST_DARK, tilt_deg=tilt)
    # Main crust.
    c.ellipse(512, 162, 262, 94, CRUST, tilt_deg=tilt)
    c.ellipse(382, 126, 148, 96, CRUST, tilt_deg=tilt)     # the big bulge
    c.ellipse(664, 182, 122, 68, CRUST, tilt_deg=tilt)     # droopy side
    # Golden top light.
    c.ellipse(452, 112, 196, 62, CRUST_LIGHT, alpha=0.85, tilt_deg=tilt)
    c.ellipse(368, 92, 104, 52, CRUST_LIGHT, alpha=0.8, tilt_deg=tilt)
    # Scoring slashes across the top.
    for sx, sy in ((330, 104), (448, 84), (566, 96), (668, 132)):
        c.polyline([(sx - 44, sy + 16), (sx - 8, sy - 8), (sx + 40, sy - 14)],
                   17, SCORE)
        c.polyline([(sx - 44, sy + 16), (sx - 8, sy - 8), (sx + 40, sy - 14)],
                   7, rgb("#FFF6DE"))
    # Flour dusting on the crust.
    flour_splat(c, 300, 168, 0.8, alpha=0.75)
    flour_splat(c, 724, 196, 0.65, alpha=0.7)
    flour_splat(c, 512, 196, 0.7, alpha=0.55)

    # Proud little hearts floating around the fresh loaf.
    c.heart(196, 300, 30, PINK)
    c.heart(836, 322, 26, RED, alpha=0.9)
    c.heart(868, 238, 18, PINK)
    c.sparkle(212, 196, 34, YELLOW)
    c.sparkle(824, 150, 40, YELLOW)
    c.sparkle(884, 452, 28, YELLOW)
    c.sparkle(140, 470, 26, YELLOW)
    c.sparkle(512, 40, 24, YELLOW)

    # Deterministic flour motes floating in the air (fixed-seed LCG).
    seed = 20261217
    for _ in range(90):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        mx = 40 + seed % 944
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        my = 40 + seed % 760
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        mr = 3 + seed % 6
        c.circle(mx, my, mr, FLOUR, alpha=0.55)

    return c


def encode_png(rgb_bytes, width, height):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # filter: none
        raw += rgb_bytes[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    canvas = draw()
    png = encode_png(canvas.downscale(), OUT_W, OUT_H)
    if len(png) > MAX_BYTES:
        raise ValueError(f"PNG is {len(png)} bytes, over the 1 MiB gate")
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "wb") as fh:
        fh.write(png)
    with open(OUTPUT_PATH, "rb") as fh:
        written = fh.read()
    if written != png:
        raise ValueError("read-back mismatch: file on disk differs")
    if written[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("output is not a PNG")
    ihdr_w, ihdr_h = struct.unpack(">II", written[16:24])
    if (ihdr_w, ihdr_h) != (OUT_W, OUT_H) or ihdr_w > 1024 or ihdr_h > 1024:
        raise ValueError(f"bad dimensions {ihdr_w}x{ihdr_h}")
    print(f"wrote {OUTPUT_PATH}: {OUT_W}x{OUT_H}, {len(png)} bytes")


if __name__ == "__main__":
    main()
