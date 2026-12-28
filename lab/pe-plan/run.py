#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Compare a locally built Windows ARM64 planner with Sosetta and native A64."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess as sp

HERE = Path(__file__).resolve().parent
REVISION = "f8b9c4d4c13900286994e7a168d51501c75c21f4"
CPUS = ("max", "cortex-a55", "cortex-a76")


def pe_text(image):
    """Accept only our single-section ARM64 DLL with win_plan at the first byte."""
    pe = struct.unpack_from("<I", image, 60)[0]
    sig, machine, sections, opt_len, flags = struct.unpack_from("<4sHH12xHH", image, pe)
    opt = pe + 24
    table = opt + opt_len
    name, size, rva, raw_size, offset = struct.unpack_from("<8sIIII", image, table)
    if (sig != b"PE\0\0" or machine != 0xaa64 or sections != 1 or not flags & 0x2000
            or opt_len != 240 or image[opt:opt+2] != b"\x0b\x02" or name != b".text\0\0\0"
            or not size or size > raw_size or rva % 4096 or offset + raw_size > len(image)):
        raise ValueError("unexpected PE32+ DLL layout")
    directories = opt + 112
    export = struct.unpack_from("<I", image, directories)[0]
    if not rva <= export <= rva + size - 40:
        raise ValueError("missing PE export directory")
    for index in (1, 5, 13):  # imports, base relocations and delay imports
        if struct.unpack_from("<Q", image, directories + 8 * index)[0]:
            raise ValueError("expected a self-contained DLL")
    text = image[offset:offset+size]
    count, names, funcs, nt, ot = struct.unpack_from("<5I", text, export - rva + 20)
    if any(ptr < rva or ptr >= rva + size for ptr in (nt, funcs, ot)):
        raise ValueError("export tables outside .text")
    label = struct.unpack_from("<I", text, nt - rva)[0]
    entry = struct.unpack_from("<I", text, funcs - rva)[0]
    if (count != 1 or names != 1 or entry != rva or label < rva
            or text[label-rva:label-rva+9] != b"win_plan\0"
            or struct.unpack_from("<H", text, ot - rva)[0]):
        raise ValueError("expected the sole export win_plan at section start")
    return text


def payloads(samples, out):
    """Generate static assembler inputs from the matched PE results."""
    cases, bodies, words = [], [], set()
    while samples:
        word, meta = struct.unpack_from("<II", samples)
        length, feature = meta & 255, meta >> 8
        if feature not in (6, 7) or not 1 <= length <= 48 or word in words:
            raise ValueError("invalid sample")
        words.add(word)
        code = struct.unpack_from(f"<{length}I", samples, 8)
        samples = samples[8+4*length:]
        i = len(cases)
        cases.append(f"OP({i}, {word:#010x}, {feature})\n")
        bodies.append(f"payload native_{i}, {word:#010x}\n")
        bodies.append(f"payload translated_{i}, " + ", ".join(f"{x:#010x}" for x in code) + "\n")
    if len(cases) != 693 or 0x6f707800 not in words:
        raise ValueError("missing samples")
    (out / "cases.inc").write_text("".join(cases))
    (out / "payloads.inc").write_text("".join(bodies))


def run(root, out):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)

    def call(*argv, **kwargs):
        sp.run(argv, cwd=out, check=True, timeout=180, **kwargs)

    inc = root / "crates/sosetta-rt/include"
    flags = ["-O2", "-Wall", "-Wextra", "-Werror", "-I", inc]
    call("clang", "--target=aarch64-pc-windows-msvc", "-ffreestanding", "-fno-builtin",
         "-fno-stack-protector", "-fno-unwind-tables", *flags, "-c", HERE / "planner.c", "-o", "plan.obj")
    call("lld-link", "/machine:arm64", "/dll", "/noentry", "/nodefaultlib", "/dynamicbase", "/timestamp:0",
         "/merge:.rdata=.text", "/out:plan.dll", "plan.obj")
    text = pe_text((out / "plan.dll").read_bytes())
    (out / "pe-text.bin").write_bytes(text)
    cc = ["aarch64-linux-gnu-gcc", "-ffixed-x18", "-static", "-I", out, *flags]
    call(*cc, HERE / "embed.S", HERE / "compare.c", "-o", "plans")
    call("aarch64-linux-gnu-objcopy", "--dump-section", ".peplan=embedded.bin", "plans", "copy")
    if (out / "embedded.bin").read_bytes() != text:
        raise ValueError("linked ELF changed PE bytes")
    print("PE .text", len(text), "bytes", hashlib.sha256(text).hexdigest(), flush=True)

    call("rustc", "--edition=2021", "--crate-name=sosetta_core", "--crate-type=rlib", "-O",
         root / "crates/sosetta-core/src/lib.rs", "-o", "libsosetta_core.rlib")
    call("rustc", "--edition=2021", "-O", "--extern", "sosetta_core=libsosetta_core.rlib",
         HERE / "reference.rs", "-o", "reference")
    with (out / "plans.bin").open("wb") as dst:
        call("./reference", stdout=dst)
    for cpu in CPUS:
        print("planner", cpu, flush=True)
        with (out / "plans.bin").open("rb") as src, (out / cpu).open("wb") as dst:
            call("qemu-aarch64", "-cpu", cpu, "./plans", stdin=src, stdout=dst)
        if (out / cpu).read_bytes() != (out / "max").read_bytes():
            raise ValueError(f"different sample bodies on {cpu}")

    payloads((out / "max").read_bytes(), out)
    call(*cc, HERE / "guest.S", HERE / "state.c", "-o", "state")
    with (out / "frames.bin").open("wb") as dst:
        call("qemu-aarch64", "-cpu", "max", "./state", "native", stdout=dst)
    for cpu in CPUS:
        print("state", cpu, flush=True)
        with (out / "frames.bin").open("rb") as src:
            call("qemu-aarch64", "-cpu", cpu, "./state", "translated", stdin=src)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sosetta", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    git = ["git", "-C", args.sosetta]
    if (sp.check_output(git + ["rev-parse", "HEAD"], text=True).strip() != REVISION
            or sp.check_output(git + ["status", "--porcelain"])):
        parser.error(f"use a clean Sosetta checkout at {REVISION}")
    run(args.sosetta.resolve(), args.out.resolve())
