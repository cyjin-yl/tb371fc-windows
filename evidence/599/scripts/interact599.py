import socket, json, time, sys
from pathlib import Path
RUN = Path("/tmp/win599-5c12bfa5/run599")
INP = str(RUN / "input.sock")

def handshake(path):
    s = socket.socket(socket.AF_UNIX); s.settimeout(8)
    s.connect(path)
    try: s.recv(65536)
    except Exception: pass
    s.sendall(b'{"execute":"qmp_capabilities"}\n'); time.sleep(0.2)
    try: s.recv(65536)
    except Exception: pass
    return s

def ev(s, qcode, down):
    s.sendall(json.dumps({"execute": "input-send-event",
        "arguments": {"events": [{"type": "key",
                      "data": {"type": 0, "down": down, "qcode": qcode}}]}}).encode() + b"\n")
    time.sleep(0.05)

def tap(s, qcode):
    ev(s, qcode, True); ev(s, qcode, False)

def shift_f10(s):
    ev(s, "leftshift", True); time.sleep(0.05)
    ev(s, "f10", True); ev(s, "f10", False); time.sleep(0.05)
    ev(s, "leftshift", False)

def tail_io():
    bs = [json.loads(l) for l in open(RUN / "blockstats.jsonl") if l.strip()]
    if not bs: return None, 0
    e = bs[-1]; r = w = 0
    for b in e.get("blockstats", []):
        nm = str(b.get("node-name", "")) + str(b.get("device", ""))
        if "lun0" in nm:
            st = b.get("stats", {}); r = st.get("rd_bytes", 0); w = st.get("wr_bytes", 0); break
    frames = [json.loads(l) for l in open(RUN / "frames.jsonl") if l.strip()]
    return (r, w, e.get("t", 0)), len(frames)

def main():
    s = handshake(INP)
    base, nf0 = tail_io()
    print("baseline lun0 (rd,wr,t), frames:", base, "framecount:", nf0, flush=True)
    tap(s, "esc"); tap(s, "esc"); time.sleep(0.3)
    shift_f10(s); time.sleep(8)
    for ch in "notepad":
        tap(s, ch)
    tap(s, "enter")
    print("injected Esc x2 + Shift+F10 + 'notepad' + Enter; watching 160s ...", flush=True)
    t0 = time.time(); last = base
    while time.time() - t0 < 160:
        time.sleep(15)
        cur, nf = tail_io()
        if cur and last:
            dr = cur[0] - last[0]; dw = cur[1] - last[1]; dt = cur[2] - last[2]
            print("  t+%3.0fs io=%s frames=%d d_rd=%d d_wr=%d (dt=%.0fs)" % (
                  time.time() - t0, cur, nf, dr, dw, dt), flush=True)
        last = cur
    s.close()

if __name__ == "__main__":
    try: main()
    except Exception:
        import traceback; traceback.print_exc(); sys.exit(1)