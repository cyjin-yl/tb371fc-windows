/* Standalone application for the TB371FC QEMU firmware lab only. */
#include <Uefi.h>
#include <Guid/SmBios.h>
#include <Guid/Acpi.h>
#include <IndustryStandard/Acpi64.h>
#include <Protocol/AcpiTable.h>
#include <Protocol/DevicePath.h>
#include <Protocol/DevicePathUtilities.h>
#include <Protocol/LoadedImage.h>
#include <IndustryStandard/SmBios.h>
#include "usb_host.h"
#include "mmio.h"

#define USB  0x0a600000u
#define UART 0x00a90000u

static int equal(const void *a, const void *b, UINTN n)
{
    const uint8_t *x = a, *y = b;
    for (UINTN i = 0; i < n; ++i)
        if (x[i] != y[i])
            return 0;
    return 1;
}

/* Require the firmware lab's exact Type 1 identity before touching MMIO. */
static int board(EFI_SYSTEM_TABLE *st)
{
    static const EFI_GUID guid = SMBIOS3_TABLE_GUID;
    static const char identity[] = "Lenovo\0TB371FC\0QEMU\0";
    for (UINTN i = 0; i < st->NumberOfTableEntries; ++i) {
        EFI_CONFIGURATION_TABLE *t = st->ConfigurationTable + i;
        if (!equal(&guid, &t->VendorGuid, sizeof guid))
            continue;
        const SMBIOS_TABLE_3_0_ENTRY_POINT *ep = t->VendorTable;
        if (!ep || ep->EntryPointLength != sizeof *ep || !ep->TableAddress ||
            ep->TableMaximumSize > SIZE_64KB || !equal(ep->AnchorString, "_SM3_", 5))
            return 0;
        uint8_t sum = 0;
        for (unsigned j = 0; j < sizeof *ep; ++j)
            sum += ((const uint8_t *)ep)[j];
        if (sum)
            return 0;
        const uint8_t *p = (const uint8_t *)(uintptr_t)ep->TableAddress;
        const uint8_t *end = p + ep->TableMaximumSize;
        while (end - p >= 4 && p[0] != 127) {
            unsigned n = p[1];
            if (n < 4 || n > end - p)
                return 0;
            if (p[0] == 1)
                return n >= 7 && p[4] == 1 && p[5] == 2 && p[6] == 3 &&
                       end - (p + n) >= (INTN)sizeof identity &&
                       equal(p + n, identity, sizeof identity);
            p += n;
            while (end - p >= 2 && (p[0] || p[1]))
                ++p;
            if (end - p < 2)
                return 0;
            p += 2;
        }
    }
    return 0;
}

/* Firmware configured GENI FIFO mode. No console protocol after exit. */
static void log_uart(const char *text)
{
    while (*text) {
        write32(UART + 0x270, 1);
        write32(UART + 0x600, 1u << 27);
        write32(UART + 0x700, (unsigned char)*text++);
        write32(UART + 0x618, 1);
    }
}

static EFI_BOOT_SERVICES *bs;
static void delay_us(uint32_t us)
{
    bs->Stall(us);
}

/* Require powered USB2, a halted host, and no reset, not-ready or fatal bits.
 * Leave all rings unprogrammed for the next owner. */
static int connected(const struct tb_usb_io *io)
{
    uint32_t port = tb_usb2_port(io);
    if (port != 2 || (read32(USB + 0xc110) & 0x3000) != 0x1000 ||
        (read32(USB) & 255) != 0x40 || (read32(USB + 0x40) & 3) ||
        (read32(USB + 0x44) & 0x1805) != 1)
        return -1;
    uint32_t state = read32(USB + 0x440 + (port - 1) * 16);
    if (!(state & (1u << 9)))
        return -1;
    return state & 1;
}

/* Require the compiled table in the current XSDT, including its AML. */
static uint8_t ssdt[] = {
#include <Xhc0.inc>
};

