"""Build the animated cards used by the README.

Usage: python3 scripts/render_lily_profile.py /path/to/original/lilies.html
Requires Node.js, NumPy, Pillow, and the macOS Georgia and Arial fonts.
"""

import argparse
from functools import cache
import json
from math import cos, pi, sin
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from lily_profile_objects import BOOK_SIZE, ENVELOPE_SIZE, envelope, sketchbook

ROOT = Path(__file__).resolve().parents[1]
FONT = Path('/System/Library/Fonts/Supplemental')
WIDTH = 890
FRAME_MS = 100
FRAME_COUNT = 140
HEIGHTS = {'intro': 474, 'mnemoai': 278, 'repolens': 278,
           'technical': 388, 'beyond': 258, 'contact': 212}
COLORS = {'intro': (240, 171, 190), 'mnemoai': (199, 164, 238),
          'repolens': (171, 211, 244), 'technical': (240, 171, 190),
          'beyond': (205, 103, 55), 'contact': (109, 153, 220)}
WHITE = '#fff4ee'
MUTED = '#c6b9c1'
TEXT_AREAS = {
    'intro': [(35, 119, 466, 330)],
    'mnemoai': [(39, 18, 550, 109), (40, 224, 754, 263)],
    'repolens': [(39, 18, 520, 109), (40, 224, 764, 263)],
    'technical': [(422, 35, 838, 91), (474, 105, 796, 277), (422, 302, 852, 354)],
    'beyond': [(334, 34, 786, 199)],
    'contact': [(37, 29, 484, 133)],
}


@cache
def font(name, size):
    return ImageFont.truetype(str(FONT / (name + '.ttf')), size)


def read_plant(folder, name):
    return tuple(
        np.fromfile(folder / f'{name}-{i}.bin', dtype=np.float32).reshape(-1, 11)
        for i in range(3)
    )


def flow(p, t):
    x, y, z = p.T
    return np.column_stack((
        np.sin(y * 1.9 + t * .55) + .6 * np.sin(z * 3.1 + x * 1.3 + t * .37),
        np.sin(x * 2.2 + t * .47 + 1.7) + .6 * np.sin(z * 2.7 - y * .41 + t * .9),
        np.sin(z * 2.9 + y * 1.1 + t * .43) + .6 * np.sin(y * 2.5 - t * .52),
    ))

def project(data, state, width, height, zoom, center, opening, sampling, bias=0, hair=0):
    p, v, seed, tip = data[:, :3], data[:, 6:9], data[:, 9], data[:, 10]
    t = state['t']
    offset = np.column_stack((
        np.sin(t * 2.3 + seed * 90), np.cos(t * 2.9 + seed * 70),
        np.sin(t * 1.7 + seed * 50),
    ))
    adjusted = p + .045 * flow(p, t) + .012 * flow(p * 3.7 + 4, t * 1.9) + .0035 * offset
    if hair:
        flutter = np.column_stack((
            np.sin(t * 2.1 + seed * 61), np.cos(t * 1.7 + seed * 47),
            np.sin(t * 1.3 + seed * 29),
        ))
        hv = v * (hair * (.7 + .5 * np.sin(t * 1.4 + seed * 40)))[:, None]
        hv += (np.linalg.norm(v, axis=1) * .4)[:, None] * flutter
        adjusted += tip[:, None] * hv
    if opening is not None:
        # Open the petals outward and flatten their cup while retaining the original geometry.
        adjusted *= np.array([opening, opening, 1.32 - (opening - .76) * 1.2], dtype=np.float32)
    q = adjusted @ np.asarray(state['rotation'], dtype=np.float32).reshape(3, 3)
    x, y, z = q.T
    w = 6 - z
    aspect = width / height
    focal = min(6 / 2, 6 * aspect / 1.8) * zoom
    return np.column_stack((
        (1 + x * focal / (aspect * w)) * width / 2,
        (1 - (y + center) * focal / w) * height / 2,
        -.15 * z - bias,
    )), np.minimum(2.9, max(1.6 * sampling, min(height, width * 1.2) / 900 * 2.5) * 6 / w)

def palette(colors, accent):
    if accent is None:
        return colors
    red, green, blue = colors.T
    flower = (red > green * 1.1) & (blue > green * 1.08)
    fixed = np.asarray(accent, dtype=np.float32)
    selected = colors[flower]
    strength = (selected.max(axis=1) * .87 + selected.min(axis=1) * .13)[:, None]
    recolored = colors.copy()
    recolored[flower] = np.minimum(1, strength * fixed * 1.12)
    return recolored

