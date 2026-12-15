"""Developer step (not part of the user tool): makes the core/ files of the stages whose StageSkin the mod kit does not have and whose
   music event is shared with another stage, so that an event override (patch_event_overrides.py) would change both.
   A slot in slots.json with "repoint" instead of "skin" is such a stage. Its core/ files are
     - the live game's own cooked StageSkin with one change: the music event it names is another asset (a name of the same length, so
       no offset in the file moves; the name hashes that follow a name are not read by the game),
     - that asset: a copy of the game's event asset under the new name, carrying this tool's event id.
   Written to slots.json: "event" (the new asset), "shares" (the game's event the skin named) and "stock" (that event's id). The tool
   adds the repointed skin, playing the stock id, to a build that overrides the shared event for the other stage only.
   Needs no Unreal editor and no mod kit update. cook_core.py runs this before patch_event_overrides.py. RE-RUN after a game update."""
import os, sys, re, json, struct
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/") + "/"; sys.path.insert(0, H)
import devpaths
K = devpaths.get("kit"); sys.path.insert(0, devpaths.get("color_swap")); import portraits
gp = portraits.GamePak(devpaths.get("game") + "Rivals2/Content/Paks/Rivals2-Windows.pak",
                       portraits.Oodle(K + "Engine/Binaries/DotNET/AutomationTool/AutomationScripts/BuildGraph/oo2core_9_win64.dll"))
slots = json.load(open(H + "slots.json")); ready = json.load(open(H + "core/ready.json")); gp._load_index()
C = H + "core/Rivals2/Content/"
def strs(d): return set(m.group().decode() for m in re.finditer(rb"[\x20-\x7e]{5,}", d))
def fstr(t): return struct.pack("<i", len(t) + 1) + t.encode() + b"\0"      # a name as the file stores it: length, text, zero byte
def rename(d, pairs, counts):
    for (old, new), c in zip(pairs, counts):
        assert len(old) == len(new) and d.count(fstr(old)) == c, "unexpected layout: %s is there %d times, expected %d" % (old, d.count(fstr(old)), c)
        d = d.replace(fstr(old), fstr(new))
    return d
def guid(e): return "{%08x-%04x-%04x-%04x-%04x%08x}" % ((lambda a, b, c, d: (a, b >> 16, b & 0xffff, c >> 16, c & 0xffff, d))(*struct.unpack("<4I", e[2:18])))
def save(rel, a, e):
    os.makedirs(os.path.dirname(C + rel), exist_ok=True); open(C + rel + ".uasset", "wb").write(a); open(C + rel + ".uexp", "wb").write(e)
for s in slots:
    if "repoint" not in s: continue
    rel = s["repoint"]; n = os.path.basename(rel); ok = False
    try:
        assert n + ".uasset" in gp._entries and gp.directory_of(n + ".uasset") == "Rivals2/Content/" + os.path.dirname(rel) + "/", "the game has no such StageSkin"
        a = gp.read_file(n + ".uasset"); x = gp.read_file(n + ".uexp")
        ev = sorted(t for t in strs(a) if t.startswith("/Game/FMOD/Events/Music/")); assert len(ev) == 1, "the skin names the music events %s" % ev
        old = ev[0]; on = os.path.basename(old); nn = ("smt_" + s["key"] + "_" * len(on))[:len(on)]; new = os.path.dirname(old) + "/" + nn
        assert nn + ".uasset" not in gp._entries, "the game has an asset named %s" % nn
        assert gp.directory_of(on + ".uasset") == "Rivals2/Content/" + os.path.dirname(old[6:]) + "/", "the game has no such event asset"
        ea = gp.read_file(on + ".uasset"); ee = bytearray(gp.read_file(on + ".uexp"))
        assert len(ee) == 26 and ee[:2] == b"\x00\x03" and ee[18:22] == b"\0\0\0\0" and ee[22:] == b"\xc1\x83\x2a\x9e", "unexpected event asset layout"
        a2 = rename(a, [(old, new), (on, nn)], [1, 1])                 # the skin: the event's package and its object name
        ea2 = rename(ea, [(old, new), (on, nn)], [2, 1])               # the event: package name (twice: file header and name list) and object name
        assert on.encode() not in a2 and on.encode() not in ea2 and len(a2) == len(a) and len(ea2) == len(ea)
        s["event"] = new[6:]; s["shares"] = old[6:]; s["stock"] = guid(ee)
        h = s["guid"].strip("{}").replace("-", ""); ee[2:18] = struct.pack("<4I", *(int(h[i:i + 8], 16) for i in (0, 8, 16, 24)))
        save(rel, a2, x); save(s["event"], ea2, bytes(ee)); ok = True
        print("%-26s ok  %s: %s -> %s = %s" % (s["stage"], n, on, nn, s["guid"]))
    except AssertionError as e: print("%-26s NOT READY: %s" % (s["stage"], e))
    ready = [k for k in ready if k != s["key"]] + ([s["key"]] if ok else [])
json.dump(ready, open(H + "core/ready.json", "w")); json.dump(slots, open(H + "slots.json", "w"), indent=1); print("ready:", len(ready), "of", len(slots))
