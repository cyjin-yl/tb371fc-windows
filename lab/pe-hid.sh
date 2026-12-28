#!/bin/bash
# Build a private, user-mode WinPE diagnostic. No firmware or driver signing.
# Usage: bash lab/pe-hid.sh MINGW_W64_INCLUDE NEW_OUTPUT_DIRECTORY
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
headers=$(realpath "${1:?provide mingw-w64 headers}")
mkdir "${2:?provide a new directory}"
cd "$2"
imports() {
    local dll=$1
    shift
    printf '%s\n' "LIBRARY $dll.dll" EXPORTS "$@" > "$dll.def"
    lld-link /lib /machine:arm64 /def:"$dll.def" /out:"$dll.lib"
}
imports kernel32 ExitProcess GetModuleHandleA
imports user32 CreateWindowExA DefWindowProcA DispatchMessageA GetMessageA GetRawInputData \
    PostQuitMessage RegisterClassA RegisterRawInputDevices SetForegroundWindow SetWindowTextA ShowWindow wsprintfA
clang --target=aarch64-w64-windows-gnu -isystem "$headers" -ffreestanding -fno-stack-protector \
    -Wall -Wextra -Werror -O2 -c "$here/pe-hid.c" -o pe-hid.obj
lld-link /machine:arm64 /timestamp:0 /nodefaultlib /subsystem:windows /entry:entry \
    /out:pe-hid.exe pe-hid.obj kernel32.lib user32.lib
sha256sum pe-hid.exe