def raster(plant, frame, width, height, zoom, center, opening, sampling):
    points, hairs, connections = plant
    ink = np.zeros((height, width, 4), np.uint8)
    projection = (frame, width, height, zoom, center, opening, sampling)
    pixels, sizes = project(points, *projection)
    x, y = np.floor(pixels[:, :2]).astype(np.int32).T
    z = pixels[:, 2]
    pixel_ids = []
    vertex_ids = []
    half = sizes / 2
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            xi, yi = x + dx, y + dy
            mask = ((xi >= 0) & (xi < width) & (yi >= 0) & (yi < height) &
                    (np.abs(xi + .5 - pixels[:, 0]) <= half) &
                    (np.abs(yi + .5 - pixels[:, 1]) <= half))
            pixel_ids.append((yi * width + xi)[mask])
            vertex_ids.append(np.flatnonzero(mask))
    indices = np.concatenate(pixel_ids)
    ids = np.concatenate(vertex_ids)
    rank = np.lexsort((-ids, z[ids], indices))
    indices, ids = indices[rank], ids[rank]
    keep = np.r_[True, indices[1:] != indices[:-1]]
    indices, ids = indices[keep], ids[keep]
    for data, bias, hair, alpha in [(connections, 0, 0, .16), (hairs, .004, frame['hair'], .62)]:
        xy, _ = project(data, *projection, bias, hair)
        yield (xy.reshape(-1, 2, 3), data[:, 3:6].reshape(-1, 2, 3), alpha)
    yield indices, ids, ink

def picture(points, geometry, accent, width, height):
    first, second, (positions, ids, ink) = geometry
    line_image = Image.new('RGB', (width, height))
    draw = ImageDraw.Draw(line_image)
    # Retain the source draw order. The recorded point pass covers the background traces.
    coords, colors, alpha = first
    shades = np.clip(colors[:,0] * 255 * alpha, 0, 255).astype('uint8')
    for pair, shade in zip(coords, shades):
        draw.line([tuple(pair[0,:2]), tuple(pair[1,:2])], fill=tuple(shade))
    layer = ink.copy().reshape(-1, 4)
    layer[positions, :3] = np.clip(palette(points[ids, 3:6], accent) * 255, 0, 255).astype(np.uint8)
    layer[positions, 3] = 255
    line_image.paste(Image.fromarray(layer.reshape(height, width, 4)), mask=Image.fromarray(layer[:,3].reshape(height,width)))
    draw = ImageDraw.Draw(line_image, 'RGBA')
    coords, colors, alpha = second
    shades = np.clip(palette(colors[:,0], accent) * 255, 0, 255).astype('uint8')
    for pair, shade in zip(coords[::3], shades[::3]):
        draw.line([tuple(pair[0,:2]), tuple(pair[1,:2])], fill=(*shade, int(255 * alpha * .6)))
    return line_image

@cache
def twinkles(name, height):
    random = Random(name)
    positions = [(random.randint(23, WIDTH - 23), random.randint(17, height - 17))
                 for _ in range(180)]
    return [
        (x, y, random.random(), random.uniform(.075, .16),
         random.uniform(3.1, 9.5), random.uniform(.58, 1))
        for x, y in positions
        if not any(left <= x <= right and top <= y <= bottom
                   for left, top, right, bottom in TEXT_AREAS[name])
    ][:105]


