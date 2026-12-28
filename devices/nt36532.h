#ifndef TB371FC_NT36532_H
#define TB371FC_NT36532_H
#include <stddef.h>
#include <stdint.h>

/* Single contact produced by the QEMU SE14/CS0 reference endpoint. */
struct tb_contact {
    uint16_t x, y;
    uint8_t down;
};

/* Pass the SPI payload after the command and dummy byte. Invalid reports
 * leave the last contact intact, so a partial read cannot create a lift. */
static inline int tb_nt36532_decode(const uint8_t *data, size_t size, struct tb_contact *out)
{
    if (size != 108 || data[65] != 0xff)
        return 0;
    uint8_t sum = 0;
    for (unsigned i = 0; i < 65; ++i)
        sum += data[i];
    if (sum)
        return 0;
    for (unsigned i = 65; i < 79; ++i)
        sum += data[i];
    if (sum)
        return 0;
    struct tb_contact point = { 0, 0, 0 };
    if (data[0] == 0) {
        for (unsigned i = 1; i < 65; ++i)
            if (data[i])
                return 0;
        if (data[98])
            return 0;
    } else {
        if (data[0] != 10 || !data[5] || !data[98])
            return 0;
        point.down = 1;
        point.x = (data[1] << 8) | data[2];
        point.y = (data[3] << 8) | data[4];
        if (point.x > 18400 || point.y > 29440)
            return 0;
    }
    *out = point;
    return 1;
}
#endif
