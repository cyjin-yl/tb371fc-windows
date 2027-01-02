#!/usr/bin/env python3
import sys
data = open(sys.argv[1], "rb").read()
pos = 0
def token():
    global pos
    while pos < len(data) and data[pos] in b" \t\r\n":
        pos += 1
    if data[pos:pos + 1] == b"#":
        while pos < len(data) and data[pos:pos + 1] != b"\n":
            pos += 1
        return token()
    s = pos
    while pos < len(data) and data[pos] not in b" \t\r\n":
        pos += 1
    return data[s:pos]
magic = token()
assert magic == b"P6", magic
w = int(token()); h = int(token()); mv = int(token()); pos += 1
rgb = data[pos:]
step = int(sys.argv[2]) if len(sys.argv) > 2 else 4
sw, sh = w // step, h // step
out = bytearray()
for y in range(sh):
    base = (y * step) * w * 3
    for x in range(sw):
        i = base + (x * step) * 3
        out += rgb[i:i + 3]
dst = sys.argv[3] if len(sys.argv) > 3 else "small.ppm"
open(dst, "wb").write(b"P6\n%d %d\n255\n" % (sw, sh) + bytes(out))
print("wrote", dst, sw, "x", sh)