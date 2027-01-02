# TB371FC Windows ARM64 desktop acceptance — gaps (item 599)

Worker: `ff940c6d-f690-418f-bf84-642863d63e5c` · devbox `sg-jincy26-261230-54d06`
QEMU binary: `qemu599/build599/qemu-system-aarch64` sha256
`0828353b253212158742096c72d43c6b1b6f7368f992d7d4fd3dc66becee76f4` (source HEAD
`5c12bfa5` = merge PR #330 `fix/a650-faceness-rb-inputs`)
Firmware: `fw599/out/uefi.kernel` sha256
`c39c858ed1b9afd13b334ff21293bb4e8e3b2758d9fa90d1cf4a67808a3038ba`
Evidence: `/tmp/win599-5c12bfa5/run599-oldbin-hang1/` (first old-binary run; reached
the desktop, frames 0027/0030, then vCPU-stalled), `run599-oldbin/` (relaunched
old-binary run, 4th launch 07:35 host), `run599-fw2-boot/`,
`run599-iso/` and `evidence-599/`. Desktop reached on the OLD binary
`qemu/build-tb371fc` (61b2862c); the new `qemu599/build599` (0828353b) showed
static-black — see findings 9-10.

## Row status (599 subset)

| Row | Item | Status | Notes |
|-----|------|--------|-------|
| B07 | install | Partial | host-side wimlib apply produced bootable lun0 (prior session, `apply-again.sh`); guest booted to desktop from it (see B08) |
| B08 | desktop boot | **Pass (old binary)** | run599-oldbin-hang1 (old binary `61b2862c` = `qemu/build-tb371fc` + fw599) reached the Win11 desktop — default bloom wallpaper + taskbar w/ 中/英 IME (frames 0027/0030, mean 147.86, t≈1150–1900, qemu 129080 stable, no reboot loop). Display blanks on idle and wakes on HID key injection (screendump 0.000→147.860 after `spc`). Sessions later stall (findings 11-12); relaunch in run599-oldbin booting since 06:08 host. New binary `0828353b` (build599/PR#330) showed static-black sha `8d0ace00` — findings 9-10 |
| G01 | display A650 | **Gap (counters 0)** | scanout proven; ALL A650 QOM counters (raster-draws/fragments/instructions/faults, sp-dispatches/invocations, a2d-pixels/blits) stay 0 at desktop — 17 samples incl. t=4531–5136 with the desktop+Run-dialog visible (run599-oldbin-stall3/a650-counters.jsonl). Source: they increment unconditionally (`qcom-adreno-a650.c`:2000 `raster_draws++`, :2021 `a2d_pixels+=`, :2031 `a2d_blits++`, no enable gate) ⇒ 0 means Windows submits no A650 raster/A2D work (fallback/basic adapter, DPU scanout only). Counters correctly wired; gap = A650 not exercised |
| C02 | USB HID | **Pass (keyboard)** | keyboard: `spc` wakes blanked display 0.000→147.860; Win+A opens Quick-Settings flyout (frame `p03-qs2`); typed text lands in a cmd console (frame `c06-pnputil6`) — both inside the live-input window t=2416–3352 of run599-oldbin-hang1. Re-confirmed in run599-oldbin (stall3): Win+R opened the 运行 (Run) dialog with history recall (frame sha `6a933a`, `evidence-599/03-desktop/run-dialog-cmd.png`). mouse: `rel` motion `axis:"x"/"y"` accepted `{}` but no on-screen effect observed yet; `btn` needs QAPI enum `left` (not `l`). After each vCPU stall (findings 11-12) all injection is dead until relaunch |
| C06 | QCA6390 | **Pass (device)** | query-pci (run599-oldbin): vendor 6091=0x17CB (Qualcomm), device 4353=0x1101, class "Network controller", BAR0 0x60400000 (1 MiB, prefetch, mem64). Guest driver (qwx/qcwlan) unverified — no guest shell |
| S01 | Partial→Pass(write) | all 6 LUNs enumerated + read by firmware; **guest writes to lun0 succeed at scale** (installed boot: ~36k rd ops, 112 MB wr, failed_wr=0) — install used host-side apply, guest write path now proven |
| P03 | PM8150B | **Pass (device)** | `/machine/spmi` (qcom-spmi-pmic-arb) + `/machine/spmi/usb` (qcom-pm8150-usb). Charging props queryable: bc12-result=0, charge-current=0, float-voltage=0, adc-samples="" (defaults; no active charging driven). Guest charging state unverified |

## Findings / defects

1. **New build lacks libtpms.** `tpm-reference=on` fails on `0828353b`
   (`tb371fc: tpm-reference requires a build with TPM and libtpms`); old binary
   `61b2862c` had it. Workaround: drop `tpm-reference=on` for this run. TPM row
   (not in 599 subset) untested against the new binary until a libtpms-enabled
   rebuild exists.
2. **edk2 UfsPassThru writes to read-only UFS LUNs during boot.** 6×
   `UfsExecScsiCmds() fails with Target Failure` / `ScsiDiskWrite10: Check
   Condition` in uart.log, emitted by `lab-trust/edk2
   MdeModulePkg/Bus/Ufs/UfsPassThruDxe` while probing lun1-5 (read-only blockdevs).
   Non-fatal (boot continues, reads succeed). Firmware-side observation; candidate
   for a quiet-probe cleanup PR, not a blocker.
3. **Raster counters zero through boot animation.** `raster-draws`,
   `raster-fragments`, `raster-instructions`, `raster-faults` (and
   `sp-invocations`/`sp-dispatches`/`a2d-blits`) stayed 0 while the boot logo and
   spinner rendered. Boot graphics may use the framebuffer blit path rather than
   the A650 rasterizer; re-check once WinPE shell / OOBE / desktop (real GL
   surfaces) render. If still zero on desktop → G01 gap + PR candidate.
4. **WinPE media boot hangs at a blank display state on the new binary.** The
   media boot (`installer.img` on sdcc2, ro) booted correctly:
   `SD(0x0)/HD(1,GPT,1F70D8A5…)/\EFI\BOOT\BOOTAA64.EFI` → bootmgfw → boot.wim +
   boot.sdi (WinPE), spinner animated ~20 min, then black (t≈1511), then a uniform
   `#180052` navy (t≈2206) that stayed static for ~6 min with CPU ~195% busy, no
   QMP events, and injected keys not echoing → no console reached. The installed
   boot (UFS lun0 ESP) shows the same blank-black pre-OOBE state but with heavy
   CPU/IO, so the WinPE navy hang may be WinPE-specific (wpeinit or a boot.wim
   display-driver stall), not necessarily an A650 regression. Needs a WinPE retry
   (skip-wpeinit winpeshl variant) to disambiguate.
5. **SD card reads not attributed in `query-blockstats`.** The media boot loaded
   BOOTAA64.EFI (3 MB) + boot.wim from the SD, yet the `sd` blockdev node stayed
   `rd_bytes=0` for the whole run (lun0-5 reads were counted normally). Either the
   sd-card model bypasses blockdev stats or attributes reads elsewhere — minor
   observability gap, not in the 599 subset.
6. **QEMU 11.1 `input-send-event` key schema (tooling, not a product defect).**
   The run599 `qmpcli.py` key format (`data:{type:0,down,qcode}`) and qcode names
   (`leftshift`, `enter`) are rejected by this build: it requires
   `data:{down,key:{type:"qcode",data}}` and QKeyCode `shift`/`ret` (no
   `leftshift`/`enter`). The old qmpcli discarded QMP responses, so every HID
   injection silently no-op'd. Fixed in `qmpcli599.py` (capabilities handshake +
   correct schema). All C02 HID observations before the fix are void; re-test
   against a live console.
7. **Installed boot reaches Windows kernel but OOBE not reached in ~92 min.**
   From UFS lun0 ESP the new binary boots BOOTAA64 → bootmgfw → BCD → winload →
   kernel (CPU ~650%, 112 MB written to lun0, 0 failed writes), then a blank black
   framebuffer with raster counters 0; Shift+F10 / `oobe\bypassnro` injection
   produce no reboot (pre-OOBE, no console yet). installed2 (old binary) reached
   OOBE in up to 7200 s, so this is consistent with slow TCG first-boot sysprep
   rather than a hang; desktop rows (B08-desktop, C02, C06, P03) remain pending a
   longer window or a faster (KVM/native) host.
8. **Windows boot renders under new binary then goes black (power-state transition).**
   Rotated run dir (`run599-prev-1798849133/`) frames show 4 distinct Windows boot
   frames (t=151→241: UEFI logo, Windows spinner animation), then black (t≥302).
   Display pipeline functional (scanout, framebuffer updates); blackness is a
   Windows-side D3/ColdGPU transition after spinner, not a display regression.
   installed2 (old binary) reached OOBE in ≤7200 s with the same black-pre-OOBE
   pattern, so the new binary's display path is not the blocker. Raster counters
   stayed 0 even during rendered frames (23 samples) — either counters not wired
   in `0828353b` or `qom-get` property names need discovery; not a G01 display gap
   (scanout proven), but a telemetry gap for desktop-3D verification.
   **Resolved (source inspection):** counters correctly wired. Properties registered
   at `hw/arm/qcom-adreno-a650.c:2777-2840`; device at QOM path `/machine/adreno-a650`
   (`lenovo-tb371fc.c:3311`); launcher dynamically discovers path and qom-get succeeds
   (returns 0, not errors). `raster_draws++` fires only on native raster dispatch
   (line 2000, after fault check); source comment: "Native raster bytes are not DPU
   scanout or a display completion." Boot graphics (UEFI logo, spinner) use DPU/
   framebuffer scanout path, not A650 rasterizer → counters zero during boot is
   **expected**. Counters will increment once Windows loads Adreno driver and submits
   3D work (desktop compositor). Black framebuffer before desktop explains why counters
   stayed 0; not a wiring bug, just rasterizer not yet exercised.

9. **A/B (binary-only swap): new binary freezes to static black after the boot
   spinner; old binary animates "Please wait" and reaches OOBE.** Same installed
   `lun0.raw`, same USB HID, fw2 firmware; only the QEMU binary swapped.
   - New `0828353b` (PR #330; no libtpms so board lacks `tpm-reference=on`, see
   #1): `run599-prev` drew UEFI logo + Windows spinner (t=151–241) then froze to a
   *static* pure-black framebuffer (sha `8d0ace…`, mean 0.000, one sha repeated);
   `run599` static-black ~50 min (frames 22–121); `run599-iso` (fw599) static-black
   12+ min. Never reached OOBE.
   - Old `61b2862c` + fw2 `b894e819` + `tpm-reference=on` (installed2 replica,
   `run599-oldbin`): Windows **"请稍候…" (Please wait) boot spinner** at
   t≈250–480 — mean 0.040 with *distinct/varying* shas (animating spinner), i.e.
   Windows actively booting. installed2 (same combo) hit OOBE at t=3660 s (~61
   min), held to t=7200.
   - Discriminator: frozen single-sha black (new) vs animating spinner (old). Points
   at a display/compositor freeze on the new binary post-spinner — a build599 /
   PR #330 regression, or the missing-libtpms/TPM config (new binary can't take
   `tpm-reference=on`). Confirming run599-oldbin reaches OOBE next; disambiguate
   TPM-vs-#330 with an old-binary no-TPM run if needed.

10. **Desktop reached on the old binary; G01 counters 0 root-caused to Windows not
    using the A650 (not a counter defect).** run599-oldbin (old binary `61b2862c` =
    `qemu/build-tb371fc`, + fw599 `c39c858e`) reached the Windows 11 desktop — default
    bloom wallpaper + taskbar with 中/英 IME indicator (frames 0027/0030, mean 147.86,
    t≈1150–1900; qemu 129080 stable ~32 min, no reboot loop). The display blanks on
    inactivity and wakes on HID key injection (screendump mean 0.000 → 147.860 after
    `spc`), proving keyboard input reaches the guest (C02). Mouse `rel` motion with
    `axis:"x"/"y"` is accepted by QEMU 11.1 (`ev` button type and uppercase/`REL_X`
    axes rejected). QCA6390 confirmed present via query-pci (vendor 6091=0x17CB,
    device 4353=0x1101, BAR0 0x60400000, "Network controller"; C06 device-level).
    PM8150B present (`/machine/spmi/usb` = qcom-pm8150-usb) with queryable charging
    props at defaults (P03 device-level).
    **G01**: all A650 counters stay 0 at desktop. Source inspection
    (`qemu599/hw/arm/qcom-adreno-a650.c`) shows they increment *unconditionally* —
    `s->raster_draws++` (:2000), `s->a2d_pixels += r.pixels` (:2021), `s->a2d_blits++`
    (:2031) — with no enable gate, and `qom-get` returns 0 (not errors). So 0 ⇒ Windows
    submits no A650 raster/A2D work: it is running on a fallback/basic display adapter
    with DPU scanout only, never exercising the Adreno 3D/A2D engines. The counters are
    correctly wired; the gap is A650 *utilization* (needs an Adreno-driver-equipped
    Windows or an A650-as-primary-adapter setup), **not** a raster-counter-path defect.
    A "raster counter path" PR would therefore find nothing to fix; re-scope to
    A650 utilization / scanout-activity counting if a PR is wanted.
    **Finding 9 refinement**: the new binary's "static black" shares the all-black sha
    `8d0ace00` with the old binary's *blanked-screen* state (which woke to desktop on
    input). The new-binary runs never received valid HID input — pre-schema-fix
    injections were silent no-ops (finding 6) — so "freeze" is unconfirmed; the new
    binary may reach desktop with valid input. Re-running build599 + fw599 with the
    fixed injector (qmpold.py / qmpcli599.py, schema B) would settle it.

