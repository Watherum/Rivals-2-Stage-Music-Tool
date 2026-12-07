"""Developer step (not part of the user tool): builds template/ = the empty music bank pair the tool fills in, with FMOD Studio's
command-line program. Needed only when the list of stages (slots.json) or the number of songs per stage changes; game updates do not need it.

What it builds (template_src/stage_music_import.js has the details): per slot one event that plays one of SONGS song events at random,
and one "split" event that plays the main menu slot or the character select slot by the game's menu parameter.
Every event keeps the GUID that template_src/guids.json lists for its name (the cooked files in core/ and slots.json carry them), new
events get a new one. Afterwards slots.json names each slot's song events and the split event.
   python dev/make_template.py        (set "fmod_studio" in local_paths.json: the folder that contains fmodstudiocl.exe)"""
import glob, json, os, re, shutil, subprocess, sys, wave
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/") + "/"; sys.path.insert(0, H)
import devpaths
FM = devpaths.get("fmod_studio") + "fmodstudiocl.exe"; S = H + "template_src/"; P = S + "project/"
SONGS = 10; SECONDS = 0.02; BANK = "StageMod_Music"; POOL = "mus_stage_pool"      # POOL: one event that picks from the songs of all the stages
STAGE_BUS = "{a96a7ac7-dce8-444f-8fd9-1cbbc852e044}"; MENU_BUS = "{c3bbd97e-a96e-4d7d-bc99-731ab4ddac40}"      # the game's own buses (bus:/Music/Gameplay/Stage, bus:/Music/Menu)
SPLIT = dict(event="mus_menu_split", bus=MENU_BUS, parameter="par_mus_menu", low="mus_menu_main", high="mus_menu_css", fadeMs=400)
EVENT = {"mainmenu": "mus_menu_main", "characterselect": "mus_menu_css"}      # every other slot: mus_stage_<key>
slots = json.load(open(H + "slots.json")); name = lambda s: EVENT.get(s["key"]) or "mus_stage_" + s["key"]
man = dict(bank=BANK, songs=SONGS, seconds=SECONDS, stageBus=STAGE_BUS, split=SPLIT, pool=POOL,
           slots=[dict(event=name(s), **({"bus": MENU_BUS} if s["tab"] == "menu" else {"pool": True})) for s in slots])
json.dump(man, open(P + "manifest.json", "w"), indent=1)
C = S + "clips/"; shutil.rmtree(C, ignore_errors=True); os.makedirs(C)      # outside the project: the script deletes the project's old audio files and imports these
for m in man["slots"]:                # a short silent clip per song: the tool replaces every one
    for i in range(1, SONGS + 1):
        w = wave.open(C + "%s_%02d.wav" % (m["event"], i), "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
        w.writeframes(b"\0" * round(SECONDS * 48000) * 4); w.close()
def studio(*args):
    r = subprocess.run([FM] + list(args) + ["rivals2.fspro"], cwd=P, capture_output=True, text=True, errors="replace"); out = r.stdout + r.stderr
    open(S + ("build.log" if "-build" in args else "import.log"), "w", encoding="utf8").write(out); return out
out = studio("-script", "../stage_music_import.js")
assert "[stagemusic] saved" in out, "the FMOD Studio script failed, see template_src/import.log"
made = json.load(open(S + "made.json")); os.remove(S + "made.json"); shutil.rmtree(C, ignore_errors=True)
keep = json.load(open(S + "guids.json")); keep = {(k if k.startswith("mus_") else EVENT.get(k) or "mus_stage_" + k): v for k, v in keep.items()}      # the first guids.json was keyed by slot key
swap = {made[n]: keep[n] for n in made if n in keep and keep[n] != made[n]}
for f in glob.glob(P + "Metadata/**/*.xml", recursive=True):      # the wanted GUIDs are written straight into the project files
    t = open(f, encoding="utf8", newline="").read(); t2 = re.sub(r"\{[0-9a-f-]{36}\}", lambda m: swap.get(m.group(), m.group()), t)
    if t2 != t: open(f, "w", encoding="utf8", newline="").write(t2)
    b = os.path.basename(f)[:-4]
    if b in swap: os.replace(f, os.path.dirname(f) + "/" + swap[b] + ".xml")
ids = {n: swap.get(g, g) for n, g in made.items()}; assert len(set(ids.values())) == len(ids)
json.dump(ids, open(S + "guids.json", "w"), indent=1)
out = studio("-build", "-banks", BANK, "-platforms", "Desktop")
assert "Build completed successfully" in out, "the bank build failed, see template_src/build.log"
for e in (".bank", ".assets.bank"): shutil.copyfile(S + "FMODCustomBanks/Desktop/" + BANK + e, H + "template/" + BANK + e)
for s in slots:
    if s["guid"] is None: s["guid"] = ids[name(s)]
    assert s["guid"] == ids[name(s)], "%s: its event GUID changed (%s -> %s); the cooked files in core/ still carry the old one" % (s["stage"], s["guid"], ids[name(s)])
    s["songs"] = [ids["%s_%02d" % (name(s), i)] for i in range(1, SONGS + 1)]
    if s["key"] == "characterselect": s["split"] = ids[SPLIT["event"]]
    if s["tab"] != "menu": s["pool"] = ids[POOL]
json.dump(slots, open(H + "slots.json", "w"), indent=1)
print("template built: %d slots x %d songs, %d events (%d kept their GUID), bank %.0f KB" % (len(slots), SONGS, len(ids), len(made) - len(swap) if False else sum(1 for n in made if n in keep), os.path.getsize(H + "template/" + BANK + ".bank") / 1e3))
