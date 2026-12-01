"""Point and filament geometry for the sketchbook and envelope."""

from functools import cache
from math import cos, pi, sin

import numpy as np

BOOK_SIZE = (386, 258)
ENVELOPE_SIZE = (384, 212)
EMPTY = np.empty((0, 11), dtype=np.float32)


@cache
def samples(seed, count):
    return np.random.default_rng(seed).random((5, count), dtype=np.float32)


def mix(a, b, t):
    return a + (b - a) * t


def swell(phase):
    return .5 - .5 * cos(2 * pi * phase)


def smooth(low, high, value):
    value = np.clip((value - low) / (high - low), 0, 1)
    return value ** 2 * (3 - 2 * value)


def surface(quad, u, v, curl):
    corners = np.asarray(quad, dtype=np.float32)
    u, v = np.asarray(u)[..., None], np.asarray(v)[..., None]
    result = mix(mix(corners[0], corners[1], u), mix(corners[3], corners[2], u), v)
    bow = np.sin(pi * u[..., 0]) * curl
    result[..., 1] -= bow * (.7 - .18 * v[..., 0])
    result[..., 2] += bow * .8
    return result


class PointCloud:
    def __init__(self, size):
        self.width, self.height = size
        self.points = []
        self.hairs = []
        self.traces = []

    def vertices(self, xyz, colors, seed, direction=None, tip=0):
        factor = 4 / self.height
        count = len(xyz)
        data = np.zeros((count, 11), dtype=np.float32)
        data[:, :3] = (xyz - [self.width / 2, self.height / 2, 0]) * [factor, -factor, factor]
        data[:, 3:6] = np.clip(colors, 0, 1)
        if direction is not None:
            data[:, 6:9] = direction * [factor, -factor, factor]
        data[:, 9] = seed
        data[:, 10] = tip
        return data

    def sheet(self, quad, count, seed, base, highlight, *, curl=0, pigment=None):
        u, v, grain, glint, phase = samples(seed, count)
        xyz = surface(quad, u, v, curl)
        base = np.asarray(base, dtype=np.float32)
        highlight = np.asarray(highlight, dtype=np.float32)
        # The point density and speckled lighting leave pores in the paper.
        light = (.38 + .68 * grain ** 1.75 + .31 * np.sin(pi * u)
                 + .15 * np.sin(u * 17 + v * 7) + .16 * np.cos(v * 12 - u * 9))
        ink = base * light[:, None]
        edge = np.minimum.reduce((u, 1-u, v, 1-v))
        rim = np.exp(-100 * edge) * (.37 + .62 * glint ** 3)
        ink = mix(ink, highlight, rim[:, None])
        ink[glint > .987] = mix(ink[glint > .987], highlight, .68)
        pores = (np.sin(u * 116 + v * 27) * np.cos(v * 132 - u * 11) > .80)
        ink[pores] *= .24
        if pigment is not None:
            ink = pigment(ink, u, v, grain)
        self.points.append(self.vertices(xyz, ink, phase))

    def stipple(self, start, end, count, seed, color, spread, depth=.7):
        t, float_x, float_y, grain, phase = samples(seed, count)
        pts = mix(np.asarray(start), np.asarray(end), t[:, None])
        pts[:, :2] += np.column_stack((float_x - .5, float_y - .5)) * spread
        pts[:, 2] += depth
        ink = np.asarray(color) * (.29 + .71 * grain ** .85)[:, None]
        self.points.append(self.vertices(pts, ink, phase))

    def edge(self, start, end, seed, color, count=280):
        self.stipple(start, end, count, seed, color, 2.3)
        along, splay, lean, grain, phase = samples(seed+1, count)
        xyz = mix(np.asarray(start), np.asarray(end), along[:, None])
        xyz[:, :2] += np.column_stack((lean - .5, grain - .5)) * 2.8
        tangent = np.asarray(end, dtype=np.float32) - start
        normal = np.array([-tangent[1], tangent[0], 0], dtype=np.float32)
        normal /= max(np.linalg.norm(normal), 1)
        direction = normal * ((splay-.43) * 20)[:, None] + tangent * ((lean-.5) * .045)[:, None]
        direction[:, 2] = (grain - .35) * 7
        color = np.asarray(color) * (.32 + .61 * grain)[:, None]
        root = self.vertices(xyz, color, phase, direction)
        tip = self.vertices(xyz, color * 1.25, phase, direction, 1)
        self.hairs.append(np.stack((root, tip), axis=1).reshape(-1, 11))

    def outline(self, quad, seed, color):
        for i, (start, end) in enumerate(zip(quad, (*quad[1:], quad[0]))):
            self.edge(start, end, seed + 3*i, color)

    def drifting_grains(self, seed, phase, x, y, width, height, color):
        u, v, delay, grain, shimmer = samples(seed, 400)
        t = (phase + delay) % 1
        pts = np.column_stack((x + width*u + 12*t, y + height*v - 42*t, 4 + 5*grain))
        intensity = (np.sin(pi*t) ** 3) * (.10 + .90 * grain ** 4)
        self.points.append(self.vertices(pts, np.asarray(color) * intensity[:, None], shimmer))

    def filaments(self, seed, x, y, width, height, color):
        u, v, length, shade, phase = samples(seed, 630)
        start = np.column_stack((x + width*u, y + height*v, np.full_like(u, -26)))
        end = start + np.column_stack((length ** 3 * 67, (shade - .5) * 3, np.zeros_like(u)))
        ink = np.asarray(color) * (.18 + .58 * shade)[:, None]
        self.traces.append(np.stack((self.vertices(start, ink, phase),
                                     self.vertices(end, ink, phase)), axis=1).reshape(-1, 11))

    def geometry(self):
        return tuple(np.concatenate(parts) if parts else EMPTY
                     for parts in (self.points, self.hairs, self.traces))


