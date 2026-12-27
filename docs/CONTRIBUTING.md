# Contributing to tb371fc-windows

## Before opening a pull request

1. Branch from `main`. Keep one change in its owning directory. Coordinate shared interfaces in an [issue](https://github.com/cyjin-yl/tb371fc-windows/issues) and link prerequisites. For an unmodeled feature, describe the gap in [qemu-tb371fc](https://github.com/cyjin-yl/qemu-tb371fc/issues) with a public source and the observed failure.
2. Identify the board variant and cite the public source, revision, path and applicable terms for each new fact or dependency. Separate measured facts from inferences. Flag conflicts instead of copying values from another Snapdragon board.
3. List checks, exact scope and remaining blockers. Run development, builds and tests on an authorized isolated cloud CPU instance after checking its hostname. Never attach a tablet, pass through a host disk or write to original media. Use a fresh synthetic disk or a disposable overlay over an immutable, authorized input.
4. Link the [matrix](acceptance.md) rows affected. Report offline checks separately. Change a guest result only with evidence from the target machine. Keep unrelated rows unchanged.

## Evidence to retain for a run

Keep a private, access-controlled record with a unique run ID. The public PR
gets a sanitized summary keyed to that ID and row, with enough detail to repeat
the test using independently obtained inputs.

| Record | Required detail |
| --- | --- |
| Build | Repository commits, QEMU fork commit and binary SHA-256, firmware and ACPI revisions, Windows edition, build, architecture and driver versions. Retain input sizes and SHA-256 values privately. |
| Launch | Exact command with private paths replaced by logical names, machine `-M tb371fc`, CPU and RAM configuration, storage topology, firmware settings, device profiles, time limit and initial state. |
| Guest identity | Tie the run ID to fresh guest output, OS build, boot volume and stage. Distinguish the installed OS from deployment media. Reject stale output from a previous overlay or boot. |
| Device | Record the board path, hardware ID, resources, selected driver, start state and problem code. Pair the guest operation with the corresponding board event, data transfer or output. |
| Outcome | Expected and observed values, failure or disconnect control, recovery, elapsed time, guest shutdown or timeout, and which rows remain open. Retain original logs and their digests privately. |

For an installed Windows 11 guest, use an elevated command prompt for a
read-only inventory. Review locally within the guest and redact identifiers
before summarizing results.

```bat
ver
echo %PROCESSOR_ARCHITECTURE%
pnputil /enum-devices /connected /deviceids /services /drivers
pnputil /enum-devices /problem
```

See [PnPUtil flags by version](https://learn.microsoft.com/en-us/windows-hardware/drivers/devtest/pnputil-command-syntax).
Use a native Arm64 shell. Separate [package staging](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/driver-store),
selection, driver start and successful I/O. A clean device list can also mean
the device is missing. Match expected resources against [Windows ACPI tables](https://learn.microsoft.com/en-us/windows-hardware/drivers/bringup/acpi-system-description-tables).
Use [Windows PE](https://learn.microsoft.com/en-us/windows-hardware/manufacture/desktop/winpe-intro?view=windows-11)
only for deployment and recovery. Perform hardware tests in installed Windows.

## Publication and licensing

- Submit original source, documentation and reproducible checks you have the right to publish. Identify any file-specific licenses and preserve attribution and notices. Ask maintainers to resolve uncertain rights before importing material. No project-wide license is implied by the index, QEMU, Linux or another port.
- Link to lawful upstream acquisition instructions. Keep Windows, WinPE, ADK/WDK payloads, firmware, vendor packages, extracted tables of uncertain provenance, images, keys and dumps private. A public download link does not establish permission to redistribute.
- Review the entire patch, commit history, attachments and CI output. Exclude raw logs, screenshots, serials, addresses tied to devices or networks, personal paths, account details, biometric material and credentials. Report sanitized observations and public source links only.
