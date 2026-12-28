/* Cold-start path for the primary TB371FC QEMU DWC3 controller. */
#ifndef TB371FC_USB_HOST_H
#define TB371FC_USB_HOST_H
#include <stdint.h>

struct tb_usb_io {
    uint32_t (*read32)(uint32_t address);
    void (*write32)(uint32_t address, uint32_t value);
    void (*delay_us)(uint32_t us);
};

enum tb_usb_result {
    TB_USB_READY, TB_USB_DOMAIN, TB_USB_MASTER, TB_USB_AUX,
    TB_USB_PHY, TB_USB_DWC3, TB_USB_ROLE, TB_USB_XHCI
};

uint32_t tb_usb2_port(const struct tb_usb_io *io);
enum tb_usb_result tb_usb_host_init(const struct tb_usb_io *io);
#endif
