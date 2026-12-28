/* A signed copy measures the UEFI handoff. Never sign third-party binaries. */
#include <Uefi.h>
#include <Guid/GlobalVariable.h>
#include <Protocol/BlockIo.h>
#include <Protocol/LoadedImage.h>

#ifdef TB_CHECK_GOP
EFI_STATUS CheckGop(EFI_BOOT_SERVICES *bs);
#endif

EFI_STATUS EFIAPI Entry(EFI_HANDLE image, EFI_SYSTEM_TABLE *st)
{
    EFI_GUID global = EFI_GLOBAL_VARIABLE;
    EFI_GUID loaded = EFI_LOADED_IMAGE_PROTOCOL_GUID;
    EFI_GUID block = EFI_BLOCK_IO_PROTOCOL_GUID;
    EFI_LOADED_IMAGE_PROTOCOL *info;
    EFI_BLOCK_IO_PROTOCOL *io;
    UINT8 secure;
    UINTN size = sizeof(secure);
    EFI_STATUS status;

    status = st->RuntimeServices->GetVariable(L"SecureBoot", &global, NULL,
                                              &size, &secure);
    if (EFI_ERROR(status))
        return status;
    if (size != sizeof(secure) || secure != 1)
        return EFI_SECURITY_VIOLATION;

    status = st->BootServices->HandleProtocol(image, &loaded, (VOID **)&info);
    if (EFI_ERROR(status))
        return status;
    status = st->BootServices->HandleProtocol(info->DeviceHandle, &block, (VOID **)&io);
    if (EFI_ERROR(status))
        return status;
    if (!io->Media->MediaPresent)
        return EFI_NO_MEDIA;
    if (!io->Media->ReadOnly) {
        st->ConOut->OutputString(st->ConOut,
            L"TB371FC probe: SecureBoot=1, Block IO ReadOnly=0\r\n");
        return EFI_ACCESS_DENIED;
    }
#ifdef TB_CHECK_GOP
    status = CheckGop(st->BootServices);
    if (EFI_ERROR(status))
        return status;
#endif
    return st->ConOut->OutputString(st->ConOut,
        L"TB371FC probe: SecureBoot=1, boot volume read-only\r\n");
}
