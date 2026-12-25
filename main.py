#!/usr/bin/env python3
"""The Cat Clearly Did Not Knock Over That Mug.

Draws a 1024x1024 illustration with nothing but the standard library.

    python3 main.py              -> /output/entry.png
    python3 main.py preview.png  -> writes somewhere else, for local review
"""

import math
import os
import random
import struct
import sys
import zlib
from itertools import accumulate

SIZE = 1024
MAX_BYTES = 1024 * 1024
DEFAULT_OUTPUT = "/output/entry.png"
SUBROWS = 4  # vertical antialiasing samples; horizontal coverage is exact

TABLE_BACK = 730
TABLE_FRONT = 944

CREAM = (249, 238, 219)
CREAM_LIGHT = (255, 248, 235)
GINGER = (228, 142, 72)
GINGER_DARK = (190, 102, 48)
SHADE = (150, 92, 92)
INK = (56, 36, 40)
PINK = (236, 156, 144)
COFFEE = (82, 42, 22)
COFFEE_LIGHT = (166, 100, 58)
COFFEE_EDGE = (138, 76, 36)
GLINT = (255, 238, 214)
TAN = (188, 134, 104)
MUG = (52, 90, 170)
MUG_DARK = (26, 46, 104)
WALL_SHADOW = (24, 58, 72)

canvas = bytearray(SIZE * SIZE * 3)


# --------------------------------------------------------------- geometry

def path(start, *segments):
    """Flatten a path. Segments hold 2 (line) or 6 (cubic) numbers."""
    points = [start]
    x0, y0 = start
    for seg in segments:
        if len(seg) == 6:
            x1, y1, x2, y2, x3, y3 = seg
            for i in range(1, 25):
                t = i / 24
                u = 1 - t
                a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
                points.append((a * x0 + b * x1 + c * x2 + d * x3,
                               a * y0 + b * y1 + c * y2 + d * y3))
        else:
            points.append(seg)
        x0, y0 = points[-1]
    return points


def ellipse(cx, cy, rx, ry=None, angle=0.0, steps=72):
    ry = rx if ry is None else ry
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    out = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return out


def brush(*knots):
    """Round-capped smooth stroke through (x, y, radius) knots, as sub-paths."""
    knots = list(knots)
    ends = [knots[0]] + knots + [knots[-1]]
    samples = [knots[0]]
    for i in range(1, len(ends) - 2):
        p0, p1, p2, p3 = ends[i - 1:i + 3]
        for s in range(1, 11):
            t = s / 10
            samples.append(tuple(
                0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                       + (3 * b - a - 3 * c + d) * t * t * t)
                for a, b, c, d in zip(p0, p1, p2, p3)))
    shapes = [ellipse(x, y, max(r, 0.3), steps=20) for x, y, r in samples]
    for (x0, y0, r0), (x1, y1, r1) in zip(samples, samples[1:]):
        length = math.hypot(x1 - x0, y1 - y0)
        if length > 1e-6:
            nx, ny = (y0 - y1) / length, (x1 - x0) / length
            shapes.append([(x0 + nx * r0, y0 + ny * r0), (x1 + nx * r1, y1 + ny * r1),
                           (x1 - nx * r1, y1 - ny * r1), (x0 - nx * r0, y0 - ny * r0)])
    return shapes


def place(cx, cy, angle=0.0, sx=1.0, sy=None):
    """Return a function mapping lists of local sub-paths into the picture."""
    sy = sx if sy is None else sy
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))

    def apply(*shapes):
        return [[(cx + x * sx * ca - y * sy * sa, cy + x * sx * sa + y * sy * ca)
                 for x, y in shape] for shape in shapes]
    return apply


def mirror(shape, axis=0.0):
    return [(2 * axis - x, y) for x, y in shape]


# ----------------------------------------------------------- rasterisation

