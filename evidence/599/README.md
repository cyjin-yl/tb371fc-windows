# Run evidence 599 — TB371FC Windows ARM64 desktop acceptance

Run ID: `win599-5c12bfa5` (devbox workspace tag; raw records stay on the devbox).

## Environment

- Devbox: `sg-jincy26-261230-54d06` (Crater, container mode), 16 GiB RAM, TCG-only.
- QEMU (desktop-reaching runs): `qemu/build-tb371fc` sha256 `61b2862c…` (full sha in
  `gaps.md`), firmware `fw599/out/uefi.kernel` sha256
  `c39c858ed1b9afd13b334ff21293bb4e8e3b2758d9fa90d1cf4a67808a3038ba`.
- QEMU (new-build runs): `qemu599/build599/qemu-system-aarch64` sha256
  `0828353b253212158742096c72d43c6b1b6f7368f992d7d4fd3dc66becee76f4` (source HEAD
  `5c12bfa5` = merge PR #330), same firmware.
- Machine: `-M tb371fc,boot-el=1,firmware-framebuffer=on,ufs-enabled=on,sdcc2-reference=on,
  sdcc2-drive=sd,tpm-reference=on`; A650 `sp-backend=cpu`; 8 vCPU TCG, 8192 MiB.
- Guest: Windows 11 ARM64 desktop, installed lun0 via host-side wimlib apply of the
  full ISO `install.wim` (SWM-split media also built; see `scripts/mkmedia599.py`).

Raw records (private): `/tmp/win599-5c12bfa5/` on the devbox — `run599-oldbin-hang1/`
(desktop reached, frames 0027/0030), `run599-oldbin-stall3/` (G01 counter samples at
desktop), `run599-oldbin/` (relaunch), `run599-fw2-boot/`, `evidence-599/`.

## Rows covered (see `gaps.md` for full status)

| Row | Evidence |
|-----|----------|
| B07 install | `gaps.md` B07 row (host-side wimlib apply) |
| B08 desktop boot | `shots/desktop-b08.png` (frame 0027, mean 147.86), `shots/oobe-network.png` |
| C02 USB HID | `shots/run-dialog-c02.png` (Win+R → 运行 dialog), `shots/mouse-move-c02.png`, `shots/guest-shell.png` |
| C06 QCA6390 | `shots/pnputil-net-c06.png`, `shots/c06-live.png` (driver `qcwlan6800sc81`, PCI `VEN_17CB&DEV_1101`) |
| P03 PM8150B | `shots/pnputil-battery-p03.png`, `shots/p03-live.png` (Battery-class enumeration) |
| G01 A650 counters | gap: all QOM counters 0 at desktop (`gaps.md` finding 12; raw `a650-counters*.jsonl` on devbox) |
| S01 UFS | blockstats on lun0 (raw `blockstats.jsonl` on devbox; `scripts/ds599.py` parser) |

## Re-running

`scripts/launch599-old.py {media,installed} <limit-sec>` launches the VM on the
devbox (frames/counters/blockstats watchers included). Attach with
`scripts/qmpcli599.py <input.sock> <framesdir>` (stdin ops: `frame`, `kt`, `kq`,
`hold`, `mouse`, `rel`, `btn`, `raw`). `scripts/watcher599.py` auto-fires the
C02/C06/P03 sweep when a bright stable desktop frame appears.
`scripts/analyze599.py` summarizes frames.jsonl (sha timeline, means);
`scripts/ppm2png.py` converts screendumps.