"""Developer step (not part of the user tool): rebuilds core/ BankLookup = the game's sound bank list + this tool's bank.
   RE-RUN AFTER EVERY GAME UPDATE THAT ADDS SOUND BANKS (a new character, usually): the game only loads the banks named in this list,
   so a list made before the update leaves the new banks silent. No mod kit update is needed: the new bank files are borrowed from the
   game install for the duration of the run.
   How: bank files the game has and the kit lacks + template/StageMod_Music*.bank are copied into the kit, the full editor is started once
   (the FMOD plugin rewrites BankLookup from the bank files it finds), BankLookup is cooked, and the kit is put back exactly
   (ini, BankLookup, AssetLookup, every file this run added under Content/FMOD removed).
   Needs the Unreal editor and the game CLOSED. About 5 minutes. The result is only copied into core/ if it names every bank of the live game."""
import os, shutil, subprocess, sys, hashlib, re, json, tempfile
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/") + "/"; sys.path.insert(0, H)
import devpaths
K = devpaths.get("kit"); G = devpaths.game_banks()
INI = K + "Project/Config/DefaultGame.ini"; ED = K + "Engine/Binaries/Win64/"; F = K + "Project/Content/FMOD/"; D = F + "Desktop/"
O = H + "dev/out/"; os.makedirs(O, exist_ok=True); PKG = "/Game/FMOD/PrivateIntegrationData/BankLookup"
def md5(f): return hashlib.md5(open(f, "rb").read()).hexdigest()[:8]
def tree(d): return set(os.path.join(r, f).replace("\\", "/") for r, _, fs in os.walk(d) for f in fs)
def banks(d): return set(m.group().decode() for m in re.finditer(rb"[A-Za-z0-9_ /.]+\.bank", d) if not m.group().startswith((b"/", b".")))
tl = subprocess.run(["tasklist"], capture_output=True, text=True).stdout
assert "UnrealEditor" not in tl, "close the Unreal editor first"
assert open(INI, "rb").read().count(b";+DirectoriesToNeverCook") == 0, "ini already opened by another job"
before = tree(F); keep = O + "kit_fmod_before/"; os.makedirs(keep, exist_ok=True)
for n in ("BankLookup.uasset", "AssetLookup.uasset"): shutil.copy2(F + "PrivateIntegrationData/" + n, keep + n)
ini0 = O + "DefaultGame.before_cook.ini"; shutil.copy2(INI, ini0)
mine = [f for f in os.listdir(H + "template") if f.endswith(".bank")]
borrowed = sorted(os.path.relpath(p, G).replace("\\", "/") for p in tree(G) if p.endswith(".bank")
                  and not os.path.exists(D + os.path.relpath(p, G)) and os.path.basename(p) not in mine)
print("borrowed from the game:", borrowed)
cook = H + "dev/cook_banklookup"
wait = "import unreal, time\nst = {'t0': None}\ndef tick(dt):\n    if st['t0'] is None: st['t0'] = time.time()\n" \
       "    if time.time() - st['t0'] > 60:\n        unreal.unregister_slate_post_tick_callback(h); unreal.SystemLibrary.quit_editor()\n" \
       "h = unreal.register_slate_post_tick_callback(tick)\n"
try:
    for b in borrowed: os.makedirs(os.path.dirname(D + b), exist_ok=True); shutil.copy2(G + b, D + b)
    for b in mine: shutil.copy2(H + "template/" + b, D + b)
    tmp = os.path.join(tempfile.gettempdir(), "smt_wait_quit.py").replace("\\", "/"); open(tmp, "w").write(wait)   # the script path must have no spaces
    with open(O + "editor_regen.log", "w") as lg:
        subprocess.run([ED + "UnrealEditor.exe", K + "Project/Rivals2.uproject", "-ExecCmds=py " + tmp, "-nosplash", "-nopause"], stdout=lg, stderr=lg, timeout=1500)
    print("BankLookup rewritten by the editor:", md5(F + "PrivateIntegrationData/BankLookup.uasset") != md5(keep + "BankLookup.uasset"))
    open(O + "cook_packages.txt", "w").write(PKG)
    subprocess.run([sys.executable, H + "dev/ini_open.py", INI, O + "cook_packages.txt"], check=True)
    if os.path.exists(cook): shutil.rmtree(cook)
    r = subprocess.run([ED + "UnrealEditor-Cmd.exe", K + "Project/Rivals2.uproject", "-run=cook", "-targetplatform=Windows", "-versioned", "-cooksinglepackagenorefs",
                        "-PACKAGE=" + PKG, "-OutputDir=" + cook, "-unattended", "-nosplash", "-stdout"], capture_output=True, text=True, errors="replace")
    open(O + "cook_banklookup.log", "w").write(r.stdout + r.stderr); print("cook exit", r.returncode)
finally:
    shutil.copy2(ini0, INI); print("ini restored", md5(INI))
    for n in ("BankLookup.uasset", "AssetLookup.uasset"): shutil.copy2(keep + n, F + "PrivateIntegrationData/" + n)
    added = sorted(tree(F) - before)
    for p in added: os.remove(p)
    for b in borrowed:
        d = os.path.dirname(D + b)
        if os.path.isdir(d) and not os.listdir(d): os.rmdir(d)
    print("kit restored: BankLookup", md5(F + "PrivateIntegrationData/BankLookup.uasset"), "| files removed from the kit:", len(added))
    for p in added: print("   ", p[len(F):])
C = cook + "/Rivals2/Content/FMOD/PrivateIntegrationData/"
sys.path.insert(0, devpaths.get("color_swap")); import portraits
gp = portraits.GamePak(devpaths.get("game") + "Rivals2/Content/Paks/Rivals2-Windows.pak",
                       portraits.Oodle(K + "Engine/Binaries/DotNET/AutomationTool/AutomationScripts/BuildGraph/oo2core_9_win64.dll"))
live = banks(gp.read_file("BankLookup.uexp")); new = banks(open(C + "BankLookup.uexp", "rb").read())
print("bank list: live", len(live), "| new", len(new), "| added", sorted(new - live), "| MISSING", sorted(live - new))
assert not (live - new), "the cooked list lacks banks of the live game - core/ left as it was"
assert sorted(new - live) == sorted(mine), "the cooked list has unexpected extra banks - core/ left as it was"
T = H + "core/Rivals2/Content/FMOD/PrivateIntegrationData/"
for n in ("BankLookup.uasset", "BankLookup.uexp"): shutil.copy2(C + n, T + n); print("core/", n, os.path.getsize(T + n), md5(T + n))
