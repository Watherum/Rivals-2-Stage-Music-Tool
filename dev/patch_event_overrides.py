"""Developer step (not part of the user tool): makes the core/ files of the stages that take their music through an EVENT OVERRIDE.
   A slot in slots.json with "override" instead of "skin" is a stage whose StageSkin the mod kit does not have (a stage newer than the kit).
   Its music is changed by replacing the game's own music event asset with a copy that carries this tool's event id, which only works
   when no other stage uses that event (checked below; a stage that does and has a "repoint" slot of its own does not count: see
   patch_live_skins.py, which has to run first). The copy is the live game's cooked asset with 16 bytes changed, so this needs
   no Unreal editor and no mod kit update. cook_core.py runs this at its end. RE-RUN after a game update.
   The replaced event's own id is written to slots.json as "stock": the tool uses it to keep the game's main menu music playing when
   only the character select music is replaced."""
import os, sys, re, json, struct
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/") + "/"; sys.path.insert(0, H)
import devpaths
K = devpaths.get("kit"); sys.path.insert(0, devpaths.get("color_swap")); import portraits
gp = portraits.GamePak(devpaths.get("game") + "Rivals2/Content/Paks/Rivals2-Windows.pak",
                       portraits.Oodle(K + "Engine/Binaries/DotNET/AutomationTool/AutomationScripts/BuildGraph/oo2core_9_win64.dll"))
slots = json.load(open(H + "slots.json")); ready = json.load(open(H + "core/ready.json")); gp._load_index()
def strs(d): return set(m.group().decode() for m in re.finditer(rb"[\x20-\x7e]{5,}", d))
users = {}                                    # event package -> live StageSkins that name it
for n in gp._entries:
    if n.startswith("StageSkin_") and n.endswith(".uasset"):
        for s in strs(gp.read_file(n)):
            if s.startswith("/Game/FMOD/Events/"): users.setdefault(s, []).append(n[:-7])
for s in slots:
    if "override" not in s: continue
    rel = s["override"]; n = os.path.basename(rel); ok = False
    try:
        assert gp.directory_of(n + ".uasset") == "Rivals2/Content/" + os.path.dirname(rel) + "/", "the game has no such event asset"
        moved = [os.path.basename(r["repoint"]) for r in slots if r.get("shares") == rel and r["key"] in ready]      # skins the tool points at another asset
        u = [x for x in users.get("/Game/" + rel, []) if x not in moved]; want = [s["live_skin"]] if s.get("live_skin") else []      # no live_skin = not stage music (the main menu)
        assert u == want, "the event is used by the stages %s, expected %s" % (u, want)
        a = gp.read_file(n + ".uasset"); e = bytearray(gp.read_file(n + ".uexp"))
        # cooked FMODEvent: 2 header bytes (one property), the event id as 4 little-endian uint32, 4 zero bytes, package end tag
        assert len(e) == 26 and e[:2] == b"\x00\x03" and e[18:22] == b"\0\0\0\0" and e[22:] == b"\xc1\x83\x2a\x9e", "unexpected event asset layout"
        s["stock"] = "{%08x-%04x-%04x-%04x-%04x%08x}" % ((lambda a, b, c, d: (a, b >> 16, b & 0xffff, c >> 16, c & 0xffff, d))(*struct.unpack("<4I", e[2:18])))      # the game's own event: kept so the tool can still play it
        h = s["guid"].strip("{}").replace("-", ""); e[2:18] = struct.pack("<4I", *(int(h[i:i + 8], 16) for i in (0, 8, 16, 24)))
        os.makedirs(os.path.dirname(H + "core/Rivals2/Content/" + rel), exist_ok=True)
        open(H + "core/Rivals2/Content/" + rel + ".uasset", "wb").write(a); open(H + "core/Rivals2/Content/" + rel + ".uexp", "wb").write(bytes(e)); ok = True
        print("%-26s ok  %s -> %s" % (s["stage"], n, s["guid"]))
    except AssertionError as x: print("%-26s NOT READY: %s" % (s["stage"], x))
    ready = [k for k in ready if k != s["key"]] + ([s["key"]] if ok else [])
for s in slots:                               # a slot that plays through another slot's event (character select: the main menu's) is ready when that one is
    if "with" in s: ready = [k for k in ready if k != s["key"]] + ([s["key"]] if s["with"] in ready else [])
json.dump(ready, open(H + "core/ready.json", "w")); json.dump(slots, open(H + "slots.json", "w"), indent=1); print("ready:", len(ready), "of", len(slots))