static int checksum(const void *data, UINTN size)
{
    const uint8_t *bytes = data;
    uint8_t sum = 0;
    for (UINTN i = 0; i < size; ++i)
        sum += bytes[i];
    return sum == 0;
}

/* Reacquire the configuration table on every call. InstallAcpiTable can
 * replace the RSDP and move the XSDT. Entries begin at unaligned offset 36. */
static int table_count(EFI_SYSTEM_TABLE *st)
{
    static const EFI_GUID guid = EFI_ACPI_TABLE_GUID;
    const EFI_ACPI_6_4_ROOT_SYSTEM_DESCRIPTION_POINTER *root = NULL;
    for (UINTN i = 0; i < st->NumberOfTableEntries; ++i) {
        EFI_CONFIGURATION_TABLE *t = st->ConfigurationTable + i;
        if (equal(&guid, &t->VendorGuid, sizeof guid))
            root = t->VendorTable;
    }
    if (!root || root->Signature != SIGNATURE_64('R','S','D',' ','P','T','R',' ') ||
        root->Revision != 2 || root->Length != sizeof *root || !root->XsdtAddress ||
        !checksum(root, 20) || !checksum(root, sizeof *root))
        return -1;
    const EFI_ACPI_DESCRIPTION_HEADER *xsdt = (const void *)(uintptr_t)root->XsdtAddress;
    if (xsdt->Signature != SIGNATURE_32('X','S','D','T') || xsdt->Length < sizeof *xsdt ||
        xsdt->Length > SIZE_64KB || (xsdt->Length - sizeof *xsdt) % 8 || !checksum(xsdt, xsdt->Length))
        return -1;
    int count = 0;
    for (UINTN off = sizeof *xsdt; off < xsdt->Length; off += 8) {
        uint64_t address;
        __builtin_memcpy(&address, (const uint8_t *)xsdt + off, sizeof address);
        const EFI_ACPI_DESCRIPTION_HEADER *h = (const void *)(uintptr_t)address;
        if (!h || h->Length < sizeof *h)
            return -1;
        if (h->Signature != SIGNATURE_32('S','S','D','T') || !equal(&h->OemTableId, "TB37XHC0", 8))
            continue;
        if (h->Length != sizeof ssdt || !equal(h, ssdt, sizeof ssdt))
            return -1;
        ++count;
    }
    return count;
}

static EFI_STATUS leave(EFI_HANDLE image)
{
    UINTN size = 0, key, stride;
    UINT32 version;
    VOID *buffer;
    EFI_STATUS status = bs->GetMemoryMap(&size, NULL, &key, &stride, &version);
    if (status != EFI_BUFFER_TOO_SMALL)
        return EFI_DEVICE_ERROR;
    UINTN capacity = size + 16 * stride;
    status = bs->AllocatePool(EfiLoaderData, capacity, &buffer);
    if (EFI_ERROR(status))
        return status;
    for (int attempt = 0; attempt < 3; ++attempt) {
        size = capacity;
        status = bs->GetMemoryMap(&size, buffer, &key, &stride, &version);
        if (EFI_ERROR(status))
            return status;
        status = bs->ExitBootServices(image, key);
        if (status != EFI_INVALID_PARAMETER)
            break;
    }
    return status;
}

/* Use the firmware's image loader and the same volume as this application.
 * Do not search other volumes, read executable bytes or override load policy. */
