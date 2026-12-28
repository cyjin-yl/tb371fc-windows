/* Read-only Arm64 Windows battery-class diagnostic, run inside the guest.
 * cl /W4 /O2 battery.c setupapi.lib
 * Redirect stdout and stderr to a fresh private file for each pin state.
 * A successful query does not establish battery accuracy or charger control.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cfgmgr32.h>
#include <setupapi.h>
#include <winioctl.h>
#include <initguid.h>
#include <poclass.h>
#include <stdio.h>

static int query(HANDLE device, DWORD code, void *input, DWORD in_size,
                 void *output, DWORD out_size)
{
    DWORD received;
    if (!DeviceIoControl(device, code, input, in_size, output, out_size, &received, NULL)) {
        fprintf(stderr, "battery ioctl=0x%lx error=%lu\n", code, GetLastError());
        return 0;
    }
    if (received != out_size) {
        fprintf(stderr, "battery ioctl=0x%lx received=%lu expected=%lu\n",
                code, received, out_size);
        return 0;
    }
    return 1;
}

static int sample(HANDLE device)
{
    BATTERY_QUERY_INFORMATION request = {0};
    BATTERY_INFORMATION info;
    BATTERY_WAIT_STATUS wait = {0};
    BATTERY_STATUS status;
    ULONG timeout = 0;
    if (!query(device, IOCTL_BATTERY_QUERY_TAG, &timeout, sizeof(timeout),
               &request.BatteryTag, sizeof(request.BatteryTag)))
        return 0;
    if (!request.BatteryTag) {
        fprintf(stderr, "battery absent\n");
        return 0;
    }
    request.InformationLevel = BatteryInformation;
    wait.BatteryTag = request.BatteryTag;
    if (!query(device, IOCTL_BATTERY_QUERY_INFORMATION, &request, sizeof(request),
               &info, sizeof(info)) ||
        !query(device, IOCTL_BATTERY_QUERY_STATUS, &wait, sizeof(wait),
               &status, sizeof(status)))
        return 0;
    if (!(info.Capabilities & BATTERY_SYSTEM_BATTERY) ||
        (info.Capabilities & BATTERY_CAPACITY_RELATIVE)) {
        fprintf(stderr, "unsupported battery capabilities=0x%lx\n", info.Capabilities);
        return 0;
    }
    if (info.DesignedCapacity == BATTERY_UNKNOWN_CAPACITY ||
        info.FullChargedCapacity == BATTERY_UNKNOWN_CAPACITY ||
        status.Capacity == BATTERY_UNKNOWN_CAPACITY ||
        status.Voltage == BATTERY_UNKNOWN_VOLTAGE ||
        (ULONG)status.Rate == BATTERY_UNKNOWN_RATE) {
        fprintf(stderr, "incomplete battery sample\n");
        return 0;
    }
    printf("tag=%lu design_mWh=%lu full_mWh=%lu remaining_mWh=%lu voltage_mV=%lu "
           "rate_mW=%ld state=0x%lx cycles=%lu\n", request.BatteryTag,
           info.DesignedCapacity, info.FullChargedCapacity, status.Capacity,
           status.Voltage, status.Rate, status.PowerState, info.CycleCount);
    return 1;
}

static int read_interface(HDEVINFO devices, SP_DEVICE_INTERFACE_DATA *iface)
{
    SP_DEVINFO_DATA node = {0};
    WCHAR id[MAX_DEVICE_ID_LEN];
    DWORD size = 0;
    node.cbSize = sizeof(node);
    SetupDiGetDeviceInterfaceDetailW(devices, iface, NULL, 0, &size, NULL);
    if (GetLastError() != ERROR_INSUFFICIENT_BUFFER || size < sizeof(SP_DEVICE_INTERFACE_DETAIL_DATA_W))
        return 0;
    SP_DEVICE_INTERFACE_DETAIL_DATA_W *detail = HeapAlloc(GetProcessHeap(), 0, size);
    if (!detail)
        return 0;
    detail->cbSize = sizeof(*detail);
    int ok = 0;
    if (SetupDiGetDeviceInterfaceDetailW(devices, iface, detail, size, NULL, &node) &&
        SetupDiGetDeviceInstanceIdW(devices, &node, id, MAX_DEVICE_ID_LEN, NULL)) {
        printf("instance=%ls\n", id);
        HANDLE device = CreateFileW(detail->DevicePath, GENERIC_READ,
                                    FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                                    OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        if (device != INVALID_HANDLE_VALUE) {
            ok = sample(device);
            CloseHandle(device);
        } else {
            fprintf(stderr, "open battery error=%lu\n", GetLastError());
        }
    } else {
        fprintf(stderr, "battery interface error=%lu\n", GetLastError());
    }
    HeapFree(GetProcessHeap(), 0, detail);
    return ok;
}

int main(void)
{
    HDEVINFO devices = SetupDiGetClassDevsW(&GUID_DEVICE_BATTERY, NULL, NULL,
                                           DIGCF_PRESENT | DIGCF_DEVICEINTERFACE);
    if (devices == INVALID_HANDLE_VALUE) {
        fprintf(stderr, "battery enumeration error=%lu\n", GetLastError());
        return 1;
    }
    SP_DEVICE_INTERFACE_DATA iface = {0};
    iface.cbSize = sizeof(iface);
    DWORD count = 0;
    int ok = 1;
    while (SetupDiEnumDeviceInterfaces(devices, NULL, &GUID_DEVICE_BATTERY, count, &iface)) {
        if (!read_interface(devices, &iface))
            ok = 0;
        ++count;
    }
    DWORD error = GetLastError();
    SetupDiDestroyDeviceInfoList(devices);
    if (error != ERROR_NO_MORE_ITEMS || count != 1) {
        fprintf(stderr, "expected one battery interface, count=%lu status=%lu\n", count, error);
        return 1;
    }
    return !ok;
}
