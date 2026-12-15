"""Developer step (not part of the user tool): cooks core/ = every stage's StageSkin repointed at its own music event + the event assets.
   One event per stage (slots.json, GUIDs from the template bank). The bank list (BankLookup) is not re-cooked: the bank name is unchanged.
   Needs the Unreal editor and the game CLOSED. The kit is put back afterwards (ini, StageSkins, temporary renderer duplicates).
   RE-RUN after a game update that changes a StageSkin (and rebuild BankLookup in the Stage Music Workshop if the update adds sound banks)."""
import os, shutil, subprocess, sys, hashlib, re, json
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/") + "/"; sys.path.insert(0, H)
import devpaths
K = devpaths.get("kit"); W = devpaths.get("music_workshop", required=False)      # W = optional private workshop (renderer notes, older skin backups)
INI = K + "Project/Config/DefaultGame.ini"; ED = K + "Engine/Binaries/Win64/"; C = K + "Project/Content/"
O = H + "dev/out/"; os.makedirs(O, exist_ok=True)
def md5(f): return hashlib.md5(open(f, "rb").read()).hexdigest()[:8]
tl = subprocess.run(["tasklist"], capture_output=True, text=True).stdout
assert "UnrealEditor" not in tl, "close the Unreal editor first"
slots = [s for s in json.load(open(H + "slots.json")) if "skin" in s]      # "override" slots: dev/patch_event_overrides.py, run at the end
skins = ["Maps/GameplayLevels/" + s["skin"] for s in slots]; evs = ["StageMusic/mus_stage_" + s["key"] for s in slots]
# Metal Refinery's kit skin is older than the live one (see the Stage Music Workshop notes)
if W:      # without the workshop the tracked dev/renderer_fix.json is used as it is
    fix = {}
    for s in json.load(open(W + "stages.json")):
        if s.get("renderer_fix"): fix[[x["key"] for x in slots if x["skin"] == s["skin"]][0]] = s["renderer_fix"]
    json.dump(fix, open(H + "dev/renderer_fix.json", "w"), indent=1)
bk = H + "dev/kit_skins/"; os.makedirs(bk, exist_ok=True)
for s in skins:
    n = os.path.basename(s) + ".uasset"; b = bk + n; wb = (W or H) + "backup/kit_skins/" + n
    if not os.path.exists(b): shutil.copy2(wb if os.path.exists(wb) else C + s + ".uasset", b)
    assert md5(b) == md5(C + s + ".uasset"), "kit skin is not the backed-up stock one: " + s
assert open(INI, "rb").read().count(b";+DirectoriesToNeverCook") == 0, "ini already opened by another job"
ini0 = O + "DefaultGame.before_cook.ini"; shutil.copy2(INI, ini0)
pk = ["/Game/" + x for x in skins + evs]; cook = H + "dev/cook"
try:
    r = subprocess.run([ED + "UnrealEditor-Cmd.exe", K + "Project/Rivals2.uproject", "-run=pythonscript", "-script=" + H + "dev/ue_core_skins.py", "-unattended", "-nosplash", "-stdout"], capture_output=True, text=True, errors="replace", env=dict(os.environ, SMT_TOOL_DIR=H))
    res = open(O + "ue_core_skins.txt").read(); print(res)
    assert "DONE" in res, "skin step did not finish"
    open(O + "cook_packages.txt", "w").write("+".join(pk))
    subprocess.run([sys.executable, H + "dev/ini_open.py", INI, O + "cook_packages.txt"], check=True)
    if os.path.exists(cook): shutil.rmtree(cook)
    r = subprocess.run([ED + "UnrealEditor-Cmd.exe", K + "Project/Rivals2.uproject", "-run=cook", "-targetplatform=Windows", "-versioned", "-cooksinglepackagenorefs",
                        "-PACKAGE=" + "+".join(pk), "-OutputDir=" + cook, "-unattended", "-nosplash", "-stdout"], capture_output=True, text=True, errors="replace")
    open(O + "cook.log", "w").write(r.stdout + r.stderr); print("cook exit", r.returncode)
finally:
    shutil.copy2(ini0, INI); print("ini restored", md5(INI))
    for s in skins: shutil.copy2(bk + os.path.basename(s) + ".uasset", C + s + ".uasset")
    if os.path.exists(O + "temp_assets.json"):
        for a in json.load(open(O + "temp_assets.json")):
            if os.path.exists(C + "Maps/GameplayLevels/" + a + ".uasset"): os.remove(C + "Maps/GameplayLevels/" + a + ".uasset"); print("removed temp asset", a)
        os.remove(O + "temp_assets.json")
    print("kit restored: skins", len(skins))
R = cook + "/Rivals2/Content/"
# checks against the live game: a cooked skin must reference everything the live skin does, except the stock music event
sys.path.insert(0, devpaths.get("color_swap")); import portraits
gp = portraits.GamePak(devpaths.get("game") + "Rivals2/Content/Paks/Rivals2-Windows.pak",
                       portraits.Oodle(K + "Engine/Binaries/DotNET/AutomationTool/AutomationScripts/BuildGraph/oo2core_9_win64.dll"))
def strs(d): return set(m.group().decode() for m in re.finditer(rb"[\x20-\x7e]{5,}", d))
ready = []; ures = open(O + "ue_core_skins.txt").read()
for s, sk, e in zip(slots, skins, evs):
    files = [x + ext for x in (sk, e) for ext in (".uasset", ".uexp")]
    if any(not os.path.exists(R + f) for f in files) or ("OK " + s["key"] + " ") not in ures: print("%-26s NOT COOKED" % s["stage"]); continue
    n = os.path.basename(sk); a = strs(gp.read_file(n + ".uasset")); b = strs(open(R + sk + ".uasset", "rb").read())
    lost = sorted(x for x in a - b if x.startswith("/Game/") or re.match(r"^[A-Za-z_]\w+$", x))
    ok = all("mus_stage" in x for x in lost) and ("/Game/" + e) in b and "ModMusicKeepLoaded" in b
    print("%-26s %s  live-only refs %s" % (s["stage"], "ok" if ok else "CHECK", lost))
    if ok:
        ready.append(s["key"])
        for f in files: os.makedirs(os.path.dirname(H + "core/Rivals2/Content/" + f), exist_ok=True); shutil.copy2(R + f, H + "core/Rivals2/Content/" + f)
json.dump(ready, open(H + "core/ready.json", "w")); print("ready:", len(ready), "of", len(slots))
subprocess.run([sys.executable, H + "dev/patch_live_skins.py"], check=True)      # "repoint" slots, then "override" slots: neither needs the kit
subprocess.run([sys.executable, H + "dev/patch_event_overrides.py"], check=True)
