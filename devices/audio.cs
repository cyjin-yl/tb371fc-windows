using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;

public static class TbAudio {
    [StructLayout(LayoutKind.Sequential, Pack=2)] struct Format {
        public ushort tag, channels;
        public uint rate, bytesPerSecond;
        public ushort align, bits, extra;
    }
    [StructLayout(LayoutKind.Sequential)] struct Header {
        public IntPtr data;
        public uint size, recorded;
        public UIntPtr user;
        public uint flags, loops;
        public IntPtr next, reserved;
    }
    [StructLayout(LayoutKind.Sequential, Size=12)] struct Position {
        public uint unit, value;
    }
    [DllImport("winmm")] static extern uint waveOutOpen(out IntPtr wave, uint device, ref Format format, IntPtr callback, IntPtr instance, uint flags);
    [DllImport("winmm")] static extern uint waveOutPrepareHeader(IntPtr wave, IntPtr header, uint size);
    [DllImport("winmm")] static extern uint waveOutWrite(IntPtr wave, IntPtr header, uint size);
    [DllImport("winmm")] static extern uint waveOutGetPosition(IntPtr wave, ref Position position, uint size);
    [DllImport("winmm")] static extern uint waveOutReset(IntPtr wave);
    [DllImport("winmm")] static extern uint waveOutUnprepareHeader(IntPtr wave, IntPtr header, uint size);
    [DllImport("winmm")] static extern uint waveOutClose(IntPtr wave);

    static void Check(uint result) {
        if (result != 0) throw new InvalidOperationException("waveOut error " + result);
    }
    public static uint Render() {
        Format format = new Format {tag=1, channels=2, rate=48000, bytesPerSecond=192000, align=4, bits=16};
        IntPtr wave;
        Check(waveOutOpen(out wave, uint.MaxValue, ref format, IntPtr.Zero, IntPtr.Zero, 0));
        int size = Marshal.SizeOf(typeof(Header));
        IntPtr header = Marshal.AllocHGlobal(size);
        IntPtr data = Marshal.AllocHGlobal(96000);
        bool prepared = false;
        try {
            Marshal.Copy(new byte[96000], 0, data, 96000);
            Marshal.StructureToPtr(new Header { data=data, size=96000 }, header, false);
            Check(waveOutPrepareHeader(wave, header, (uint)size));
            prepared = true;
            Position p = new Position {unit=2}; // TIME_SAMPLES
            Check(waveOutGetPosition(wave, ref p, 12));
            if (p.unit != 2 || p.value != 0) throw new InvalidOperationException("No fresh sample clock");
            Check(waveOutWrite(wave, header, (uint)size));
            var timer = Stopwatch.StartNew();
            while (timer.ElapsedMilliseconds < 5000) {
                Thread.Sleep(25);
                Check(waveOutGetPosition(wave, ref p, 12));
                Header h = (Header)Marshal.PtrToStructure(header, typeof(Header));
                if (p.unit == 2 && p.value > 0 && (h.flags & 1) != 0) return p.value;
            }
            throw new TimeoutException("No completed PCM buffer with sample progress");
        } finally {
            waveOutReset(wave);
            if (prepared) Check(waveOutUnprepareHeader(wave, header, (uint)size));
            waveOutClose(wave);
            Marshal.FreeHGlobal(data);
            Marshal.FreeHGlobal(header);
        }
    }
}
