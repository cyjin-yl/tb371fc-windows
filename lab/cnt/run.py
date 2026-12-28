#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build and time the optional EL1 CNT probe in a disposable firmware work tree."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import median
import subprocess as sp

HERE = Path(__file__).resolve().parent
REV = '0092f63fd456960c23ac78a9f3fbda224ac77e2e'
PROBE = '82473efd21f3d14d53b3e9412152fc15a9b332de85ae3056ecd94eb64e75fdea'
SAMPLE = re.compile(r'TB-CNT EL1 emulated=([1-9]\d*) lowered=([1-9]\d*) hz=([1-9]\d*) sum=524448')


def generate(cli):
    result = json.loads(sp.check_output(
        [cli, 'lower', '--target', 'sm8250-kryo585', '--site-va', '0x1008',
         '--pool-va', '0x1020', '--pool-bytes', '4096'], input=b'0xdac01c63\n'))
    island, rule = result['island'], result['lowering']
    words = island['words']
    if (result['word'] != '0xdac01c63' or rule['rule'] != 'cnt' or
            rule['strategy'] != 'scalar_swar' or island['island_va'] != '0x1020' or
            island['site_word'] != '0x14000006' or len(words) != 14 or
            words[:-1] != rule['words'] or words[-1] != '0x17ffffee' or
            any(not re.fullmatch(r'0x[0-9a-f]{8}', word) for word in words)):
        raise ValueError('unexpected CNT island layout')
    site = island['site_word']
    body = ''.join(f'.inst {word}\\n' for word in words)
    return f'#define CNT_SITE ".inst {site}\\n"\n#define CNT_ISLAND "{body}"\n'


def build(args):
    probe = args.work / 'msm/Platform/Lenovo/sm8250/tb371fc-min/Probe'
    source = probe / 'Probe.c'
    if hashlib.sha256(source.read_bytes()).hexdigest() != PROBE:
        raise ValueError('expected the unmodified fd8780dc handoff probe')
    git = ['git', '-C', args.sosetta]
    if sp.check_output(git + ['rev-parse', 'HEAD'], text=True).strip() != REV:
        raise ValueError(f'expected Sosetta {REV}')
    generated = generate(args.sosetta / 'target/release/sosetta')
    inputs = {'cnt.h': (HERE / 'cnt.h').read_bytes(), 'cnt-generated.h': generated.encode()}
    for name in ('sosetta_rt_jit.h', 'sosetta_rt_emulate.h'):
        inputs[name] = sp.check_output(git + ['show', f'{REV}:crates/sosetta-rt/include/{name}'])
    for name, data in inputs.items():
        with (probe / name).open('xb') as out:
            out.write(data)
    sp.run(['patch', '--batch', '--fuzz=0', '-p0'], cwd=probe,
           input=(HERE / 'probe.patch').read_bytes(), check=True)
    builder = args.work / 'mainline/uefi/build.sh'
    app = args.work / 'Build/tb371fc-min/DEBUG_GCC5/AARCH64/TbHandoff.efi'
    image = args.out / 'cnt.fat'
    with (args.out / 'build.log').open('xb') as log:
        for cmd in (['build', '--qemu', '--keys', args.keys], ['disk', app, image, args.keys]):
            sp.run(['bash', builder, *cmd], env=dict(os.environ, WORK=str(args.work)),
                   stdout=log, stderr=sp.STDOUT, check=True)
    return image


def samples(log):
    lines = log.read_text(errors='replace').splitlines()
    rows = [SAMPLE.fullmatch(line) for line in lines if line.startswith('TB-CNT')]
    if (len(rows) != 5 or not all(rows) or
            not any(line.startswith('Secure Boot: on,') for line in lines) or
            'Starting BOOTAA64.EFI' not in lines or
            'TB-PROBE ACPI SMBIOS3 GOP verified' not in lines or
            'TB-PROBE ExitBootServices runtime variables verified' not in lines):
        raise ValueError(f'incomplete CNT or handoff evidence in {log.name}')
    return [tuple(map(int, row.groups())) for row in rows]


def run(args):
    args.out.mkdir(mode=0o700)
    image = build(args)
    cmd = [args.qemu, '-M', 'tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on',
           '-m', '8192M', '-smp', '8', '-accel', 'tcg', '-display', 'none', '-monitor', 'none',
           '-nodefaults', '-nic', 'none', '-no-reboot', '-serial', 'stdio',
           '-kernel', args.firmware, '-initrd', image]
    rows = []
    for index in range(3):
        log = args.out / f'boot-{index}.log'
        with log.open('xb') as stream:
            sp.run(cmd, stdout=stream, stderr=sp.STDOUT, timeout=90, check=True)
        rows.extend(samples(log))
    emulated, lowered, hz = zip(*rows)
    if len(set(hz)) != 1:
        raise ValueError('timer frequency changed')
    print(f'EL1 TCG, 15 pairs, median ticks at {hz[0]} Hz: emulated={median(emulated)}, '
          f'lowered={median(lowered)}, ratio={median(emulated)/median(lowered):.2f}x')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('work', 'sosetta', 'keys', 'qemu', 'firmware', 'out'):
        parser.add_argument('--' + option, required=True, type=lambda name: Path(name).resolve())
    os.umask(0o077)
    run(parser.parse_args())
