/* QTest transport for the lab SSDT. Link with the ACPICA acpiexec objects
 * using --wrap=AeRegionHandler. There is no host MMIO or region emulation. */
#include "aecommon.h"
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

void __real_AcpiDbGenerateInterrupt(char *gsiv);

/* The debugger supplies the OS dispatch step only. Wait for the external
 * pin transition and a verified pending GIC interrupt before dispatch. */
void __wrap_AcpiDbGenerateInterrupt(char *gsiv)
{
    const char *fd_text = getenv("TB_QTEST_FD");
    int fd = fd_text ? atoi(fd_text) : -1;
    char ready;

    if (fd < 0 || dprintf(fd, "interrupt %s\n", gsiv) < 0 ||
        read(fd, &ready, 1) != 1 || ready != 1) {
        exit(EXIT_FAILURE);
    }
    __real_AcpiDbGenerateInterrupt(gsiv);
}

ACPI_STATUS __wrap_AeRegionHandler(UINT32 function, ACPI_PHYSICAL_ADDRESS address,
                                   UINT32 width, UINT64 *value,
                                   void *handler, void *region)
{
    const char *fd_text = getenv("TB_QTEST_FD");
    char result[32];
    int fd;
    size_t i;

    if (!fd_text || width != 32 || address > 0xffffffff ||
        (function != ACPI_READ && function != ACPI_WRITE)) {
        return AE_BAD_PARAMETER;
    }
    fd = atoi(fd_text);
    if (dprintf(fd, "%u %u %u\n", function, (unsigned)address,
                function == ACPI_WRITE ? (unsigned)*value : 0) < 0) {
        return AE_IO_ERROR;
    }
    for (i = 0; i < sizeof(result) - 1; i++) {
        if (read(fd, &result[i], 1) != 1) {
            return AE_IO_ERROR;
        }
        if (result[i] == 10) {
            char *end;
            unsigned long word;

            result[i] = 0;
            word = strtoul(result, &end, 10);
            if (!i || *end || word > 0xffffffffUL) {
                return AE_IO_ERROR;
            }
            if (function == ACPI_READ) {
                *value = word;
            }
            return AE_OK;
        }
    }
    return AE_IO_ERROR;
}