static EFI_STATUS start_next(EFI_HANDLE image)
{
    EFI_GUID loaded_guid = EFI_LOADED_IMAGE_PROTOCOL_GUID;
    EFI_GUID path_guid = EFI_DEVICE_PATH_PROTOCOL_GUID;
    EFI_GUID utils_guid = EFI_DEVICE_PATH_UTILITIES_PROTOCOL_GUID;
    EFI_LOADED_IMAGE_PROTOCOL *parent;
    EFI_DEVICE_PATH_PROTOCOL *volume;
    EFI_DEVICE_PATH_UTILITIES_PROTOCOL *utils;
    EFI_STATUS status = bs->HandleProtocol(image, &loaded_guid, (VOID **)&parent);
    if (EFI_ERROR(status))
        return status;
    status = bs->HandleProtocol(parent->DeviceHandle, &path_guid, (VOID **)&volume);
    if (EFI_ERROR(status))
        return status;
    status = bs->LocateProtocol(&utils_guid, NULL, (VOID **)&utils);
    if (EFI_ERROR(status))
        return status;
    static const CHAR16 name[] = L"\\EFI\\TB371FC\\NEXT.EFI";
    UINT16 length = sizeof(EFI_DEVICE_PATH_PROTOCOL) + sizeof name;
    EFI_DEVICE_PATH_PROTOCOL *file = utils->CreateDeviceNode(MEDIA_DEVICE_PATH, MEDIA_FILEPATH_DP, length);
    if (!file)
        return EFI_OUT_OF_RESOURCES;
    __builtin_memcpy(file + 1, name, sizeof name);
    EFI_DEVICE_PATH_PROTOCOL *path = utils->AppendDeviceNode(volume, file);
    bs->FreePool(file);
    if (!path)
        return EFI_OUT_OF_RESOURCES;
    EFI_HANDLE child;
    status = bs->LoadImage(FALSE, image, path, NULL, 0, &child);
    bs->FreePool(path);
    if (status != EFI_SUCCESS)
        return status;
    return bs->StartImage(child, NULL, NULL);
}

static void shutdown(EFI_SYSTEM_TABLE *st, EFI_STATUS status)
{
    st->RuntimeServices->ResetSystem(EfiResetShutdown, status, 0, NULL);
    for (;;)
        __asm__ volatile("wfi");
}

EFI_STATUS EFIAPI UsbLoader(EFI_HANDLE image, EFI_SYSTEM_TABLE *st)
{
    if (!board(st))
        return EFI_UNSUPPORTED;
    bs = st->BootServices;
    EFI_GUID guid = EFI_ACPI_TABLE_PROTOCOL_GUID;
    EFI_ACPI_TABLE_PROTOCOL *acpi;
    UINTN key;
    const struct tb_usb_io io = { read32, write32, delay_us };
    if (table_count(st) == 0 && checksum(ssdt, sizeof ssdt) &&
        bs->LocateProtocol(&guid, NULL, (VOID **)&acpi) == EFI_SUCCESS &&
        tb_usb_host_init(&io) == TB_USB_READY && connected(&io) >= 0 &&
        acpi->InstallAcpiTable(acpi, ssdt, sizeof ssdt, &key) == EFI_SUCCESS &&
        table_count(st) == 1) {
        log_uart("TB-USB XHC0 published\r\n");
        start_next(image);
        log_uart("TB-USB next image failed or returned\r\n");
    } else {
        log_uart("TB-USB publication failed\r\n");
    }
    shutdown(st, EFI_DEVICE_ERROR);
    return EFI_DEVICE_ERROR;
}

/* Independent image. Never initialize the controller or install tables here. */
EFI_STATUS EFIAPI UsbProbe(EFI_HANDLE image, EFI_SYSTEM_TABLE *st)
{
    if (!board(st))
        return EFI_UNSUPPORTED;
    bs = st->BootServices;
    const struct tb_usb_io io = { read32, write32, delay_us };
    if (table_count(st) != 1) {
        log_uart("TB-USB missing or invalid XHC0\r\n");
        shutdown(st, EFI_NOT_FOUND);
    }
    int present = connected(&io);
    if (present >= 0) {
        log_uart("TB-USB halted before exit\r\n");
        if (leave(image) == EFI_SUCCESS && table_count(st) == 1 && connected(&io) == present) {
            log_uart(present ? "TB-USB connected after exit\r\n" :
                               "TB-USB empty after exit\r\n");
            shutdown(st, EFI_SUCCESS);
        }
    }
    log_uart("TB-USB failed\r\n");
    shutdown(st, EFI_DEVICE_ERROR);
    return EFI_DEVICE_ERROR;
}
