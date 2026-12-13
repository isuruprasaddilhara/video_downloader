"""Draw the app icon and write icon.ico / icon.png.

Pure standard library - no Pillow needed. Shapes are rendered with 4x/8x
supersampling for clean anti-aliased edges, then packed into a multi-size ICO
(BMP entries for the small sizes, PNG entries for 128/256 so the file stays
small). Re-run this if you want to tweak the design:

    py make_icon.py
"""

import os
import struct
import zlib

SIZES = [16, 24, 32, 48, 64, 128, 256]

# Catppuccin-ish palette already used by app.py.
BG_TOP = (180, 190, 254)      # #b4befe
BG_BOTTOM = (137, 180, 250)   # #89b4fa
ARROW = (17, 17, 27)          # #11111b

HERE = os.path.dirname(os.path.abspath(__file__))


# --------------------------------------------------------------- geometry
def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def in_rounded_rect(x, y, x0, y0, x1, y1, r):
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    cx = _clamp(x, x0 + r, x1 - r)
    cy = _clamp(y, y0 + r, y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def in_triangle(x, y, a, b, c):
    def side(p, q):
        return (q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0])

    d1, d2, d3 = side(a, b), side(b, c), side(c, a)
    has_neg = d1 < 0 or d2 < 0 or d3 < 0
    has_pos = d1 > 0 or d2 > 0 or d3 > 0
    return not (has_neg and has_pos)


def is_arrow(x, y, tray=True):
    """Download glyph: shaft + head, plus a tray when there is room.

    Below 32 px the tray is only a pixel or two tall and turns into a smudge,
    so small sizes get a chunkier arrow with no tray instead.
    """
    if not tray:
        if 0.400 <= x <= 0.600 and 0.120 <= y <= 0.480:
            return True
        return in_triangle(x, y, (0.500, 0.830), (0.180, 0.460), (0.820, 0.460))

    if 0.415 <= x <= 0.585 and 0.155 <= y <= 0.470:
        return True
    if in_triangle(x, y, (0.500, 0.700), (0.235, 0.450), (0.765, 0.450)):
        return True
    return in_rounded_rect(x, y, 0.245, 0.755, 0.755, 0.845, 0.033)


def render(size):
    """Return RGBA bytes for one square size, top-down."""
    ss = 8 if size <= 32 else 4
    samples = ss * ss
    tray = size >= 32
    out = bytearray(size * size * 4)

    for py in range(size):
        for px in range(size):
            r_acc = g_acc = b_acc = a_acc = 0.0
            for sy in range(ss):
                ny = (py + (sy + 0.5) / ss) / size
                for sx in range(ss):
                    nx = (px + (sx + 0.5) / ss) / size
                    if not in_rounded_rect(nx, ny, 0.0, 0.0, 1.0, 1.0, 0.20):
                        continue
                    if is_arrow(nx, ny, tray):
                        r, g, b = ARROW
                    else:
                        t = ny
                        r = BG_TOP[0] + (BG_BOTTOM[0] - BG_TOP[0]) * t
                        g = BG_TOP[1] + (BG_BOTTOM[1] - BG_TOP[1]) * t
                        b = BG_TOP[2] + (BG_BOTTOM[2] - BG_TOP[2]) * t
                    r_acc += r
                    g_acc += g
                    b_acc += b
                    a_acc += 1.0
            alpha = a_acc / samples
            i = (py * size + px) * 4
            if alpha <= 0:
                continue
            # Un-premultiply so transparent edges don't fringe to black.
            out[i] = int(round(r_acc / a_acc))
            out[i + 1] = int(round(g_acc / a_acc))
            out[i + 2] = int(round(b_acc / a_acc))
            out[i + 3] = int(round(alpha * 255))
    return bytes(out)


# ------------------------------------------------------------------- PNG
def png_bytes(size, rgba):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    for y in range(size):
        raw.append(0)  # filter: none
        raw += rgba[y * size * 4:(y + 1) * size * 4]
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


# ------------------------------------------------------------------- ICO
def dib_bytes(size, rgba):
    """32-bit bottom-up DIB plus the AND mask ICO expects."""
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0,
                         size * size * 4, 0, 0, 0, 0)
    pixels = bytearray()
    for y in range(size - 1, -1, -1):
        row = rgba[y * size * 4:(y + 1) * size * 4]
        for x in range(size):
            r, g, b, a = row[x * 4:x * 4 + 4]
            pixels += bytes((b, g, r, a))
    mask_row = (size + 31) // 32 * 4
    return header + bytes(pixels) + b"\x00" * (mask_row * size)


def build_ico():
    entries = []
    for size in SIZES:
        rgba = render(size)
        if size >= 128:
            data = png_bytes(size, rgba)
        else:
            data = dib_bytes(size, rgba)
        entries.append((size, data))
        print(f"  {size:>3}x{size:<3} {len(data):>7} bytes")

    header = struct.pack("<HHH", 0, 1, len(entries))
    offset = len(header) + 16 * len(entries)
    directory = b""
    for size, data in entries:
        directory += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset
        )
        offset += len(data)
    return header + directory + b"".join(data for _, data in entries)


def main():
    ico = build_ico()
    with open(os.path.join(HERE, "icon.ico"), "wb") as fh:
        fh.write(ico)

    big = render(256)
    with open(os.path.join(HERE, "icon.png"), "wb") as fh:
        fh.write(png_bytes(256, big))

    print(f"icon.ico  {len(ico)} bytes")
    print("icon.png  256x256")
    print(f"written to {HERE}")


if __name__ == "__main__":
    main()
