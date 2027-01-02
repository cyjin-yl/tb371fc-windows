import json
from pathlib import Path
RUN = Path("/tmp/win599-5c12bfa5/run599")

lines = [json.loads(l) for l in open(RUN / "frames.jsonl") if l.strip()]
prev = None
changes = []
for e in lines:
    if e["sha"] != prev:
        changes.append((e["t"], e["sha"][:12]))
        prev = e["sha"]
print("frames total:", len(lines), "last t:", lines[-1]["t"])
print("sha changes (t, sha12), last 15:")
for t, s in changes[-15:]:
    print("  t=%8.1f %s" % (t, s))
print("distinct shas:", len(set(e["sha"] for e in lines)))

bs = [json.loads(l) for l in open(RUN / "blockstats.jsonl") if l.strip()]
print("\nblockstats entries:", len(bs))

def lun0(e):
    arr = e.get("blockstats", [])
    for b in arr:
        nm = str(b.get("qemu", {}).get("node-name", "")) + str(b.get("device", ""))
        if "lun0" in nm:
            st = b.get("stats", {})
            return st.get("rd_bytes", 0), st.get("wr_bytes", 0)
    if arr:
        st = arr[0].get("stats", {})
        return st.get("rd_bytes", 0), st.get("wr_bytes", 0)
    return 0, 0

step = max(1, len(bs) // 12)
prevr = prevw = None
for e in bs[::step]:
    r, w = lun0(e)
    dr = r - prevr if prevr is not None else 0
    dw = w - prevw if prevw is not None else 0
    print("  t=%8.1f rd=%13d wr=%13d d_rd=%10d d_wr=%9d" % (e.get("t", 0), r, w, dr, dw))
    prevr = r
    prevw = w

if bs:
    print("\nlast blockstats[0] keys:", list(bs[-1].get("blockstats", [{}])[0].keys()))

st = [json.loads(l) for l in open(RUN / "status.jsonl") if l.strip()]
print("status entries:", len(st))
if st:
    print("status last:", st[-1])