def scan(shapes):
    """Yield (y, first_x, coverages) for the union of closed sub-paths."""
    rows = {}
    limit = SIZE * SUBROWS
    for shape in shapes:
        pairs = list(zip(shape, shape[1:] + shape[:1]))
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in pairs)
        facing = 1 if area >= 0 else -1  # same winding everywhere => union
        for (x0, y0), (x1, y1) in pairs:
            if y0 == y1:
                continue
            wind = facing
            if y0 > y1:
                x0, y0, x1, y1, wind = x1, y1, x0, y0, -facing
            first = max(0, math.ceil(y0 * SUBROWS - 0.5))
            last = min(limit, math.ceil(y1 * SUBROWS - 0.5))
            slope = (x1 - x0) / (y1 - y0)
            for row in range(first, last):
                x = x0 + ((row + 0.5) / SUBROWS - y0) * slope
                rows.setdefault(row, []).append((min(max(x, 0.0), SIZE), wind))
    for y in sorted({row // SUBROWS for row in rows}):
        spans = []
        for row in range(y * SUBROWS, (y + 1) * SUBROWS):
            winding = 0
            for x, wind in sorted(rows.get(row, ())):
                if winding == 0:
                    left = x
                winding += wind
                if winding == 0 and x > left:
                    spans.append((left, x))
        if not spans:
            continue
        lo = int(min(s[0] for s in spans))
        hi = min(SIZE, int(max(s[1] for s in spans)) + 1)
        partial = [0.0] * (hi - lo + 1)
        steps = [0] * (hi - lo + 2)
        for a, b in spans:
            ia, ib = int(a) - lo, int(b) - lo
            if ia == ib:
                partial[ia] += b - a
            else:
                partial[ia] += ia + 1 - (a - lo)
                partial[ib] += (b - lo) - ib
                steps[ia + 1] += 1
                steps[ib] -= 1
        full = accumulate(steps)
        yield y, lo, [min(1.0, (p + f) / SUBROWS)
                      for p, f in zip(partial[:hi - lo], full)]


def fill(shapes, paint, alpha=1.0, clip=None):
    """Paint sub-paths with an RGB tuple or a function of (x, y)."""
    dynamic = callable(paint)
    color = None if dynamic else paint
    for y, lo, coverage in scan(shapes):
        base = y * SIZE
        for x, amount in enumerate(coverage, lo):
            amount *= alpha
            if clip is not None:
                amount *= clip[base + x] / 255
            if amount <= 0.002:
                continue
            blend(base + x, paint(x, y) if dynamic else color, amount)


def blend(index, color, amount):
    i = index * 3
    keep = 1 - amount
    canvas[i] = int(canvas[i] * keep + color[0] * amount + 0.5)
    canvas[i + 1] = int(canvas[i + 1] * keep + color[1] * amount + 0.5)
    canvas[i + 2] = int(canvas[i + 2] * keep + color[2] * amount + 0.5)


def mask(shapes):
    out = bytearray(SIZE * SIZE)
    for y, lo, coverage in scan(shapes):
        start = y * SIZE + lo
        out[start:start + len(coverage)] = bytes(int(c * 255 + 0.5) for c in coverage)
    return out


def blur(source, radius, passes=2):
    """Separable box blur; each half pass also transposes the mask."""
    width = 2 * radius + 1
    pad = bytes(radius)
    for _ in range(passes * 2):
        rows = []
        for y in range(SIZE):
            row = source[y * SIZE:(y + 1) * SIZE]
            if any(row):
                sums = list(accumulate(pad + row + pad, initial=0))
                row = bytes((b - a) // width for a, b in zip(sums, sums[width:]))
            rows.append(row)
        joined = b"".join(rows)
        source = b"".join(joined[x::SIZE] for x in range(SIZE))
    return source


def glow(cx, cy, rx, ry, color, alpha, clip=None):
    """Soft elliptical patch of colour, for shading and contact shadows."""
    for y in range(max(0, int(cy - ry)), min(SIZE, int(cy + ry) + 1)):
        dy = ((y - cy) / ry) ** 2
        for x in range(max(0, int(cx - rx)), min(SIZE, int(cx + rx) + 1)):
            near = 1 - dy - ((x - cx) / rx) ** 2
            if near <= 0:
                continue
            amount = alpha * near * near
            if clip is not None:
                amount *= clip[y * SIZE + x] / 255
            if amount > 0.002:
                blend(y * SIZE + x, color, amount)


def mix(a, b, t):
    t = min(max(t, 0.0), 1.0)
    return tuple(p + (q - p) * t for p, q in zip(a, b))


def vertical(top, y0, bottom, y1):
    return lambda x, y: mix(top, bottom, (y - y0) / (y1 - y0))


# ------------------------------------------------------------------- scene

def draw_room(rng):
    def wall(x, y):
        # A warm lamp pool sits where the incriminating shadow will fall.
        d = math.hypot((x - 640) / 760, (y - 350) / 640)
        color = mix((150, 196, 178), (48, 100, 108), d * d * 0.95 + d * 0.1)
        return mix(color, (255, 255, 255), 0.035) if (x // 64) % 2 else color

    fill([[(0, 0), (SIZE, 0), (SIZE, TABLE_BACK), (0, TABLE_BACK)]], wall)
    top = [(0, TABLE_BACK), (SIZE, TABLE_BACK), (SIZE, TABLE_FRONT), (0, TABLE_FRONT)]
    fill([top], vertical((190, 122, 72), TABLE_BACK, (226, 164, 102), TABLE_FRONT))
    fill([[(0, TABLE_FRONT), (SIZE, TABLE_FRONT), (SIZE, SIZE), (0, SIZE)]],
         vertical((150, 86, 52), TABLE_FRONT, (104, 56, 40), SIZE))

    for _ in range(34):  # wood grain, wider apart towards the viewer
        depth = rng.random()
        y = TABLE_BACK + 8 + depth * depth * 196
        x = rng.uniform(-200, 900)
        length = rng.uniform(180, 520)
        wobble = rng.uniform(-4, 4)
        fill(brush((x, y, 0.4), (x + length * 0.5, y + wobble, 0.8 + depth), (x + length, y, 0.4)),
             (140, 80, 46), 0.3)
    fill([[(0, TABLE_BACK), (SIZE, TABLE_BACK), (SIZE, TABLE_BACK + 4), (0, TABLE_BACK + 4)]],
         (112, 64, 48), 0.6)
    fill([[(0, TABLE_FRONT - 3), (SIZE, TABLE_FRONT - 3), (SIZE, TABLE_FRONT + 3), (0, TABLE_FRONT + 3)]],
         (248, 200, 140), 0.8)


def draw_guilty_shadow():
    """The joke: the cat has an alibi, but its shadow is mid-swat."""
    body = path((500, 760), (490, 600, 540, 420, 600, 365), (690, 365),
                (760, 430, 772, 600, 778, 760))
    head = ellipse(640, 302, 112, 97)
    ear = path((528, 302), (528, 246, 537, 178, 552, 148), (580, 160, 602, 184, 617, 212), (604, 262))
    arm = brush((680, 445, 46), (752, 402, 31), (818, 350, 28))

    mug = place(885, 380, 40)
    cup = path((-50, -65), (50, -65), (47, 50), (46, 62, 40, 65, 30, 65), (-30, 65),
               (-40, 65, -46, 62, -47, 50))
    handle = brush((42, -36, 10), (68, -42, 8), (90, -26, 8), (96, -2, 8),
                   (86, 22, 8), (64, 34, 8), (42, 26, 10))
    drops = [ellipse(936, 308, 17, 12, -48), ellipse(966, 284, 9, 13, 35),
             ellipse(976, 326, 8, 11, -20), ellipse(937, 264, 6, 9, 10)]

    shadow = bytearray(blur(mask([body, head, ear, mirror(ear, 640)] + arm
                                 + mug(cup, *handle) + drops), 3))
    wall_end = TABLE_BACK * SIZE
    shadow[wall_end:] = bytes(len(shadow) - wall_end)
    fill([[(0, 0), (SIZE, 0), (SIZE, TABLE_BACK), (0, TABLE_BACK)]], WALL_SHADOW, 0.66, shadow)


def paw_print(cx, cy, size, angle, color, alpha=1.0, squash=1.0):
    at = place(cx, cy, angle, size)
    shapes = at(path((0, -0.1), (0.5, -0.1, 0.95, 0.5, 0.7, 0.85), (0.5, 1.1, 0.25, 0.85, 0, 0.85),
                     (-0.25, 0.85, -0.5, 1.1, -0.7, 0.85), (-0.95, 0.5, -0.5, -0.1, 0, -0.1)),
                ellipse(-0.88, -0.12, 0.25, 0.35, -28), ellipse(-0.33, -0.62, 0.27, 0.38, -8),
                ellipse(0.33, -0.62, 0.27, 0.38, 8), ellipse(0.88, -0.12, 0.25, 0.35, 28))
    fill([[(x, cy + (y - cy) * squash) for x, y in shape] for shape in shapes], color, alpha)


def liquid(x, y):
    return mix((104, 54, 28), (74, 36, 20), (y - 838) / 80)


def draw_spill():
    glow(770, 872, 170, 26, (84, 40, 30), 0.6)
    puddle = path((790, 858), (850, 840, 935, 846, 985, 860), (1010, 868, 1004, 886, 968, 890),
                  (935, 894, 915, 903, 884, 906), (864, 909, 858, 926, 856, 946), (822, 946),
                  (820, 926, 806, 912, 770, 912), (715, 914, 640, 912, 624, 896),
                  (614, 882, 660, 876, 700, 876), (740, 876, 760, 866, 790, 858))
    drips = path((822, 942), (856, 942), (856, 956, 850, 962, 849, 974),
                 (848, 984, 852, 988, 852, 995), (852, 1006, 838, 1006, 838, 995),
                 (838, 986, 842, 978, 839, 966), (837, 958, 832, 958, 831, 965),
                 (831, 979, 821, 979, 821, 965), (822, 956, 822, 948, 822, 942))
    drops = [ellipse(996, 909, 11, 4), ellipse(650, 927, 9, 3.6),
             ellipse(912, 923, 7, 3), ellipse(722, 929, 5, 2.2)]
    spill = [puddle, drips] + drops
    fill([[(x + 2, y + 3) for x, y in shape] for shape in spill], (88, 42, 28), 0.35)
    # Thin coffee is amber at its edge and only dark where it is deep.
    fill(spill, COFFEE_EDGE, 0.86)
    wet = mask(spill)
    depth = blur(wet, 3).translate(bytes(min(255, max(0, (v - 120) * 2)) for v in range(256)))
    fill(spill, liquid, 1.0, depth)
    # Wet surfaces mirror things: the blue mug, and the lamplit wall.
    glow(696, 890, 62, 15, (74, 112, 190), 0.65, wet)
    glow(944, 868, 62, 17, (164, 204, 188), 0.65, wet)
    for line in (brush((900, 853, 0.4), (944, 855, 1.8), (982, 866, 0.4)),
                 brush((640, 900, 0.4), (676, 906, 1.6), (722, 907, 0.4)),
                 brush((843, 950, 0.6), (844, 966, 1.4), (843, 976, 0.5))):
        fill(line, GLINT, 0.85)
    fill([ellipse(842, 994, 1.8, 3), ellipse(824, 965, 1.4, 3), ellipse(993, 908, 3, 1),
          ellipse(648, 926, 2.5, 0.9)], GLINT, 0.9)

    # A short walk back from the scene of the nothing-at-all.
    paw_print(588, 912, 17, -78, COFFEE, 0.8, 0.6)
    paw_print(524, 926, 16, -86, COFFEE, 0.62, 0.6)
    paw_print(458, 916, 15, -74, COFFEE, 0.45, 0.6)


def draw_mug():
    at = place(745, 787, 9)
    handle = at(*brush((-30, -66, 15), (-50, -98, 11.5), (-38, -132, 11), (2, -148, 11),
                       (40, -132, 11), (50, -98, 11.5), (30, -66, 15)))
    fill(handle, vertical((98, 140, 218), 628, MUG_DARK, 742))
    fill(at(*brush((-46, -112, 1), (-32, -136, 3), (0, -151, 3.4), (26, -145, 1))),
         (206, 224, 255), 0.75)

    body = at(path((78, -78), (78, 78), (-66, 74), (-100, 60, -100, -60, -66, -74)),
              ellipse(78, 0, 32, 78))
    fill(body, vertical((78, 122, 206), 705, MUG_DARK, 880))
    clip = mask(body)
    glow(690, 738, 120, 34, (176, 204, 250), 0.6, clip)
    glow(740, 872, 150, 40, (120, 66, 60), 0.5, clip)  # wood bouncing back
    paw_print(738, 796, 27, 9, (240, 236, 226), 0.95)

    fill(at(ellipse(78, 0, 32, 78)), (120, 158, 226))
    inside = at(ellipse(80, 0, 26, 70))
    fill(inside, vertical((150, 138, 134), 730, (238, 228, 212), 860))
    pool = mask(inside)
    fill([path((760, 846), (800, 838, 850, 840, 880, 838), (880, 900), (760, 900))],
         liquid, 1.0, pool)
    fill(brush((796, 843, 1), (826, 840, 1.6), (850, 840, 1)), COFFEE_LIGHT, 0.9, pool)
    # A smooth sheet slides over the lip and disappears into the puddle.
    fill([path((799, 853), (812, 847, 832, 846, 842, 846), (850, 862, 872, 872, 896, 880),
               (862, 896, 800, 898, 764, 888), (786, 882, 798, 872, 799, 853))], liquid)
    fill(brush((834, 852, 0.4), (842, 866, 1.8), (862, 878, 0.4)), GLINT, 0.8)
    fill(brush((808, 858, 0.4), (808, 870, 1.3), (800, 882, 0.4)), GLINT, 0.5)


def fur(rng, clip, box, count, color, alpha):
    x0, y0, x1, y1 = box
    for _ in range(count):
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        lean = (x - (x0 + x1) / 2) / (x1 - x0) * 14 + rng.uniform(-3, 3)
        length = rng.uniform(12, 24)
        fill(brush((x, y, 1.3), (x + lean, y + length, 0.3)), color, alpha, clip)


def paw_shape(x, y, rx, ry):
    """A rounded foot with three toes along the front."""
    return [ellipse(x, y, rx, ry)] + [
        ellipse(x + side * rx * 0.58, y + ry * (0.36 if side else 0.46), rx * 0.37, ry * 0.76)
        for side in (-1, 0, 1)]


def toe_lines(x, y, rx, ry, color):
    for side in (-1, 1):
        dx = side * rx * 0.29
        fill(brush((x + dx * 0.85, y + ry * 0.1, 0.5), (x + dx, y + ry * 0.6, 1.6),
                   (x + dx, y + ry * 1.06, 1.4)), color, 0.85)


def draw_body(rng):
    glow(440, 872, 300, 48, (84, 40, 30), 0.75)

    glow(335, 899, 105, 13, (84, 40, 30), 0.9)
    glow(192, 884, 74, 12, (84, 40, 30), 0.8)
    glow(480, 884, 74, 12, (84, 40, 30), 0.8)

    tail = brush((210, 858, 27), (112, 872, 27), (58, 822, 25), (60, 748, 21), (100, 712, 16))
    fill(tail, GINGER)
    clip = mask(tail)
    glow(90, 895, 130, 50, SHADE, 0.6, clip)
    for band in (brush((138, 838, 5), (146, 904, 8)), brush((94, 834, 4), (62, 890, 8)),
                 brush((26, 800, 7), (92, 800, 5)), brush((30, 752, 6), (92, 768, 4))):
        fill(band, GINGER_DARK, 0.8, clip)
    fill([ellipse(108, 704, 32, 28)], CREAM, 1.0, clip)

    body = [path((250, 430), (190, 520, 150, 640, 145, 760), (142, 840, 180, 876, 250, 878),
                 (420, 878), (490, 876, 526, 840, 522, 760), (512, 640, 470, 520, 412, 430))]
    fill(body, CREAM)
    clip = mask(body)
    fill([path((110, 860), (110, 520), (180, 420, 250, 420, 252, 490), (256, 560, 206, 630, 222, 716),
               (238, 800, 190, 838, 110, 860))], GINGER, 1.0, clip)
    fill([path((560, 830), (560, 520), (520, 500, 460, 500, 442, 560), (430, 620, 470, 660, 452, 730),
               (440, 790, 490, 826, 560, 830))], GINGER, 1.0, clip)
    for band in (brush((146, 610, 3), (182, 620, 8), (212, 606, 2)),
                 brush((134, 672, 3), (176, 684, 9), (212, 668, 2)),
                 brush((526, 640, 3), (492, 650, 8), (464, 636, 2)),
                 brush((534, 700, 3), (498, 712, 9), (464, 698, 2))):
        fill(band, GINGER_DARK, 0.75, clip)
    fur(rng, clip, (150, 540, 520, 860), 170, SHADE, 0.2)
    glow(545, 690, 150, 270, SHADE, 0.6, clip)
    glow(335, 462, 160, 66, TAN, 0.7, clip)
    glow(335, 884, 170, 60, (120, 70, 58), 0.85, clip)
    glow(170, 650, 70, 200, (255, 240, 205), 0.35, clip)

    # Folded haunches, then hind paws.
    fill(brush((232, 752, 1), (252, 806, 2.6), (244, 866, 1)), SHADE, 0.6, clip)
    fill(brush((438, 752, 1), (418, 806, 2.6), (426, 866, 1)), SHADE, 0.6, clip)
    for x in (198, 472):
        paw = paw_shape(x, 866, 50, 17)
        fill(paw, CREAM)
        glow(x + 6, 890, 70, 24, SHADE, 0.6, mask(paw))
        toe_lines(x, 866, 50, 17, SHADE)

    # Front legs, placed together with suspicious neatness.
    leg = path((284, 590), (268, 690, 276, 790, 271, 874), (326, 874), (330, 780, 334, 690, 334, 590))
    right_leg = [mirror(leg, 335)] + paw_shape(374, 878, 36, 18)
    for shapes, x in (([leg] + paw_shape(296, 878, 36, 18), 296), (right_leg, 374)):
        clip_leg = mask(shapes)
        fill(shapes, vertical(CREAM, 590, CREAM_LIGHT, 700))
        glow(x + 6, 906, 52, 24, SHADE, 0.6, clip_leg)
        toe_lines(x, 878, 36, 18, SHADE)
    right = mask(right_leg)
    glow(404, 750, 40, 160, SHADE, 0.45, right)
    fill(brush((335, 610, 0.5), (335, 740, 1.8), (335, 872, 2)), SHADE, 0.7)
    fill(brush((272, 720, 0.4), (274, 800, 1.6), (270, 858, 1)), TAN, 0.75)
    fill(brush((398, 720, 0.4), (396, 800, 1.6), (400, 858, 1)), SHADE, 0.6)

    # Exhibit A: a white paw whose mug-side toes have been somewhere wet.
    stain = path((363, 908), (360, 896, 361, 886, 367, 884), (373, 882, 375, 888, 379, 882),
                 (383, 872, 389, 876, 394, 871), (400, 865, 406, 870, 416, 864), (416, 908))
    fill([stain], COFFEE_EDGE, 0.8, right)
    fill([[(x + 2.5, y + 4) for x, y in stain]], vertical(COFFEE_LIGHT, 870, COFFEE, 898), 0.8, right)
    fill([ellipse(389, 860, 2.6, 3.4), ellipse(398, 852, 1.8, 2.4)], COFFEE_EDGE, 0.85, right)
    fill(brush((383, 882, 0.5), (384.5, 889, 1.5), (384.5, 897, 1.3)), INK, 0.6, right)
    fill(brush((391, 883, 0.4), (397, 881, 1.3), (402, 884, 0.4)), GLINT, 0.6, right)

    ruff = path((262, 420), (222, 500, 252, 560, 270, 590), (284, 584), (292, 612, 306, 634, 316, 640),
                (326, 626), (332, 640, 336, 652, 340, 656), (348, 640, 354, 632, 358, 620), (368, 632),
                (382, 612, 388, 594, 390, 578), (404, 584), (424, 550, 444, 500, 408, 420))
    fill([ruff], CREAM_LIGHT, 1.0, clip)
    clip = mask([ruff])
    fur(rng, clip, (250, 490, 420, 610), 40, SHADE, 0.22)
    glow(338, 456, 150, 74, TAN, 0.8, clip)


def draw_head(rng):
    at = place(335, 335, -4)
    ear = path((-152, -30), (-164, -120, -152, -188, -134, -208), (-100, -196, -58, -150, -36, -100),
               (-60, 0))
    inner = path((-132, -70), (-140, -120, -134, -160, -126, -174), (-104, -158, -82, -132, -68, -106))
    for outer, pink in ((ear, inner), (mirror(ear), mirror(inner))):
        fill(at(outer), GINGER)
        fill(at(pink), PINK)
    for side in (-1, 1):
        for i in range(4):  # ear fluff
            x = side * (78 + i * 13)
            fill(at(*brush((x, -78 - i * 2, 4), (x + side * 7, -118 - i * 5, 0.5))), CREAM_LIGHT, 0.85)

    skull = path((0, -118), (70, -122, 140, -90, 158, -20), (172, 40, 140, 100, 80, 122),
                 (40, 136, -40, 136, -80, 122), (-140, 100, -172, 40, -158, -20),
                 (-140, -90, -70, -122, 0, -118))
    head = at(skull)
    fill(head, CREAM_LIGHT)
    clip = mask(head)
    cap = path((-20, -140), (-18, -70, -14, -20, -46, 26), (-80, 62, -130, 44, -200, 48), (-200, -140))
    fill(at(cap, mirror(cap)), GINGER, 1.0, clip)
    for side in (-1, 1):
        for band in (brush((side * 34, -122, 7), (side * 38, -84, 2)),
                     brush((side * 66, -118, 7), (side * 68, -84, 2)),
                     brush((side * 164, -14, 6), (side * 128, -4, 2)),
                     brush((side * 168, 18, 6), (side * 130, 20, 2))):
            fill(at(*band), GINGER_DARK, 0.8, clip)
    fur(rng, clip, (190, 240, 480, 440), 70, GINGER_DARK, 0.14)
    glow(505, 400, 130, 170, SHADE, 0.5, clip)
    glow(240, 250, 130, 90, (255, 226, 170), 0.35, clip)
    for x in (-108, 108):
        (cx, cy), = at([(x, 62)])[0]
        glow(cx, cy, 44, 28, PINK, 0.6, clip)

    # Enormous eyes, examining a very interesting bit of ceiling.
    for side in (-1, 1):
        x, y = side * 70, -6
        fill(at(ellipse(x, y, 48, 51)), INK)
        iris = at(ellipse(x, y, 42, 45))
        fill(iris, vertical((112, 146, 60), 285, (206, 220, 118), 375))
        fill(at(ellipse(x - 9, y - 11, 28, 32)), (28, 20, 28), 1.0, mask(iris))
        fill(at(ellipse(x - 17, y - 24, 11, 12), ellipse(x + 5, y + 5, 5)), (255, 255, 255))
        fill(at(*brush((side * 100, -72, 3), (side * 74, -86, 5), (side * 48, -90, 4))),
             (122, 62, 36), 0.9)

    fill(at(ellipse(-26, 72, 38, 27), ellipse(26, 72, 38, 27)), (255, 253, 246))
    fill(at(path((-16, 38), (-8, 32, 8, 32, 16, 38), (15, 48, 5, 56, 0, 57),
                 (-5, 56, -15, 48, -16, 38))), (214, 112, 108))
    fill(at(ellipse(-4, 40, 5, 2.4)), (255, 214, 206), 0.9)
    # A small pucker, off to the side the tune is drifting.
    fill(at(*brush((0, 56, 1.5), (-1, 64, 1.5), (-6, 70, 1.2))), INK, 0.8)
    fill(at(ellipse(-11, 78, 8.5, 8, -12)), (222, 138, 126))
    fill(at(ellipse(-12, 78, 4.6, 4.8, -12)), INK)
    fill(at(*brush((6, 78, 0.6), (13, 80, 1.5), (20, 75, 0.6))), INK, 0.6)

    for side in (-1, 1):
        for i, (y, end) in enumerate(((60, 34), (70, 66), (80, 98))):
            fill(at(ellipse(side * (34 + i * 4), y + 2, 2)), GINGER_DARK, 0.7)
            fill(at(*brush((side * 60, y, 1.6), (side * 130, (y + end) / 2 - 4, 1.4),
                           (side * 204, end, 0.5))), (255, 252, 242), 0.95)


def draw_whistle():
    for cx, cy, size, angle in ((128, 292, 1.0, -8), (66, 196, 0.72, 10)):
        at = place(cx, cy, angle, size)
        note = at(ellipse(0, 0, 17, 12, -22), *brush((14, -4, 3), (14, -70, 3)),
                  path((12, -73), (18, -50, 46, -48, 38, -18), (36, -36, 24, -42, 12, -44)))
        fill(note, (255, 240, 206), 0.92)


# --------------------------------------------------------------- PNG output

def encode(pixels):
    """RGB PNG, choosing the Sub or Up filter for each row."""
    stride = SIZE * 3
    raw = bytearray()
    previous = bytes(stride)
    for y in range(SIZE):
        row = bytes(pixels[y * stride:(y + 1) * stride])
        sub = bytes((a - b) & 255 for a, b in zip(row, b"\0\0\0" + row))
        up = bytes((a - b) & 255 for a, b in zip(row, previous))
        kind, data = min(((1, sub), (2, up)),
                         key=lambda item: sum(min(v, 256 - v) for v in item[1]))
        raw.append(kind)
        raw += data
        previous = row

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def encode_within_limit(pixels):
    """Full colour if it fits; otherwise drop low bits until it does."""
    for bits in range(6):
        step = 1 << bits
        table = bytes(min(255, v // step * step + step // 2) for v in range(256))
        png = encode(pixels.translate(table))
        if len(png) <= MAX_BYTES:
            return png
    raise RuntimeError("could not fit the image into 1 MiB")


def main():
    output = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUTPUT
    rng = random.Random(9)  # fixed seed: same picture every run
    draw_room(rng)
    draw_guilty_shadow()
    draw_spill()
    draw_mug()
    draw_body(rng)
    draw_head(rng)
    draw_whistle()
    png = encode_within_limit(canvas)
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    with open(output, "wb") as handle:
        handle.write(png)
    print(f"wrote {output} ({SIZE}x{SIZE}, {len(png):,} bytes)")


if __name__ == "__main__":
    main()
