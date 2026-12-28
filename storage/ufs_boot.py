"""Boot only from a disposable 4Kn UFS ESP. Never loads a Windows payload."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from media import MiB, create, devices, require


def boot(options, kernel, drives):
    from model_only import validate_command

    command = [str(options.qemu.resolve()), "-M", "tb371fc,boot-el=1,ufs-enabled=on,firmware-framebuffer=on",
               "-accel", "tcg,thread=single", "-m", "8192M", "-smp", "8", "-display", "none",
               "-global", "qcom-adreno-a650.sp-backend=cpu", "-monitor", "none", "-serial", "stdio",
               "-no-reboot", "-kernel", str(options.work.resolve() / "out" / kernel), *drives]
    validate_command(command)
    log = options.out / (kernel + ".log")
    with log.open("xb") as stream:
        subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                       check=True, timeout=120)
    text = log.read_text(errors="replace")
    require("UFS0: PHY ready, link active, HCS=0xF" in text, f"link failed, see {log}")
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "source", "qemu", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    options = parser.parse_args()
    sys.path.insert(0, str(options.source.resolve() / "tb371fc/scripts"))
    os.umask(0o077)
    options.out.mkdir(mode=0o700)
    app = options.work / "Build/tb371fc-min/DEBUG_GCC5/AARCH64/TbHandoff.efi"
    with tempfile.TemporaryDirectory(dir=options.out) as tmp:
        root = Path(tmp) / "media"
        create(root)
        image = f"{root}/lun0.raw@@{MiB}"
        challenge = b"TB371FC-UFS-TEST" + os.urandom(4096 - 16)
        marker = Path(tmp) / "UFS.TEST"
        marker.write_bytes(challenge)
        subprocess.run(["mmd", "-i", image, "::/EFI", "::/EFI/BOOT"], check=True)
        subprocess.run(["mcopy", "-i", image, app, "::/EFI/BOOT/BOOTAA64.EFI"], check=True)
        subprocess.run(["mcopy", "-i", image, marker, "::/UFS.TEST"], check=True)
        # board_sd omits the SD device. Also remove its block node, leaving only UFS.
        drives = devices(root, board_sd=True)[2:]
        control = boot(options, "link-only.kernel", drives)
        require("No file system" in control and "Starting BOOTAA64.EFI" not in control,
                "link-only control unexpectedly found boot media")
        readback = ["mtype", "-i", image, "::/UFS.TEST"]
        require(subprocess.check_output(readback) == challenge, "control modified the challenge")
        result = boot(options, "uefi.kernel", drives)
        for lun in range(6):
            require(f"UFS LUN {lun} is enabled" in result, f"missing UFS LUN {lun}")
        expected = ["/UFS(0x0,0x0)/HD(1,GPT,", r"\EFI\BOOT\BOOTAA64.EFI",
                    "Starting BOOTAA64.EFI", "TB-PROBE 4Kn ESP file written", "TB-PROBE UFS0 SSDT checksum verified",
                    "TB-PROBE ACPI SMBIOS3 GOP verified", "TB-PROBE UFS lists released",
                    "TB-PROBE ExitBootServices runtime variables verified"]
        for line in expected:
            _, match, result = result.partition(line)
            require(match, "missing UFS boot evidence: " + line)
        actual = subprocess.check_output(readback)
        require(actual == bytes(b ^ 255 for b in challenge), "UFS ESP host readback mismatch")
    print(json.dumps({"machine": "tb371fc", "ufs_esp_probe": "passed", "windows_guest": "unverified"}))


if __name__ == "__main__":
    main()
