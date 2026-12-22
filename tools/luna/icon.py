"""Mod icons for the in-game Mods screen (plan phase 7b).

At install, a mod's manifest "icon" (a PNG) becomes two files in the
installed mod's folder:

  .luna/icon.swf   the icon movie: assets/icon.swf as-is (made by the ReLunacy
                   UI editor, UiMovies.ImageMovie, ReLunacy a6a422c). One frame,
                   one external image "icon.tga" next to it, 64x64.
  .luna/icon.tga   the PNG fitted into 64x64 (aspect kept, transparent
                   padding): TGA type 2, 32 bpp BGRA, top-left origin,
                   descriptor 0x28, no ID or colour map: 18 + 64*64*4 bytes.
                   Same format as the game's own key_*.tga.tga images.

Pure Python (zlib only), so it runs wherever luna.py does.
"""

from __future__ import annotations

import math
import pathlib
import struct
import zlib

SIZE = 64
TEMPLATE = pathlib.Path(__file__).resolve().parent / "assets" / "icon.swf"
OUT_DIR = ".luna"


class IconError(Exception):
    pass


# ---- PNG -------------------------------------------------------------------

def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def read_png(data: bytes) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    """(width, height, RGBA pixels row by row). 8- and 16-bit, all colour
    types, palette with tRNS, bit depths 1/2/4 for grey and palette. Not
    interlaced images."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise IconError("not a PNG file")
    pos, idat, palette, trns = 8, bytearray(), None, None
    width = height = depth = ctype = interlace = None
    while pos + 8 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        body = data[pos + 8:pos + 8 + length]
        if len(body) != length:
            raise IconError("truncated PNG")
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = [tuple(body[i:i + 3]) for i in range(0, len(body) - 2, 3)]
        elif kind == b"tRNS":
            trns = body
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    if width is None:
        raise IconError("PNG without IHDR")
    if interlace:
        raise IconError("interlaced PNG: save it without interlacing")
    if not 0 < width <= 4096 or not 0 < height <= 4096:
        raise IconError(f"PNG size {width}x{height} out of range")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(ctype)
    if channels is None or depth not in (1, 2, 4, 8, 16) or (depth < 8 and ctype not in (0, 3)) \
            or (depth == 16 and ctype == 3):
        raise IconError(f"unsupported PNG (colour type {ctype}, bit depth {depth})")
    if ctype == 3 and palette is None:
        raise IconError("palette PNG without PLTE")
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as exc:
        raise IconError(f"PNG data: {exc}") from None

    bits = channels * depth
    stride = (width * bits + 7) // 8
    bpp = max(1, bits // 8)
    if len(raw) < (stride + 1) * height:
        raise IconError("truncated PNG data")
    rows, prev = [], bytearray(stride)
    for y in range(height):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 0xFF
            elif f == 2:
                line[i] = (line[i] + b) & 0xFF
            elif f == 3:
                line[i] = (line[i] + ((a + b) >> 1)) & 0xFF
            elif f == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 0xFF
            elif f != 0:
                raise IconError(f"bad PNG filter {f}")
        rows.append(line)
        prev = line

    def samples(line: bytearray) -> list[int]:
        if depth == 8:
            return list(line)
        if depth == 16:
            return [line[i] for i in range(0, len(line), 2)]   # high byte
        out, mask = [], (1 << depth) - 1
        for byte in line:
            for shift in range(8 - depth, -1, -depth):
                out.append((byte >> shift) & mask)
        return out

    grey_trns = struct.unpack(">H", trns[:2])[0] if (trns and ctype == 0 and len(trns) >= 2) else None
    rgb_trns = struct.unpack(">HHH", trns[:6]) if (trns and ctype == 2 and len(trns) >= 6) else None
    scale = 255 // ((1 << depth) - 1) if depth < 8 else 1
    pixels: list[tuple[int, int, int, int]] = []
    for line in rows:
        s = samples(line)
        for x in range(width):
            v = s[x * channels:(x + 1) * channels]
            if ctype == 3:
                if v[0] >= len(palette):
                    raise IconError("palette index out of range")
                r, g, b = palette[v[0]]
                a = trns[v[0]] if trns and v[0] < len(trns) else 255
            elif ctype == 0:
                r = g = b = v[0] * scale
                a = 0 if grey_trns is not None and v[0] == (grey_trns >> (8 if depth == 16 else 0)) else 255
            elif ctype == 4:
                r = g = b = v[0]
                a = v[1]
            elif ctype == 2:
                r, g, b = v
                a = 0 if rgb_trns is not None and tuple(t >> (8 if depth == 16 else 0) for t in rgb_trns) == (r, g, b) else 255
            else:
                r, g, b, a = v
            pixels.append((r, g, b, a))
    return width, height, pixels


# ---- fit and TGA -------------------------------------------------------------

def fit(width: int, height: int, pixels: list[tuple[int, int, int, int]], size: int = SIZE):
    """size x size RGBA: the image scaled to fit (aspect kept), centred,
    transparent around. Box filter with premultiplied alpha when shrinking,
    nearest pixel when growing."""
    scale = min(size / width, size / height)
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    ox, oy = (size - w) // 2, (size - h) // 2
    out = [(0, 0, 0, 0)] * (size * size)
    for ty in range(h):
        y0, y1 = ty * height / h, (ty + 1) * height / h
        for tx in range(w):
            x0, x1 = tx * width / w, (tx + 1) * width / w
            sr = sg = sb = sa = 0.0
            area = 0.0
            for sy in range(int(y0), min(height, max(int(y0) + 1, math.ceil(y1)))):
                wy = min(y1, sy + 1) - max(y0, sy)
                if wy <= 0:
                    continue
                for sx in range(int(x0), min(width, max(int(x0) + 1, math.ceil(x1)))):
                    wx = min(x1, sx + 1) - max(x0, sx)
                    if wx <= 0:
                        continue
                    r, g, b, a = pixels[sy * width + sx]
                    wgt = wx * wy
                    sa += a * wgt
                    sr += r * a * wgt
                    sg += g * a * wgt
                    sb += b * a * wgt
                    area += wgt
            if area == 0 or sa == 0:
                continue
            alpha = sa / area
            out[(oy + ty) * size + ox + tx] = (round(sr / sa), round(sg / sa), round(sb / sa), round(alpha))
    return out


def tga(pixels: list[tuple[int, int, int, int]], size: int = SIZE) -> bytes:
    """Uncompressed 32-bit TGA, top-left origin, 8 alpha bits (descriptor 0x28)."""
    header = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, size, size, 32, 0x28)
    body = bytearray()
    for r, g, b, a in pixels:
        body += bytes((b, g, r, a))
    return header + bytes(body)


def write_icon(png_path: pathlib.Path, mod_dir: pathlib.Path) -> pathlib.Path:
    """Writes <mod_dir>/.luna/icon.swf and icon.tga from the PNG; returns the
    .swf path."""
    try:
        data = png_path.read_bytes()
    except OSError as exc:
        raise IconError(f"{png_path}: {exc.strerror}") from None
    w, h, px = read_png(data)
    out = mod_dir / OUT_DIR
    out.mkdir(exist_ok=True)
    (out / "icon.tga").write_bytes(tga(fit(w, h, px)))
    swf = out / "icon.swf"
    swf.write_bytes(TEMPLATE.read_bytes())
    return swf