BOOK_LEFT = ((-4, 62, 2), (180, 81, -13), (170, 216, -8), (23, 229, 2))
BOOK_RIGHT = ((180, 81, -12), (349, 42, 9), (324, 185, 11), (170, 216, -8))
COVER = ((-13, 67, -5), (354, 51, -11), (327, 195, -8), (20, 245, -9))


def mountain_wash(phase):
    edge = .23 + .45 * swell(phase)

    def tint(ink, u, v, grain):
        radius = np.hypot((u - .47) * .95, (v - .48) * 1.24)
        wash = 1 - smooth(edge - .15, edge + .06, radius + .07 * np.sin(u * 24 + v * 16))
        wash *= smooth(.035, .115, u) * smooth(.035, .115, 1-u)
        wash *= smooth(.035, .13, v) * smooth(.035, .13, 1-v)
        ridge = .59 + .115 * np.sin(u * 12.5 + .4) + .045 * np.sin(u * 27)
        distant = .55 + .13 * np.sin(u * 8.8 - 1.4)
        palette = np.tile([.56, .24, .061], (len(u), 1))
        palette[v > distant] = [.68, .24, .058]
        palette[v > ridge] = [.82, .21, .047]
        palette[np.abs(v-ridge) < .012] = [1, .53, .21]
        palette[(u-.65)**2 + (v-.35)**2 < .048**2] = [1, .70, .31]
        palette *= (.36 + .73 * grain ** 1.8)[:, None]
        return mix(ink, palette, wash[:, None])

    return tint


def notebook_writing(cloud):
    for row, end in enumerate((.72, .83, .66, .80, .56)):
        v = .22 + .134 * row
        for letter, u in enumerate(np.arange(.16, end, .025)):
            if letter in (5, 12, 18):
                continue
            height = .015 + .012 * sin(letter * 1.8 + row)
            coords = surface(BOOK_LEFT,
                             np.array([u, u+.008, u+.016, u+.026]),
                             np.array([v, v-height, v+.003, v-.002]), 12)
            for segment, (start, end) in enumerate(zip(coords, coords[1:])):
                cloud.stipple(start, end, 12, 1000+row*300+letter*4+segment,
                              (.95, .62, .31), .74, depth=1.5)


