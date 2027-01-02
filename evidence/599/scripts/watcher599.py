#!/usr/bin/env python3
"""Watch run599-oldbin frames; when a bright desktop-level frame appears
(stable across 2 polls), fire the C02/C06/P03 sweep via qmpcli599.py."""
import glob, json, os, re, subprocess, sys, time

RUN = "/tmp/win599-5c12bfa5/run599-oldbin"
FRAMES = RUN + "/frames"
CLI = "/tmp/win599-5c12bfa5/qmpcli599.py"
THRESH = 100.0


def latest_ppm():
    ppm = [p for p in glob.glob(FRAMES + "/*.ppm")
           if re.fullmatch(r"\d+\.ppm", os.path.basename(p))]
    ppm.sort(key=lambda p: int(re.match(r"(\d+)", os.path.basename(p)).group(1)))
    return ppm[-1] if ppm else None


def mean(path):
    with open(path, "rb") as f:
        head = f.read(64)
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+(\d+)\s", head)
    if not m:
        return -1.0
    i1 = head.index(b"\n")
    i2 = head.index(b"\n", i1 + 1)
    i3 = head.index(b"\n", i2 + 1)
    with open(path, "rb") as f:
        f.seek(i3 + 1)
        data = f.read()
    step = max(1, len(data) // 200000)
    vals = data[::step]
    return sum(vals) / len(vals)


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


SWEEP = """
sleep 5
kq spc
sleep 60
frame w1
hold meta_l down
sleep 3
kq r
hold meta_l up
sleep 100
frame rundlg
kt cmd
sleep 30
kq ret
sleep 100
frame cmdwin
kt pnputil /enum-devices /class Net
sleep 30
kq ret
sleep 140
frame c06-live
kt pnputil /enum-devices /class Battery
sleep 30
kq ret
sleep 140
frame p03-live
rel 240 140
sleep 6
rel -240 -140
sleep 6
btn left down
sleep 2
btn left up
sleep 15
frame mouse-live
"""


def run_sweep():
    log("desktop detected; firing sweep")
    p = subprocess.Popen([sys.executable, CLI], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out, _ = p.communicate(SWEEP)
    log("sweep done rc=%s" % p.returncode)
    print(out[-4000:], flush=True)


def main():
    stable = 0
    last_mean = -1.0
    while True:
        p = latest_ppm()
        if p:
            m = mean(p)
            log("frame %s mean=%.2f" % (os.path.basename(p), m))
            if m >= THRESH and abs(m - last_mean) < 1.0:
                stable += 1
            elif m >= THRESH:
                stable = 1
            else:
                stable = 0
            last_mean = m
            if stable >= 2:
                run_sweep()
                return
        time.sleep(60)


if __name__ == "__main__":
    main()