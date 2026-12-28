// SPDX-License-Identifier: BSD-2-Clause-Patent
// Foreground-only WinPE diagnostic for lab/capture.py --hid-cycle-at.
// Report Tab makes and relative X movement, never arbitrary keys or text.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

static unsigned tabs, arrivals, removals;
static LONG right, left;
static HWND label;

static void display(void)
{
    char text[256];
    wsprintfA(text, "TB371FC WinPE raw input\r\nTab %u    X positive %ld    X negative %ld\r\n"
              "Devices added %u    removed %u", tabs, right, left, arrivals, removals);
    SetWindowTextA(label, text);
}

static LRESULT CALLBACK handle(HWND window, UINT event, WPARAM w, LPARAM l)
{
    if (event == WM_INPUT_DEVICE_CHANGE) {
        if (w == GIDC_ARRIVAL)
            ++arrivals;
        else if (w == GIDC_REMOVAL)
            ++removals;
        display();
    } else if (event == WM_INPUT && GET_RAWINPUT_CODE_WPARAM(w) == RIM_INPUT) {
        RAWINPUT raw;
        UINT size = sizeof raw;
        if (GetRawInputData((HRAWINPUT)l, RID_INPUT, &raw, &size, sizeof raw.header) == (UINT)-1)
            ExitProcess(5);
        if (raw.header.dwType == RIM_TYPEKEYBOARD && raw.data.keyboard.VKey == VK_TAB &&
            !(raw.data.keyboard.Flags & RI_KEY_BREAK))
            ++tabs;
        if (raw.header.dwType == RIM_TYPEMOUSE && !(raw.data.mouse.usFlags & MOUSE_MOVE_ABSOLUTE)) {
            LONG dx = raw.data.mouse.lLastX;
            if (dx > 0)
                right += dx;
            else
                left += dx;
        }
        display();
    } else if (event == WM_DESTROY) {
        PostQuitMessage(0);
    }
    return DefWindowProcA(window, event, w, l);
}

void entry(void)
{
    WNDCLASSA cls = { .lpfnWndProc = handle, .hInstance = GetModuleHandleA(NULL),
                       .lpszClassName = "TbInput" };
    if (!RegisterClassA(&cls))
        ExitProcess(1);
    HWND window = CreateWindowExA(0, cls.lpszClassName, "TB371FC", WS_OVERLAPPEDWINDOW,
                                  200, 200, 720, 240, NULL, NULL, cls.hInstance, NULL);
    if (!window)
        ExitProcess(2);
    label = CreateWindowExA(0, "STATIC", "", WS_CHILD | WS_VISIBLE, 0, 0, 680, 170,
                            window, NULL, cls.hInstance, NULL);
    RAWINPUTDEVICE devices[] = {{1, 6, RIDEV_DEVNOTIFY, window}, {1, 2, RIDEV_DEVNOTIFY, window}};
    if (!label || !RegisterRawInputDevices(devices, 2, sizeof devices[0]))
        ExitProcess(3);
    display();
    ShowWindow(window, SW_SHOW);
    SetForegroundWindow(window);
    MSG msg;
    int status;
    while ((status = GetMessageA(&msg, NULL, 0, 0)) > 0)
        DispatchMessageA(&msg);
    ExitProcess(status < 0 ? 4 : 0);
}
