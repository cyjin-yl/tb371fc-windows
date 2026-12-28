// Native Windows ARM64 probes for PowerShell Add-Type. No driver installation.
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

public static class TbInput {
    [DllImport("kernel32")] static extern uint GetSystemFirmwareTable(uint provider, uint id, byte[] data, uint size);
    public static void RequireBoard() {
        const uint ACPI = 0x41435049, GTDT = 0x54445447;
        uint size = GetSystemFirmwareTable(ACPI, GTDT, null, 0);
        if (size < 80 || size > 65536) throw new InvalidOperationException("GTDT unavailable");
        byte[] table = new byte[size];
        if (GetSystemFirmwareTable(ACPI, GTDT, table, size) != size ||
            BitConverter.ToUInt32(table, 0) != GTDT || BitConverter.ToUInt32(table, 4) != size ||
            Encoding.ASCII.GetString(table, 10, 14) != "LENOVOTB371FC ")
            throw new InvalidOperationException("Unexpected GTDT identity");
        int sum = 0;
        foreach (byte b in table) sum += b;
        if ((sum & 255) != 0) throw new InvalidOperationException("Bad GTDT checksum");
        uint[] expected = {29, 30, 27, 28};
        for (int i = 0; i < expected.Length; ++i)
            if (BitConverter.ToUInt32(table, 48 + 8*i) != expected[i])
                throw new InvalidOperationException("GTDT timer wiring mismatch");
    }