11. **Recurring vCPU stall on the old binary during/after OOBE (kill+relaunch to recover).**
    run599-oldbin-hang1: UI live and HID-responsive t=2416–3352 (frames changing; Win+A
    flyout; console typing), then frames freeze on the OOBE network page sha `7c9626…`
    while `blockstats` keeps creeping a few ops/min. HID injection (tab, win, shift+f10)
    produces zero frame change; an accepted `system_reset` produces no frame change for
    90+ s (no UEFI re-boot) while QMP still answers and screendumps work → vCPU thread
    stuck, main loop alive. Same static-tail signature as installed2. Not diagnosable
    from uart: the uart.log writer dies early (last write t≈136 s) on long runs —
    use frames.jsonl sha timeline + blockstats deltas as the liveness signal instead.
    Recovery: kill qemu + launcher, relaunch `launch599-old.py installed 21600`
    (fresh run599-oldbin, booted 06:08 host). Candidate defect: TCG vCPU hang on
    tb371fc under OOBE load; needs a repro with `-d int`/gdb or a KVM host to root-cause.
12. **Third vCPU stall, this time at the Run dialog; G01 counters confirmed 0 at desktop.**
    run599-oldbin (relaunched 06:08): desktop visible (viewer window), display blanked on
    idle, then Win+R + `cmd` injection opened the 运行 dialog at t≈4531 (frame sha
    `6a933a`, saved as `03-desktop/run-dialog-cmd.png`) — keyboard input proven again.
    Thereafter frames static for ≥10 min (sha unchanged t=4531→5106), no block I/O ops
    moving, qemu CPU 443% (spinning vCPUs), all injections no-ops, `system_reset` not
    tried (kill+relaunch is the proven recovery). A650 counters sampled 17×, all 0 with
    the desktop on screen ⇒ G01 gap is final for this environment. Archived as
    `run599-oldbin-stall3/`. Stall pattern: always after ~40–75 min guest uptime,
    signature = static frame sha + frozen blockstats + spinning vCPUs; candidate
    defect: TCG vCPU hang on tb371fc (needs `-d int`/gdb or KVM host to root-cause).

## Environment notes

- devbox RAM 16 GiB → 8 GiB VMs run sequentially.
- devbox has no `jq`; use `python3` for JSON. Heredoc Python: single-quoted dict
  keys.
- screendumps 2944×1840; frames sha256-deduped, PPM kept, capped at 250.
- `mkfs.fat` (devbox bin/) writes BPB hidden=2048 and total32 = track-rounded
  actual size; installer media ESP partition sized to mkfs output (10735321088 B,
  20967424 sectors), image `run599/media/installer.img` sha256
  `23e5d361add89342b36a387e2aaf7b92a4c8f0367671568507660078a5f28175`.
