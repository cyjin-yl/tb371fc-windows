#!/usr/bin/env python3
"""Convert binary PPM (P6, maxval 255) to PNG. Pure stdlib. Usage: ppm2png.py in.ppm out.png"""
import struct
import sys
import zlib


def read_ppm(path):
    with open(path, "rb") as f:
        data = f.read()
    pos = 0

    def token():
        nonlocal pos
        while pos < len(data) and data[pos] in b" \t\r\n":
            pos += 1
        if data[pos:pos + 1] == b"#":
            while data[pos:pos + 1] != b"\n":
                pos += 1
            return token()
        start = pos
        while pos < len(data) and data[pos] not in b" \t\r\n":
            pos += 1
        return data[start:pos]

    magic = token()
    assert magic == b"P6", magic
    w, h = int(token()), int(token())
    maxval = int(token())
    assert maxval == 255, maxval
    pos += 1  # single whitespace after maxval
    assert len(data) - pos == w * h * 3, (len(data) - pos, w * h * 3)
    return w, h, data[pos:]


def chunk(tag, body):
    return struct.pack(">I", len(body)) + tag + body + struct.pack(
        ">I", zlib.crc32(tag + body) & 0xFFFFFFFF)


def main():
    src, dst = sys.argv[1], sys.argv[2]
    w, h, rgb = read_ppm(src)
    raw = bytearray()
    row = w * 3
    for y in range(h):
        raw.append(0)  # filter: none
        raw += rgb[y * row:(y + 1) * row]
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
           + chunk(b"IEND", b""))
    with open(dst, "wb") as f:
        f.write(png)
    print(f"{dst} {w}x{h} {len(png)} bytes")


if __name__ == "__main__":
    main()