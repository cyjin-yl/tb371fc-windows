#include "usb_host.h"

#define GCC     0x00100000u
#define HS_PHY  0x088e3000u
#define USB     0x0a600000u
#define GCTL    (USB + 0xc110u)
#define GSNPSID (USB + 0xc120u)
#define BIT31   (1u << 31)

static void update(const struct tb_usb_io *io, uint32_t reg, uint32_t mask, uint32_t bits)
{
    io->write32(reg, (io->read32(reg) & ~mask) | bits);
}

static int wait_bits(const struct tb_usb_io *io, uint32_t reg, uint32_t mask, uint32_t want)
{
    for (unsigned i = 0; i < 100; ++i) {
        io->delay_us(1);
        if ((io->read32(reg) & mask) == want)
            return 1;
    }
    return 0;
}

static int clock_on(const struct tb_usb_io *io, uint32_t cmd, uint32_t branch)
{
    /* Cold XO parent, no fractional division. Latch before opening CBCR. */
    io->write32(cmd + 4, 0);
    update(io, cmd, 3, 3);
    if (!wait_bits(io, cmd, 1, 0))
        return 0;
    update(io, branch, 1, 1);
    return wait_bits(io, branch, BIT31 | 1, 1);
}

static int usb2_phy_ready(const struct tb_usb_io *io)
{
    return (io->read32(GCC + 0x8c010) & (BIT31 | 1)) == 1 &&
           !(io->read32(GCC + 0x12000) & 1) &&
           (io->read32(HS_PHY + 0x3c) & 1) &&
           !(io->read32(HS_PHY + 0x50) & 2);
}

/* The connector index is not the xHCI logical root port. USB3 and USB2
 * share the connector. The Supported Protocol capability remains readable
 * during a USB2 PHY reset, so recheck the PHY at each handoff boundary. */
uint32_t tb_usb2_port(const struct tb_usb_io *io)
{
    if ((io->read32(USB) & 255) != 0x40 || !usb2_phy_ready(io))
        return 0;

    uint32_t max_ports = io->read32(USB + 4) >> 24;
    uint32_t offset = (io->read32(USB + 0x10) >> 16) * 4;
    while (offset >= 0x20 && offset <= 0x40 - 12) {
        uint32_t cap = io->read32(USB + offset);
        if ((cap & 255) == 2 && cap >> 24 == 2 &&
            io->read32(USB + offset + 4) == 0x20425355) {
            uint32_t range = io->read32(USB + offset + 8);
            uint32_t first = range & 255, count = (range >> 8) & 255;
            if (first && count == 1 && first <= max_ports)
                return first;
            return 0;
        }
        uint32_t next = (cap >> 8) & 255;
        if (!next)
            break;
        offset += next * 4;
    }
    return 0;
}

enum tb_usb_result tb_usb_host_init(const struct tb_usb_io *io)
{
    /* Shared XO reference, primary GDSC and USB30_PRIM_BCR. */
    update(io, GCC + 0x8c010, 1, 1);
    update(io, GCC + 0xf004, 1, 0);
    if (!wait_bits(io, GCC + 0xf004, BIT31 | 1, BIT31))
        return TB_USB_DOMAIN;
    update(io, GCC + 0xf000, 1, 0);
    if (!clock_on(io, GCC + 0xf020, GCC + 0xf010))
        return TB_USB_MASTER;
    if (!clock_on(io, GCC + 0xf064, GCC + 0xf054))
        return TB_USB_AUX;
    update(io, GCC + 0x12000, 1, 0); /* QUSB2PHY_PRIM_BCR */
    update(io, HS_PHY + 0x3c, 1, 1);
    update(io, HS_PHY + 0x50, 2, 0);
    if (!usb2_phy_ready(io))
        return TB_USB_PHY;
    if (io->read32(GSNPSID) != 0x5533300a)
        return TB_USB_DWC3;
    update(io, GCTL, 3 << 12, 1 << 12);
    if (!wait_bits(io, GCTL, 3 << 12, 1 << 12))
        return TB_USB_ROLE;
    if (!tb_usb2_port(io))
        return TB_USB_XHCI;
    return TB_USB_READY;
}
