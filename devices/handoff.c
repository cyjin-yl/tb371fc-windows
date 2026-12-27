/* Standalone application for the TB371FC QEMU firmware lab only. */
#include <Uefi.h>
#include <Guid/SmBios.h>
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
    if (!port || (read32(USB + 0xc110) & 0x3000) != 0x1000 ||
        (read32(USB) & 255) != 0x40 || (read32(USB + 0x40) & 3) ||
        (read32(USB + 0x44) & 0x1805) != 1)
        return -1;
    uint32_t state = read32(USB + 0x440 + (port - 1) * 16);
    if (!(state & (1u << 9)))
        return -1;
    return state & 1;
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

EFI_STATUS EFIAPI UefiMain(EFI_HANDLE image, EFI_SYSTEM_TABLE *st)
{
    if (!board(st))
        return EFI_UNSUPPORTED;
    bs = st->BootServices;
    const struct tb_usb_io io = { read32, write32, delay_us };
    EFI_STATUS status = EFI_DEVICE_ERROR;
    if (tb_usb_host_init(&io) == TB_USB_READY) {
        int present = connected(&io);
        if (present >= 0) {
            log_uart("TB-USB halted before exit\r\n");
            if (leave(image) == EFI_SUCCESS && connected(&io) == present) {
                log_uart(present ? "TB-USB connected after exit\r\n" :
                                   "TB-USB empty after exit\r\n");
                status = EFI_SUCCESS;
            }
        }
    }
    if (status != EFI_SUCCESS)
        log_uart("TB-USB failed\r\n");
    st->RuntimeServices->ResetSystem(EfiResetShutdown, status, 0, NULL);
    for (;;)
        __asm__ volatile("wfi");
}