    [StructLayout(LayoutKind.Sequential)] struct RawDevice {
        public ushort page, usage;
        public uint flags;
        public IntPtr target;
    }
    [StructLayout(LayoutKind.Sequential)] struct Msg {
        public IntPtr hwnd;
        public uint message;
        public UIntPtr wparam;
        public IntPtr lparam;
        public uint time;
        public int x, y;
        public uint reserved;
    }
    [StructLayout(LayoutKind.Sequential)] struct Pointer {
        public uint type, id, frame, flags;
        public IntPtr source, hwnd;
        public int x, y, hx, hy, rawX, rawY, rawHX, rawHY;
        public uint time, history;
        public int data;
        public uint keys;
        public ulong counter;
        public uint change;
    }
    [DllImport("user32", CharSet=CharSet.Unicode)] static extern IntPtr CreateWindowEx(
        uint ex, string cls, string title, uint style, int x, int y, int w, int h,
        IntPtr parent, IntPtr menu, IntPtr instance, IntPtr param);
    [DllImport("user32")] static extern bool DestroyWindow(IntPtr hwnd);
    [DllImport("user32")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32")] static extern IntPtr SendMessageW(IntPtr hwnd, uint message, UIntPtr wparam, IntPtr lparam);
    [DllImport("user32")] static extern bool PeekMessageW(out Msg msg, IntPtr hwnd, uint min, uint max, uint remove);
    [DllImport("user32")] static extern IntPtr DispatchMessageW(ref Msg msg);
    [DllImport("user32")] static extern bool GetPointerInfo(uint id, out Pointer info);
    [DllImport("user32")] static extern bool RegisterRawInputDevices(RawDevice[] devices, uint count, uint size);
    [DllImport("user32")] static extern uint GetRawInputData(IntPtr handle, uint command, byte[] bytes, ref uint size, uint header);
    [DllImport("user32", CharSet=CharSet.Unicode)] static extern uint GetRawInputDeviceInfo(IntPtr handle, uint command, StringBuilder name, ref uint size);
    [DllImport("user32")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    [DllImport("user32")] static extern int GetSystemMetrics(int code);
    [DllImport("user32")] static extern IntPtr GetDC(IntPtr hwnd);
    [DllImport("user32")] static extern int ReleaseDC(IntPtr hwnd, IntPtr dc);
    [DllImport("gdi32")] static extern uint SetPixel(IntPtr dc, int x, int y, uint color);
    [DllImport("gdi32")] static extern uint GetPixel(IntPtr dc, int x, int y);
    [DllImport("dwmapi")] static extern int DwmFlush();

    static string Instance(IntPtr device) {
        uint size = 1024;
        var path = new StringBuilder((int)size);
        if (device == IntPtr.Zero || GetRawInputDeviceInfo(device, 0x20000007, path, ref size) == uint.MaxValue)
            return null;
        string s = path.ToString();
        int end = s.LastIndexOf("#{", StringComparison.Ordinal);
        if (!s.StartsWith(@"\\?\", StringComparison.Ordinal) || end <= 4) return null;
        return s.Substring(4, end-4).Replace('#', '\\');
    }

    // Return only the matching PnP instance. Never collect text or arbitrary keys.
    public static string Observe(string kind, int seconds) {
        IntPtr previous = SetThreadDpiAwarenessContext(new IntPtr(-4));
        if (previous == IntPtr.Zero) throw new InvalidOperationException("Cannot read physical pixel dimensions");
        try { return ObserveNative(kind, seconds); }
        finally { SetThreadDpiAwarenessContext(previous); }
    }

    static string ObserveNative(string kind, int seconds) {
        int width = GetSystemMetrics(0), height = GetSystemMetrics(1);
        IntPtr zero = IntPtr.Zero;
        const uint SS_NOTIFY = 0x0100; // STATIC otherwise returns HTTRANSPARENT.
        IntPtr window = CreateWindowEx(8, "STATIC", "TB371FC " + kind + " - F8, left click or tap",
            0x90000001 | SS_NOTIFY, 0, 0, width, height, zero, zero, zero, zero);
        if (window == zero) throw new InvalidOperationException("Interactive desktop required");
        var devices = new RawDevice[] { new RawDevice { page=1, usage=(ushort)(kind=="Keyboard" ? 6 : 2), target=window } };
        uint bytes = (uint)Marshal.SizeOf(typeof(RawDevice));
        bool registered = false;
        try {
            SetForegroundWindow(window);
            if (kind == "Touch") {
                const uint WM_NCHITTEST = 0x84;
                IntPtr center = new IntPtr(((height / 2) << 16) | (width / 2));
                if (SendMessageW(window, WM_NCHITTEST, UIntPtr.Zero, center).ToInt64() != 1) // HTCLIENT
                    throw new InvalidOperationException("Touch window does not accept client input");
            }
            if (kind == "Keyboard" || kind == "Mouse") {
                registered = RegisterRawInputDevices(devices, 1, bytes);
                if (!registered) throw new InvalidOperationException("Raw input registration failed");
            }
            IntPtr down = zero;
            uint contact = 0;
            var timer = Stopwatch.StartNew();
            while (timer.Elapsed.TotalSeconds < seconds) {
                Msg m;
                if (!PeekMessageW(out m, window, 0, 0, 1)) {
                    if (kind == "Display") {
                        IntPtr dc = GetDC(window);
                        try {
                            foreach (uint color in new uint[] {0x2266cc, 0xcc6622}) {
                                if (SetPixel(dc, 30, 30, color) != color || DwmFlush() != 0 || GetPixel(dc, 30, 30) != color)
                                    throw new InvalidOperationException("GDI readback failed");
                            }
                            return width + "x" + height;
                        } finally { ReleaseDC(window, dc); }
                    }
                    Thread.Sleep(5);
                    continue;
                }
                try {
                    if (kind == "Touch" && (m.message == 0x246 || m.message == 0x247)) {
                        Pointer p;
                        if (!GetPointerInfo((uint)(m.wparam.ToUInt64() & 65535), out p) || p.type != 2 ||
                            p.source == zero || (p.flags & 0x8000) != 0) continue;
                        if (m.message == 0x246) { down = p.source; contact = p.id; }
                        else if (down == p.source && contact == p.id) return Instance(down);
                    }
                    if (registered && m.message == 0xff) {
                        byte[] data = new byte[64];
                        uint length = (uint)data.Length;
                        uint count = GetRawInputData(m.lparam, 0x10000003, data, ref length, 24);
                        if (count == uint.MaxValue || count < 40) continue;
                        IntPtr device = new IntPtr(BitConverter.ToInt64(data, 8));
                        if (device == zero) continue;
                        uint type = BitConverter.ToUInt32(data, 0);
                        if (type == 1 && kind == "Keyboard" && BitConverter.ToUInt16(data, 30) == 0x77) {
                            if ((data[26] & 1) == 0) down = device;
                            else if (down == device) return Instance(down);
                        } else if (type == 0 && kind == "Mouse") {
                            if ((data[28] & 1) != 0) down = device;
                            if ((data[28] & 2) != 0 && down == device) return Instance(down);
                        }
                    }
                } finally { DispatchMessageW(ref m); }
            }
            throw new TimeoutException(kind + " input timeout");
        } finally {
            if (registered) {
                devices[0].flags = 1;
                devices[0].target = zero;
                RegisterRawInputDevices(devices, 1, bytes);
            }
            DestroyWindow(window);
        }
    }
}
