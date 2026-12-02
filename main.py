import math
import os
import struct
import zlib

W = 1024
H = 1024


def clamp(v, lo=0, hi=255):
    return lo if v < lo else hi if v > hi else int(round(v))


def mix(a, b, t):
    return tuple(clamp(a[i] + (b[i] - a[i]) * t) for i in range(3))


def shade(c, f):
    return tuple(clamp(v * f) for v in c)


class LCG:
    def __init__(self, seed):
        self.state = seed & 0x7FFFFFFF

    def next(self):
        self.state = (self.state * 1103515245 + 12345) & 0x7FFFFFFF
        return self.state / 0x7FFFFFFF

    def span(self, lo, hi):
        return lo + (hi - lo) * self.next()


class Canvas:
    def __init__(self):
        self.rows = [bytearray(W * 3) for _ in range(H)]

    def px(self, x, y, color, alpha=1.0):
        if 0 <= x < W and 0 <= y < H:
            row = self.rows[y]
            i = x * 3
            if alpha >= 1.0:
                row[i] = color[0]
                row[i + 1] = color[1]
                row[i + 2] = color[2]
            elif alpha > 0:
                row[i] = clamp(row[i] + (color[0] - row[i]) * alpha)
                row[i + 1] = clamp(row[i + 1] + (color[1] - row[i + 1]) * alpha)
                row[i + 2] = clamp(row[i + 2] + (color[2] - row[i + 2]) * alpha)

    def span_fill(self, y, x0, x1, color):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        pat = bytes((color[0], color[1], color[2])) * (x1 - x0 + 1)
        self.rows[y][x0 * 3:(x1 + 1) * 3] = pat

    def vgrad(self, top, bottom):
        for y in range(H):
            self.span_fill(y, 0, W - 1, mix(top, bottom, y / (H - 1)))

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        if rx <= 0 or ry <= 0:
            return
        y0 = int(math.floor(cy - ry))
        y1 = int(math.ceil(cy + ry))
        for y in range(y0, y1 + 1):
            dy = (y - cy) / ry
            if dy < -1 or dy > 1:
                continue
            hw = rx * math.sqrt(max(0.0, 1.0 - dy * dy))
            x0 = int(round(cx - hw))
            x1 = int(round(cx + hw))
            if alpha >= 1.0:
                self.span_fill(y, x0, x1, color)
            else:
                for x in range(x0, x1 + 1):
                    self.px(x, y, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def polygon(self, points, color):
        ys = [p[1] for p in points]
        y0 = int(math.floor(min(ys)))
        y1 = int(math.ceil(max(ys)))
        n = len(points)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, yy1 = points[i]
                x2, yy2 = points[(i + 1) % n]
                if yy1 == yy2:
                    continue
                if (y >= min(yy1, yy2)) and (y < max(yy1, yy2)):
                    xs.append(x1 + (y - yy1) * (x2 - x1) / (yy2 - yy1))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                self.span_fill(y, int(round(xs[j])), int(round(xs[j + 1])), color)

    def thick_line(self, x0, y0, x1, y1, width, color, alpha=1.0):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist * 2))
        r = max(0.6, width / 2.0)
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, color, alpha)

    def bezier(self, p0, p1, p2, width, color, alpha=1.0):
        steps = 42
        prev = p0
        for i in range(1, steps + 1):
            t = i / steps
            x = (1 - t) * (1 - t) * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) * (1 - t) * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            self.thick_line(prev[0], prev[1], x, y, width, color, alpha)
            prev = (x, y)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, alpha=1.0):
        steps = 44
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.thick_line(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p

    def glow(self, cx, cy, r, color, strength=0.3):
        for i in range(10, 0, -1):
            self.circle(cx, cy, r * i / 10.0, color, strength / 10.0)

    def save(self, path):
        raw = bytearray()
        for row in self.rows:
            raw.append(0)
            raw.extend(row)

        def chunk(kind, data):
            body = kind + data
            return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
        with open(path, "wb") as f:
            f.write(png)
        return len(png)


FUR_MAIN = (74, 76, 92)
FUR_LIGHT = (118, 120, 140)
FUR_DARK = (50, 52, 66)
CREAM = (248, 248, 252)
IRIS = (86, 170, 200)


def soft_fur(c, cx, cy, rx, ry, count, seed, length, exclusions):
    rng = LCG(seed)
    placed = 0
    guard = 0
    while placed < count and guard < count * 6:
        guard += 1
        a = rng.span(0, math.tau)
        rr = math.sqrt(rng.next()) * 0.93
        x = cx + math.cos(a) * rr * rx
        y = cy + math.sin(a) * rr * ry
        skip = False
        for (ex, ey, erx, ery) in exclusions:
            if ((x - ex) / erx) ** 2 + ((y - ey) / ery) ** 2 < 1.0:
                skip = True
                break
        if skip:
            continue
        dx = (x - cx) / max(1.0, rx) * 0.30 + rng.span(-0.18, 0.18)
        dy = 1.0
        norm = math.hypot(dx, dy)
        ln = length * rng.span(0.5, 1.05)
        col = FUR_LIGHT if rng.next() < 0.6 else FUR_DARK
        c.thick_line(x, y, x + dx / norm * ln, y + dy / norm * ln, 2.6, col, 0.13)
        placed += 1


def draw_eye(c, cx, cy, s):
    rx = 28 * s
    ry = 37 * s
    c.ellipse(cx, cy, rx + 3 * s, ry + 3 * s, (34, 28, 30))
    c.ellipse(cx, cy, rx, ry, IRIS)
    c.ellipse(cx, cy + ry * 0.28, rx * 0.70, ry * 0.60, shade(IRIS, 1.28))
    c.ellipse(cx + 5 * s, cy - 5 * s, rx * 0.42, ry * 0.78, (14, 13, 16))
    c.circle(cx - rx * 0.28 + 5 * s, cy - ry * 0.40 - 5 * s, 9 * s, (255, 255, 255), 0.97)
    c.circle(cx + rx * 0.30 + 5 * s, cy + ry * 0.30 - 5 * s, 4.4 * s, (255, 255, 255), 0.85)
    c.arc(cx, cy, rx + 2 * s, ry + 2 * s, math.pi * 1.08, math.pi * 1.92, 5 * s, (28, 23, 24), 0.9)
    c.arc(cx, cy + 3 * s, rx, ry, math.pi * 0.12, math.pi * 0.88, 3 * s, (28, 23, 24), 0.35)


def draw_kitten(c, cx, base_y, s):
    head_cx = cx
    head_cy = base_y - 302 * s
    hrx, hry = 160 * s, 134 * s
    # tail curling around the right side, pale tip
    c.bezier((cx + 116 * s, base_y - 62 * s), (cx + 238 * s, base_y - 100 * s), (cx + 208 * s, base_y - 6 * s), 34 * s, FUR_MAIN)
    c.circle(cx + 208 * s, base_y - 8 * s, 17 * s, CREAM)
    c.arc(cx + 196 * s, base_y - 44 * s, 26 * s, 26 * s, -0.4, 1.4, 8 * s, FUR_DARK, 0.45)
    # body
    c.ellipse(cx, base_y - 106 * s, 120 * s, 106 * s, FUR_MAIN)
    c.ellipse(cx, base_y - 92 * s, 76 * s, 80 * s, CREAM)
    soft_fur(c, cx, base_y - 106 * s, 114 * s, 100 * s, int(150 * s), 41, 13 * s,
             [(cx, base_y - 92 * s, 76 * s, 80 * s)])
    # ears
    for side in (-1, 1):
        ex = head_cx + side * 110 * s
        ey = head_cy - 90 * s
        tip = (ex + side * 26 * s, ey - 94 * s)
        c.polygon([(ex - 53 * s, ey + 38 * s), tip, (ex + 57 * s, ey + 30 * s)], FUR_MAIN)
        c.polygon([(ex - 30 * s, ey + 24 * s), (ex + side * 16 * s, ey - 59 * s), (ex + 34 * s, ey + 18 * s)], (246, 168, 172))
    # head
    c.ellipse(head_cx, head_cy + 7 * s, hrx, hry, shade(FUR_MAIN, 0.9))
    c.ellipse(head_cx, head_cy, hrx, hry, FUR_MAIN)
    c.ellipse(head_cx - 52 * s, head_cy - 58 * s, 92 * s, 58 * s, FUR_LIGHT, 0.20)
    c.ellipse(head_cx, head_cy + 68 * s, 90 * s, 60 * s, CREAM)
    soft_fur(c, head_cx, head_cy, hrx * 0.95, hry * 0.95, int(300 * s), 25, 14 * s,
             [(head_cx, head_cy + 68 * s, 94 * s, 64 * s),
              (head_cx - 61 * s, head_cy - 8 * s, 40 * s, 50 * s),
              (head_cx + 61 * s, head_cy - 8 * s, 40 * s, 50 * s)])
    c.arc(head_cx, head_cy, hrx - 4 * s, hry - 4 * s, math.pi * 1.12, math.pi * 1.62, 7 * s, FUR_LIGHT, 0.35)
    for dx in (-34, 0, 34):
        c.thick_line(head_cx + dx * s, head_cy - 120 * s, head_cx + dx * 0.8 * s, head_cy - 88 * s, 8 * s, FUR_DARK, 0.5)
    c.ellipse(head_cx - 100 * s, head_cy + 44 * s, 30 * s, 17 * s, (248, 150, 156), 0.30)
    c.ellipse(head_cx + 100 * s, head_cy + 44 * s, 30 * s, 17 * s, (248, 150, 156), 0.30)
    draw_eye(c, head_cx - 61 * s, head_cy - 8 * s, s)
    draw_eye(c, head_cx + 61 * s, head_cy - 8 * s, s)
    c.arc(head_cx - 61 * s, head_cy - 60 * s, 30 * s, 16 * s, math.pi * 1.15, math.pi * 1.85, 5 * s, FUR_DARK, 0.6)
    c.arc(head_cx + 61 * s, head_cy - 60 * s, 30 * s, 16 * s, math.pi * 1.15, math.pi * 1.85, 5 * s, FUR_DARK, 0.6)
    nose_y = head_cy + 46 * s
    c.polygon([(head_cx - 15 * s, nose_y - 7 * s), (head_cx + 15 * s, nose_y - 7 * s), (head_cx, nose_y + 11 * s)], (234, 122, 134))
    c.circle(head_cx - 5 * s, nose_y - 3 * s, 3.4 * s, (255, 212, 216), 0.9)
    c.ellipse(head_cx, nose_y + 27 * s, 11 * s, 13 * s, (122, 64, 60))
    c.ellipse(head_cx, nose_y + 31 * s, 7 * s, 7 * s, (228, 132, 140))
    for side in (-1, 1):
        for i, dy in enumerate((-6, 6, 18)):
            x0 = head_cx + side * 54 * s
            y0 = head_cy + (36 + dy) * s
            x1 = head_cx + side * 170 * s
            y1 = y0 + (i - 1) * 16 * s
            c.bezier((x0, y0), ((x0 + x1) / 2, y0 - 8 * s), (x1, y1), 3 * s, (255, 255, 255), 0.75)
    for side in (-1, 1):
        px = cx + side * 57 * s
        py = base_y - 16 * s
        c.ellipse(px, py, 35 * s, 20 * s, CREAM)
        for tdx in (-12, 0, 12):
            c.thick_line(px + tdx * s, py - 12 * s, px + tdx * s, py + 2 * s, 3.4 * s, FUR_DARK, 0.5)
    # raised right paw reaching for the bubble
    c.thick_line(cx + 94 * s, base_y - 122 * s, cx + 158 * s, base_y - 252 * s, 30 * s, FUR_MAIN)
    c.ellipse(cx + 164 * s, base_y - 266 * s, 30 * s, 26 * s, CREAM)
    for tdx in (-12, 0, 12):
        c.thick_line(cx + 164 * s + tdx * s, base_y - 284 * s, cx + 164 * s + tdx * s, base_y - 270 * s, 3.4 * s, FUR_DARK, 0.5)


def draw_bubble(c, bx, by, br):
    c.circle(bx, by, br, (255, 255, 255), 0.16)
    c.arc(bx, by, br, br, 0, math.tau, 5, (255, 255, 255), 0.85)
    c.arc(bx, by, br * 0.82, br * 0.82, 2.6, 4.4, 10, (250, 182, 222), 0.55)
    c.arc(bx, by, br * 0.70, br * 0.70, 5.2, 6.4, 9, (162, 222, 252), 0.55)
    c.circle(bx - br * 0.36, by - br * 0.40, br * 0.15, (255, 255, 255), 0.9)


def draw_background(c):
    c.vgrad((250, 232, 206), (214, 236, 248))
    c.glow(300, 220, 430, (255, 238, 196), 0.32)
    c.glow(730, 360, 330, (255, 255, 255), 0.30)
    c.ellipse(512, 912, 392, 54, (168, 204, 176), 0.55)
    c.ellipse(500, 902, 250, 30, (90, 110, 96), 0.20)


def render():
    c = Canvas()
    draw_background(c)
    draw_kitten(c, 488, 900, 1.32)
    draw_bubble(c, 736, 392, 106)
    for (x, y, r) in ((214, 246, 34), (296, 148, 22), (868, 580, 28), (146, 528, 20), (650, 560, 16)):
        draw_bubble(c, x, y, r)
    return c


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    canvas = render()
    canvas.save(os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