def draw_sparkles(draw, name, height, phase):
    color = tuple(round(c * .6 + 255 * .4) for c in COLORS[name])
    for x, y, start, lifetime, radius, brightness in twinkles(name, height):
        progress = (phase - start) % 1 / lifetime
        if progress >= 1:
            continue
        alpha = round(255 * brightness * sin(progress * pi) ** 2)
        if alpha < 12:
            continue
        draw.ellipse((x-4, y-4, x+4, y+4), fill=(*color, alpha // 8))
        draw.ellipse((x-2, y-2, x+2, y+2), fill=(*color, alpha // 3))
        if radius > 5:
            length = radius * (.58 + .42 * alpha / 255)
            draw.line((x - length, y, x + length, y), fill=(*color, alpha * 2 // 3))
            draw.line((x, y - length * 1.25, x, y + length * 1.25), fill=(*color, alpha * 3 // 4))
        draw.ellipse((x-1, y-1, x+1, y+1), fill=(*color, alpha))


def copy(draw, position, text, font_name='Arial', size=20, color=MUTED, anchor='lt'):
    draw.text(position, text, font=font(font_name, size), fill=color, anchor=anchor)


def heading(draw, position, text, size=43, anchor='lt'):
    copy(draw, position, text, 'Georgia', size, WHITE, anchor)


def lines_of_copy(draw, x, y, lines):
    for i, line in enumerate(lines):
        copy(draw, (x, y + 25*i), line)


def draw_project(draw, name, phase):
    accent = COLORS[name]
    stroke = tuple(round(x * .43) for x in accent)
    dim = tuple(round(x * .31) for x in accent)
    heading(draw, (49, 28), 'MnemoAI' if name == 'mnemoai' else 'RepoLens')
    tagline = ('Can AI forget without losing what it once knew?' if name == 'mnemoai'
               else 'Understanding software should be easier.')
    copy(draw, (51, 83), tagline, 'Georgia Italic', 22, accent)
    draw.rounded_rectangle((48, 115, 842, 214), radius=8, outline=dim, width=1)

    if name == 'mnemoai':
        nodes = [(160, 'ACTIVE'), (445, 'DORMANT'), (730, 'RECOVERED')]
        draw.line((160, 155, 730, 155), fill=stroke)
        x = 160 + phase * 570
        if all(abs(x - node) > 28 for node, _ in nodes):
            draw.ellipse((x-3, 152, x+3, 158), fill=accent)
        for i, (x, label) in enumerate(nodes):
            draw.ellipse((x-25, 130, x+25, 180), fill='#100d13', outline=stroke)
            light = dim if i == 1 else accent
            for dx, dy in ((0, -9), (-9, 4), (8, 4), (0, 11), (10, -6)):
                draw.ellipse((x+dx-2, 155+dy-2, x+dx+2, 155+dy+2), fill=light)
            copy(draw, (x, 189), label, 'Arial Bold', 14, accent, 'mt')
        copy(draw, (51, 236), 'Open-source AI memory infrastructure for retention, forgetting, and recovery.')
    else:
        draw.line((233, 164, 409, 164), fill=stroke)
        dot = 233 + phase * 176
        draw.ellipse((dot-3, 161, dot+3, 167), fill=accent)
        for y, label in zip((138, 164, 190), ('Architecture map', 'Plain walkthrough', 'Visual flow')):
            draw.line((425, 164, 599, y), fill=stroke)
            progress = (phase + .38) % 1
            x = 449 + progress * 150
            moving_y = 164 + (y - 164) * (x - 425) / (599 - 425)
            draw.ellipse((x-2, moving_y-2, x+2, moving_y+2), fill=accent)
            draw.ellipse((597,y-2,601,y+2), fill=accent)
            copy(draw, (615, y), label, 'Arial Bold', 16, accent, 'lm')
        draw.rounded_rectangle((90, 143, 233, 184), radius=5, fill='#0c1115', outline=stroke)
        copy(draw, (161, 164), 'GitHub repository', 'Arial Bold', 15, accent, 'mm')
        draw.ellipse((402, 142, 446, 186), fill='#0c1115', outline=accent)
        copy(draw, (424, 164), 'AI', 'Arial Bold', 16, accent, 'mm')
        copy(draw, (51, 236), 'Turns GitHub repositories into visual maps and plain-language walkthroughs.')


def draw_technical(draw, phase):
    accent = COLORS['technical']
    heading(draw, (430, 36), 'Technical Universe', 43)
    stacks = [
        ('Languages & data', 'Python · Java · R · SQL'),
        ('Web', 'JavaScript · HTML & CSS · React'),
        ('Version control', 'Git & GitHub'),
    ]
    for i, (label, stack) in enumerate(stacks):
        y = 123 + i * 61
        path = ((306, 184), (366, 184), (420, y), (455, y))
        draw.line(path, fill='#804155', width=1)
        draw.ellipse((451, y-4, 459, y+4), outline=accent, width=1)
        copy(draw, (477, y - 10), label, 'Arial Bold', 19, accent)
        copy(draw, (477, y + 16), stack, size=19)

        # Stagger the pulses so each branch lights in turn.
        progress = (phase * 2 - i * .19) % 1
        step = min(int(progress * 3), 2)
        fraction = progress * 3 - step
        x, dot_y = (
            start + (end - start) * fraction for start, end in zip(path[step], path[step + 1])
        )
        intensity = .35 + .65 * sin(pi * progress)
        glow = tuple(round(channel * intensity) for channel in accent)
        draw.ellipse((x-2, dot_y-2, x+2, dot_y+2), fill=glow)

    draw.line((430, 293, 837, 293), fill='#4b2736')
    copy(draw, (430, 309), 'AI · Machine learning · Data science · Generative AI', size=17)
    copy(draw, (430, 334), 'AI memory · Multi-agent orchestration · Open source', size=17)


def plant_at(card, plant, frame, box, *, zoom, center=0, opening=None, accent=None):
    x, y, width, height = box
    sampling = 1.25
    render_width = round(width * sampling)
    render_height = round(height * sampling)
    geometry = list(raster(plant, frame, render_width, render_height, zoom, center, opening, sampling))
    art = picture(plant[0], geometry, accent, render_width, render_height)
    art = art.resize((width, height), Image.Resampling.LANCZOS)
    card.paste(art, (x, y))


def wave(phase):
    return .5 - .5 * cos(2 * pi * phase)


def draw_flowers(card, name, plants, frames, phase):
    if name == 'intro':
        main = frames[round((len(frames) - 1) * wave(phase))]
        plant_at(card, plants['bouquet'], main, (437, 0, 453, 474), zoom=1.04, center=-.06)
    elif name == 'technical':
        offset = frames[round((len(frames) - 1) * wave(phase + .31))]
        plant_at(card, plants['bloom-1'], offset, (5, 21, 351, 344), zoom=1.78, center=.12,
                 opening=.86 + .30 * wave(phase + .31))


def design(name, plants, frames, phase):
    height = HEIGHTS[name]
    base = Image.new('RGB', (WIDTH, height))
    if name == 'beyond':
        frame = frames[round((len(frames) - 1) * wave(phase))]
        plant_at(base, sketchbook(phase), frame, (-24, 0, *BOOK_SIZE), zoom=1)
    elif name == 'contact':
        frame = frames[round((len(frames) - 1) * wave(phase + .14))]
        plant_at(base, envelope(phase), frame, (550, 0, *ENVELOPE_SIZE), zoom=1)
    else:
        draw_flowers(base, name, plants, frames, phase)

    draw_sparkles(ImageDraw.Draw(base, 'RGBA'), name, height, phase)
    draw = ImageDraw.Draw(base)
    if name == 'intro':
        heading(draw, (46, 137), 'Drishti Sharma', 57)
        copy(draw, (51, 218), 'Somewhere between art and algorithms.', 'Georgia Italic', 22, COLORS[name])
        draw.line((51, 260, 120, 260), fill='#613544')
        lines_of_copy(draw, 51, 282, [
            'Data Science & Artificial Intelligence',
            'Florida International University · Miami, FL',
        ])
    elif name in {'mnemoai', 'repolens'}:
        draw_project(draw, name, phase)
    elif name == 'technical':
        draw_technical(draw, phase)
    elif name == 'beyond':
        heading(draw, (355, 54), 'Beyond the Code')
        lines_of_copy(draw, 357, 117, [
            'I study data science and AI. I also write',
            'poetry and paint. I’m drawn to where',
            'logic and creativity meet.',
        ])
    else:
        heading(draw, (49, 47), 'Let’s connect')
        copy(draw, (51, 116), 'Email, LinkedIn, and GitHub are below.')
    draw.rounded_rectangle((0, 0, WIDTH-1, height-1), radius=9, outline='#35232d')
    return base


def save_gif(output, frames, accent):
    compact = output.stem == 'intro'
    color_count, ramp_steps = (80, 8) if compact else (200, 16)
    samples = frames[::20]
    width, height = samples[0].size
    sheet = Image.new('RGB', (width, height * len(samples)))
    for i, frame in enumerate(samples):
        sheet.paste(frame, (0, i * height))
    palette_image = sheet.quantize(colors=color_count, method=Image.Quantize.MEDIANCUT)
    colors = palette_image.getpalette()[:color_count * 3]
    # Reserve a stable antialiasing ramp so the artwork cannot wash out small lettering.
    for color in ((255, 244, 238), (198, 185, 193), accent):
        for step in range(1, ramp_steps + 1):
            colors.extend(round(channel * step / ramp_steps) for channel in color)
    palette_image.putpalette(colors + [0] * (768 - len(colors)))
    indexed = [frame.quantize(palette=palette_image, dither=Image.Dither.NONE) for frame in frames]
    indexed[0].save(output, save_all=True, append_images=indexed[1:], loop=0,
                    duration=FRAME_MS, optimize=True, disposal=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lily_html', type=Path)
    parser.add_argument('--cards', nargs='+', choices=tuple(HEIGHTS), default=tuple(HEIGHTS))
    options = parser.parse_args()
    output = ROOT / 'assets' / 'lily-profile'
    with TemporaryDirectory(prefix='lily-profile-') as directory:
        folder = Path(directory)
        subprocess.run(['node', str(Path(__file__).with_name('capture_lily.mjs')),
                        str(options.lily_html), str(folder)], check=True)
        plants = {name: read_plant(folder, name) for name in ('bouquet', 'bloom-1')}
        motion = json.loads((folder / 'motion.json').read_text())
        output.mkdir(parents=True, exist_ok=True)
        for name in options.cards:
            frames = [design(name, plants, motion, index / FRAME_COUNT) for index in range(FRAME_COUNT)]
            save_gif(output / f'{name}.gif', frames, COLORS[name])
            print(f'{name}: {FRAME_COUNT} frames, {FRAME_COUNT * FRAME_MS / 1000:g} seconds', flush=True)


if __name__ == '__main__':
    main()
