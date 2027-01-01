"""Original synthetic eclipse animation. No camera footage or downloaded assets."""

from math import exp, hypot, sin, sqrt
from pathlib import Path
from random import Random
import struct
import zlib

W, H = 720, 1280
CX, CY, RADIUS = 360, 592, 146
STRIDE = W * 3 + 1  # One zero filter byte before each row of a PNG.


def rgb(r, g, b):
    return bytes(max(0, min(255, round(v))) for v in (r, g, b))


def ramp(y, stops):
    for (lo, a), (hi, b) in zip(stops, stops[1:]):
        if y <= hi:
            t = (y - lo) / (hi - lo)
            return tuple(m + (n - m) * t for m, n in zip(a, b))
    return stops[-1][1]


def sky():
    """Draw the sky once, including the bright limb and atmospheric scattering."""
    stops = [
        (0, (3, 8, 24)), (265, (9, 28, 71)), (565, (20, 72, 152)),
        (730, (60, 132, 208)), (850, (174, 213, 241)), (905, (255, 223, 201)),
        (966, (246, 178, 150)), (1280, (0, 0, 0)),
    ]
    noise = Random(82)
    field = bytearray(STRIDE * H)
    ridges = []
    for x in range(W):
        y = 909 + 16*sin(x*.013) - 13*sin(x*.005) + 3*sin(x*.059)
        ridges.append((round(y + noise.uniform(-1.3, 1.3)),
                       round(941 - 21*sin(x*.008) + 6*sin(x*.036) + noise.uniform(-1, 1)),
                       round(967 + 20*sin(x*.009) + 4*sin(x*.028) + noise.random())))
    for y in range(H):
        r, g, b = ramp(y, stops)
        row = bytearray()
        for x, (far, mid, near) in enumerate(ridges):
            if y >= near:
                row += b"\x07\x09\x0e"
            elif y >= mid:
                row += b"\x13\x19\x25"
            elif y >= far:
                row += b"\x35\x41\x56"
            else:
                d = hypot(x-CX, y-CY) - RADIUS
                grain = noise.random() * 4 - 2
                if d < 0:
                    row += b"\xff\xff\xfa"
                else:
                    halo = 0.65*exp(-d/138) + 0.21*exp(-d/27) + 0.14*exp(-d/4)
                    row += rgb(r + (255-r)*halo + grain, g + (250-g)*halo + grain,
                               b + (252-b)*halo + grain)
        start = y*STRIDE + 1
        field[start:start+3*W] = row
    return field


def moon_rows():
    """An antialiased silhouette. Each row is reused at every frame position."""
    radius = 135
    face = rgb(6, 10, 19)
    for v in range(-radius, radius + 1):
        width = sqrt(radius**2 - v*v)
        cut = int(width)
        yield v, cut, width - cut, face * (2 * cut)


def chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data +
            struct.pack(">I", zlib.crc32(tag + data)))


def frames():
    """Send a stream of compressed RGB frames to an in-memory FFmpeg pipe."""
    plate = sky()
    rows = list(moon_rows())
    header = (b"\x89PNG\r\n\x1a\n"
              + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)))
    stream = bytearray()
    for n in range(72):
        frame = plate.copy()
        cx, cy = CX + 5*(n-36), CY + 5 - round((n-36)*.35)
        for v, w, coverage, body in rows:
            left = (cy+v)*STRIDE + 1 + (cx-w)*3
            right = left + len(body)
            frame[left:right] = body
            for x in (left-3, right):
                for j, val in enumerate((6, 10, 19)):
                    frame[x+j] = round(coverage*val + (1-coverage)*plate[x+j])
        stream.extend(header)
        stream.extend(chunk(b"IDAT", zlib.compress(frame, 1)))
        stream.extend(chunk(b"IEND", b""))
    return bytes(stream)


def typography():
    """Fixed captions. No user text or user paths enter the filtergraph."""
    faces = [
        ("C:/Windows/Fonts/seguisb.ttf", "C:/Windows/Fonts/segoeui.ttf"),
        ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf"),
        ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "/System/Library/Fonts/Supplemental/Arial.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
    ]
    filters = ["format=rgb24"]
    for bold, regular in faces:
        if not all(Path(p).is_absolute() and Path(p).is_file() for p in (bold, regular)):
            continue

        def label(font, text, y, size):
            font = font.replace(":", r"\:")
            filters.append(f"drawtext=fontfile='{font}':text='{text}':fontsize={size}"
                           f":x=(w-text_w)/2:y={y}:fontcolor=white")

        label(bold, "Solar eclipse", 125, 80)
        label(regular, "The Moon passes", 1024, 47)
        label(regular, "in front of the Sun.", 1090, 47)
        break
    else:
        # Keep the demo measurable on a minimal system without fonts.
        for i in range(15):
            height = 28 + int(94 * sin(i * 3.14159265 / 14))
            filters.append(f"drawbox=x={84+38*i}:y={1150-height}:w=22:h={height}"
                           ":color=white:t=fill")
    return ",".join(filters)