def sketchbook(phase):
    cloud = PointCloud(BOOK_SIZE)
    cloud.sheet(COVER, 34_000, 81, (.24, .061, .029), (.67, .23, .096), curl=5)
    cloud.sheet(BOOK_LEFT, 32_000, 30, (.52, .19, .071), (.98, .63, .33), curl=12)
    cloud.sheet(BOOK_RIGHT, 35_000, 54, (.40, .14, .058), (.92, .52, .25),
                curl=-9, pigment=mountain_wash(phase))
    for i in range(5):
        cloud.edge((18, 232+i*2.2, -4), (168, 222+i*1.6, -11), 200+i*2, (.78, .31, .11), 140)
        cloud.edge((168, 222+i*1.6, -11), (322, 187+i*2.8, -3), 210+i*2, (.65, .24, .08), 120)
    cloud.outline(BOOK_LEFT, 175, (.91, .52, .24))
    cloud.outline(BOOK_RIGHT, 256, (.87, .43, .17))
    notebook_writing(cloud)
    cloud.drifting_grains(94, phase, 185, 58, 140, 70, (1, .44, .15))
    cloud.filaments(15, 9, 55, 303, 155, (.73, .31, .16))
    return cloud.geometry()


FRONT = ((25, 96, 8), (325, 77, 14), (351, 173, 20), (50, 199, 8))


def envelope_trace(cloud, phase):
    corners = (*FRONT, FRONT[0])
    for i, (start, end) in enumerate(zip(corners, corners[1:])):
        u = np.linspace(0, 1, 220, dtype=np.float32)
        distance = np.abs(((phase * 2 - .25*(i + u) + .5) % 1) - .5)
        glow = 1 - smooth(.012, .09, distance)
        coords = mix(np.asarray(start), np.asarray(end), u[:, None])
        coords[:, 2] += 2
        visible = glow > .1
        cloud.points.append(cloud.vertices(coords[visible],
                                           np.array([.65, .85, 1]) * glow[visible, None], u[visible]))


def envelope(phase):
    cloud = PointCloud(ENVELOPE_SIZE)
    motion = swell(phase)
    opening = smooth(0, .73, motion)
    lift = smooth(.27, 1, motion)
    tip = mix(np.array([184, 150, 23]), np.array([152, 12, -9]), opening)
    flap = (FRONT[0], FRONT[1], tip, tip)
    cloud.sheet(flap, 30_000, 41, (.12, .27, .57), (.53, .74, .97), curl=-3)
    cloud.edge(FRONT[0], tip, 47, (.35, .55, .88))
    cloud.edge(FRONT[1], tip, 75, (.47, .66, .96))

    if lift > .004:
        sheet = ((70, 95-60*lift, 4), (290, 80-60*lift, 5), (303, 82, 3), (83, 95, 2))
        cloud.sheet(sheet, 16_000, 176, (.31, .45, .66), (.67, .84, 1), curl=4)
        cloud.outline(sheet, 600, (.61, .77, .98))
        for i, end in enumerate((.72, .86, .61, .56)):
            v = .22 + i * .18
            a, b = surface(sheet, np.array([.11, end]), np.array([v, v]), 4)
            cloud.stipple(a, b, 125, 400+i, (.68, .81, .99), .85, depth=1.3)

    cloud.sheet(FRONT, 43_000, 86, (.092, .20, .45), (.42, .64, .97), curl=3)
    crease = surface(FRONT, .53, .65, 3)
    lower_fold = (FRONT[3], crease, FRONT[2], FRONT[2])
    cloud.sheet(lower_fold, 23_000, 63, (.125, .26, .51), (.33, .52, .84), curl=3)
    for corner, seed in ((FRONT[3], 225), (FRONT[2], 275)):
        cloud.edge(corner, crease, seed, (.32, .52, .85), 165)
    cloud.outline(FRONT, 172, (.46, .66, .95))
    envelope_trace(cloud, phase)
    cloud.filaments(51, 24, 67, 297, 121, (.29, .51, .88))
    return cloud.geometry()
