q = chr(34)
p = "/tmp/win599-5c12bfa5/"
src = open(p + "launch599.py").read()
a = "FW = ROOT / " + q + "fw599/out/uefi.kernel" + q
b = "FW = ROOT / " + q + "fw2/out/uefi.kernel" + q
c = "RUN = ROOT / " + q + "run599" + q
d = "RUN = ROOT / " + q + "run599-iso" + q
assert a in src and c in src, (a in src, c in src)
src = src.replace(a, b).replace(c, d)
open(p + "launch599-iso.py", "w").write(src)
print("created; fw2:", b in src, "iso-dir:", d in src)