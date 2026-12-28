// SPDX-License-Identifier: BSD-2-Clause-Patent
// Optional part of the read-only EFI probe. No OS or filesystem interfaces.
#include <Uefi.h>
#include <Protocol/GraphicsOutput.h>

typedef EFI_GRAPHICS_OUTPUT_BLT_PIXEL Pixel;
enum { X = 16, Y = 72, W = 10, H = 21 };

static EFI_STATUS Move(EFI_GRAPHICS_OUTPUT_PROTOCOL *gop, UINTN src, UINTN dst)
{
    static Pixel seed[H][W], result[H][W];
    EFI_STATUS status;

    for (UINTN i = 0; i < H; ++i)
        for (UINTN j = 0; j < W; ++j)
            seed[i][j] = (Pixel){(UINT8)(i+1), (UINT8)(j+1), 0x93, 0};

    status = gop->Blt(gop, &seed[0][0], EfiBltBufferToVideo,
                      0, 0, X, Y, W, H, 0);
    if (EFI_ERROR(status))
        return status;
    // Move a glyph-sized area by one line and retain a border for comparison.
    status = gop->Blt(gop, NULL, EfiBltVideoToVideo,
                      X+1, Y+src, X+1, Y+dst, W-2, H-2, 0);
    if (EFI_ERROR(status))
        return status;
    status = gop->Blt(gop, &result[0][0], EfiBltVideoToBltBuffer,
                      X, Y, 0, 0, W, H, 0);
    if (EFI_ERROR(status))
        return status;

    for (UINTN i = 0; i < H; ++i) {
        for (UINTN j = 0; j < W; ++j) {
            UINTN row = (j > 0 && j < W-1 && i >= dst && i < dst + H-2)
                        ? i - dst + src : i;
            Pixel want = seed[row][j], got = result[i][j];
            if (got.Red != want.Red || got.Green != want.Green || got.Blue != want.Blue)
                return EFI_DEVICE_ERROR;
        }
    }
    return EFI_SUCCESS;
}

EFI_STATUS CheckGop(EFI_BOOT_SERVICES *bs)
{
    EFI_GUID guid = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
    EFI_GRAPHICS_OUTPUT_PROTOCOL *gop;
    static Pixel saved[H][W];
    EFI_STATUS status, restore;

    status = bs->LocateProtocol(&guid, NULL, (VOID **)&gop);
    if (EFI_ERROR(status))
        return status;
    if (!gop->Mode || !gop->Mode->Info ||
        gop->Mode->Info->HorizontalResolution != 2944 ||
        gop->Mode->Info->VerticalResolution != 1840 ||
        gop->Mode->Info->PixelsPerScanLine != 2944 ||
        gop->Mode->Info->PixelFormat != PixelBlueGreenRedReserved8BitPerColor)
        return EFI_UNSUPPORTED;

    status = gop->Blt(gop, &saved[0][0], EfiBltVideoToBltBuffer,
                      X, Y, 0, 0, W, H, 0);
    if (EFI_ERROR(status))
        return status;
    status = Move(gop, 0, 1);
    if (!EFI_ERROR(status))
        status = Move(gop, 1, 0);
    restore = gop->Blt(gop, &saved[0][0], EfiBltBufferToVideo,
                       0, 0, X, Y, W, H, 0);
    return EFI_ERROR(status) ? status : restore;
}
