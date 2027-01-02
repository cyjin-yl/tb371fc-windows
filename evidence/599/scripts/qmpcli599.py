#!/usr/bin/env python3
"""Retargetable QMP client for win599 runs. argv: SOCK FRAMESDIR
input-send-event schema (QEMU 11.1, qapi/ui.json):
  {"type": "key", "data": {"data": {"down": B, "key": {"type": "qcode", "data": Q}}}}
  {"type": "btn", "data": {"data": {"button": "l", "down": B}}}
  {"type": "rel"|"abs", "data": {"data": {"axis": "x"|"y", "value": N}}}
ops (one per stdin line):
  frame NAME            screendump to FRAMES/NAME.ppm
  key TEXT              type TEXT (schema-B key events)
  hold QCODE down|up    hold a modifier (shift/meta_l/...)
  mouse X Y [click|down|up]   abs move (+btn l)
  rel DX DY             relative move
  sleep SECS
  raw CMD JSON          arbitrary QMP
  cont|stop|system_reset|quit|system_powerdown
"""
import json, socket, sys
import time

SOCK = sys.argv[1] if len(sys.argv) > 1 else "/tmp/win599-5c12bfa5/run599-oldbin/input.sock"
FRAMES = sys.argv[2] if len(sys.argv) > 2 else "/tmp/win599-5c12bfa5/run599-oldbin/frames"

UPPER = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7",
         "*": "8", "(": "9", ")": "0", "_": "minus", "+": "equal",
         "{": "bracket_left", "}": "bracket_right", "|": "backslash",
         ":": "semicolon", '"': "apostrophe", "<": "comma", ">": "dot",
         "?": "slash", "~": "grave_accent"}
NAMES = {" ": "spc", "\n": "ret", "\t": "tab", "-": "minus", "=": "equal",
         "[": "bracket_left", "]": "bracket_right", "\\": "backslash",
         ";": "semicolon", "'": "apostrophe", ",": "comma", ".": "dot",
         "/": "slash", "`": "grave_accent"}


def kev(down, qcode):
    return {"type": "key", "data": {"down": down,
                                             "key": {"type": "qcode", "data": qcode}}}


def key_events(text):
    ev = []
    for ch in text:
        if ch in UPPER:
            ev.append(kev(True, "shift"))
            ev.append(kev(True, UPPER[ch]))
            ev.append(kev(False, UPPER[ch]))
            ev.append(kev(False, "shift"))
        elif ch.isupper():
            ev.append(kev(True, "shift"))
            ev.append(kev(True, ch.lower()))
            ev.append(kev(False, ch.lower()))
            ev.append(kev(False, "shift"))
        else:
            q = NAMES.get(ch, ch)
            ev.append(kev(True, q))
            ev.append(kev(False, q))
    return ev


def main():
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(15)
    s.connect(SOCK)
    f = s.makefile("rw")
    seq = 0

    def call(cmd, args):
        nonlocal seq
        seq += 1
        f.write(json.dumps({"execute": cmd, "arguments": args, "id": seq}) + "\n")
        f.flush()
        while True:
            line = f.readline()
            if not line:
                raise SystemExit("qmp closed")
            msg = json.loads(line)
            if msg.get("id") == seq:
                return msg

    call("qmp_capabilities", {})
    for line in sys.stdin:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        op, _, arg = line.partition(" ")
        if op == "frame":
            path = FRAMES + "/" + arg + ".ppm"
            r = call("screendump", {"filename": path})
            print("frame", arg, r.get("return", r.get("error")))
        elif op == "key":
            r = call("input-send-event", {"events": key_events(arg)})
            print("key", repr(arg), r.get("return", r.get("error")))
        elif op == "kt":
            for ch in arg:
                r2 = call("input-send-event", {"events": key_events(ch)})
                if "error" in r2:
                    print("kt", repr(ch), r2.get("error"))
                time.sleep(1.2)
            print("kt", repr(arg), "typed")
        elif op == "kq":
            r = call("input-send-event", {"events": [kev(True, arg)]})
            print("kq", arg, r.get("return", r.get("error")))
            time.sleep(0.05)
            r = call("input-send-event", {"events": [kev(False, arg)]})
            time.sleep(0.05)
        elif op == "btn":
            b, _, d = arg.partition(" ")
            r = call("input-send-event", {"events": [
                {"type": "btn", "data": {"button": b, "down": d == "down"}}]})
            print("btn", arg, r.get("return", r.get("error")))
        elif op == "hold":
            k, _, d = arg.partition(" ")
            r = call("input-send-event", {"events": [kev(d == "down", k)]})
            print("hold", k, d, r.get("return", r.get("error")))
        elif op == "mouse":
            parts = arg.split()
            x, y = int(parts[0]), int(parts[1])
            ev = [{"type": "abs", "data": {"axis": "x", "value": x}},
                  {"type": "abs", "data": {"axis": "y", "value": y}}]
            if len(parts) > 2 and parts[2] in ("click", "down", "up"):
                if parts[2] != "up":
                    ev.append({"type": "btn", "data": {"button": "left", "down": True}})
                if parts[2] != "down":
                    ev.append({"type": "btn", "data": {"button": "left", "down": False}})
            r = call("input-send-event", {"events": ev})
            print("mouse", arg, r.get("return", r.get("error")))
        elif op == "rel":
            dx, dy = (int(v) for v in arg.split())
            r = call("input-send-event", {"events": [
                {"type": "rel", "data": {"axis": "x", "value": dx}},
                {"type": "rel", "data": {"axis": "y", "value": dy}}]})
            print("rel", arg, r.get("return", r.get("error")))
        elif op == "raw":
            name, _, rest = arg.partition(" ")
            r = call(name, json.loads(rest) if rest else {})
            print("raw", name, json.dumps(r.get("return", r.get("error")))[:2000])
        elif op == "sleep":
            time.sleep(float(arg))
            print("sleep", arg)
        elif op in ("cont", "stop", "system_reset", "quit", "system_powerdown"):
            r = call(op, {})
            print(op, r.get("return", r.get("error")))
        else:
            print("unknown op", op)
    s.close()


if __name__ == "__main__":
    main()