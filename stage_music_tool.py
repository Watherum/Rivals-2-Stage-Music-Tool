"""Stage Music Tool: pick music files, loop points and volume for each Rivals 2 stage and menu, then build + install the music bank.
A stage can have several songs (one is picked at random each time the stage starts); the Waveform tab (waveview.py) shows a file's waveform.
No FMOD Studio needed: bankpatch.py writes the bank from template/. Needs ffmpeg on PATH (decoding, loudness).
   python stage_music_tool.py            the window
   python stage_music_tool.py --build <dir>   build from settings.json into <dir> without the window (for checks)"""
import hashlib, json, os, re, subprocess, sys, threading, shutil, struct, tempfile, time, wave, zlib
VERSION = "2.1.0"                                 # raise this before every release; the release's tag on GitHub must be the same number (v1.1.0)
REPO = "Watherum/Rivals-2-Stage-Music-Tool"
UPDATE_API = "https://api.github.com/repos/%s/releases/latest" % REPO       # the newest published release
UPDATE_FROM = "https://github.com/%s/releases/download/" % REPO            # the only place an update is ever downloaded from
FROZEN = getattr(sys, "frozen", False)            # packaged exe (build_exe.py): files live inside the exe, settings in %APPDATA%
H = (sys._MEIPASS if FROZEN else os.path.dirname(os.path.abspath(__file__))).replace("\\", "/") + "/"
DATA = (os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Rivals 2 Stage Music Tool").replace("\\", "/") + "/") if FROZEN else H
os.makedirs(DATA, exist_ok=True)
sys.path.insert(0, H)
import bankpatch, pakwriter
def find_ffmpeg():
    """ffmpeg packed into the exe, else next to the exe / script, else on PATH"""
    for d in (H, os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))):
        if os.path.isfile(os.path.join(d, "ffmpeg.exe")): return os.path.join(d, "ffmpeg.exe")
    return shutil.which("ffmpeg")
FFMPEG = find_ffmpeg(); bankpatch.FFMPEG = FFMPEG or "ffmpeg"
NO_FFMPEG = "ffmpeg was not found. Put ffmpeg.exe next to this program (or install ffmpeg) and start it again."
def ff(args, **kw):
    if not FFMPEG: raise RuntimeError(NO_FFMPEG)
    return subprocess.run([FFMPEG] + args, capture_output=True, stdin=subprocess.DEVNULL, **NOWIN, **kw)
RATE = 48000; TARGET_LUFS = -20.9; VOL_MIN, VOL_MAX = -24.0, 6.0
BANK = "StageMod_Music"; PAK = "StageMods_Music_P.pak"
SLOTS = json.load(open(H + "slots.json"))        # one per Rivals stage / menu: key, guid (its music event), songs (the song events it picks from), stage, skin, tab
SLOT = {s["key"]: s for s in SLOTS}; MAX_SONGS = min(len(s["songs"]) for s in SLOTS)
CORE = H + "core/Rivals2/Content/"                # cooked files: bank list + every stage's repointed StageSkin + its music event asset
READY = set(json.load(open(H + "core/ready.json")))   # stages whose cooked skin is in core/
TABS = [("competitive", "Competitive Stages"), ("casual", "Casual Stages"), ("menu", "Menus")]      # + the Waveform tab
NOWIN = dict(creationflags=0x08000000) if os.name == "nt" else {}
# colours of the two looks: the widgets are the same in both, only the colours differ. "wave" = the Waveform tab's own colours (waveview.py)
THEMES = {
    "light": dict(bg="#eeedf5", panel="#f6f5fa", field="#ffffff", fg="#1c1b29", dim="#5f5c75", red="#c62828", green="#1b7a2f", grey="#8c8aa0", accent="#5a4bc4", box="#7a7791",
                  button="#dddbea", hover="#cdc9ea", border="#b3b0c8", sel="#5a4bc4", selfg="#ffffff", thumb="#dddbea", thumbhi="#cdc9ea", head="#d3d0e8", headbtn="#f6f5fa",
                  wave=dict(bg="#ffffff", wave="#4a6fa5", wave2="#9bb3d4", grid="#e3e6ea", line="#c9ccd1", text="#5f5c75", cursor="#0a58ca", start="#1a7f37", end="#b00020",
                            loop="#eef6ee", play="#d9822b", edge="#b3b0c8", none="#999999", tip="#ffffe1", tipfg="#222222", tipedge="#222222")),
    # dark: the neutral greys and the blue of the Rivals 2 Graphic Generator
    "dark": dict(bg="#1c1c1c", panel="#2b2b2b", field="#3b3b3b", fg="#ffffff", dim="#a6a6a6", red="#ff8a82", green="#6fd68a", grey="#999999", accent="#2d8cff", box="#7a7a7a",
                 button="#3b3b3b", hover="#474747", border="#4a4a4a", sel="#0078d4", selfg="#ffffff", thumb="#5a5a5a", thumbhi="#6a6a6a", head="#2b2b2b", headbtn="#3b3b3b",
                 wave=dict(bg="#141414", wave="#5f8fbf", wave2="#44607c", grid="#2b2b2b", line="#4a4a4a", text="#a6a6a6", cursor="#ffffff", start="#6fd68a", end="#ff8a82",
                           loop="#1b2a1f", play="#f0a653", edge="#4a4a4a", none="#999999", tip="#3b3b3b", tipfg="#ffffff", tipedge="#7a7a7a")),
}
def system_theme():
    """dark when Windows is set to dark apps, else light: the look a first start gets"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"
    except Exception: return "light"
def dark_title_bar(win, on):
    try:
        import ctypes
        win.update_idletasks(); h = ctypes.windll.user32.GetParent(win.winfo_id()); v = ctypes.c_int(1 if on else 0)
        for attr in (20, 19):                               # 20 = dark title bar (19 on older Windows 10)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(h, attr, ctypes.byref(v), 4) == 0: break
        ctypes.windll.user32.SetWindowPos(h, 0, 0, 0, 0, 0, 0x0027)        # frame changed: redraw the title bar now
    except Exception: pass

def tidy(tracks):
    """tracks as saved ({slot key: one track, or a list of tracks}) -> {slot key: [track, ...]}: only slots this version knows,
    only tracks with a file, at most MAX_SONGS per slot, slots without a song left out"""
    out = {}
    for k, v in (tracks or {}).items():
        v = [v] if isinstance(v, dict) else v if isinstance(v, list) else []
        v = [t for t in v if isinstance(t, dict) and isinstance(t.get("file"), str) and t["file"]][:MAX_SONGS]
        if k in SLOT and v: out[k] = v
    return out
def pack(tracks):
    """the saved form: a slot with one song is stored as that track alone, which is what versions before 2.0 wrote and can read"""
    return {k: (v[0] if len(v) == 1 else v) for k, v in tracks.items() if v}
def load_settings():
    try: s = json.load(open(DATA + "settings.json"))
    except Exception: s = {}
    s.setdefault("install_dir", ""); s.setdefault("preset", "")     # a fresh install starts empty: the user sets the game folder (Browse / Detect)
    s["tracks"] = tidy(s.get("tracks") if isinstance(s.get("tracks"), dict) else {})
    return s
def save_settings(s):
    with open(DATA + "settings.json.tmp", "w") as f: json.dump(dict(s, tracks=pack(s["tracks"])), f, indent=1)
    os.replace(DATA + "settings.json.tmp", DATA + "settings.json")
PRESETS = DATA + "presets/"                       # one file per preset: <name>.json = {"tracks": {slot key: track, or a list of tracks}}
AUDIO_TYPES = [("Audio", "*.wav *.mp3 *.ogg *.flac *.m4a *.opus *.aac *.wma *.brstm *.aiff *.nus3audio"), ("All files", "*.*")]
def preset_names():
    try: return sorted((f[:-5] for f in os.listdir(PRESETS) if f.lower().endswith(".json")), key=str.lower)
    except OSError: return []
def preset_name(txt):
    """what the user typed -> a preset name that also works as a file name; ValueError with the reason otherwise"""
    n = " ".join(txt.split()).rstrip(". ")
    if not n: raise ValueError("Type a name for the preset.")
    if len(n) > 60 or re.search(r'[\\/:*?"<>|]', n): raise ValueError('A preset name can be up to 60 characters long and cannot contain any of  \\ / : * ? " < > |')
    return n
def load_preset(name):
    try:
        with open(PRESETS + name + ".json", encoding="utf8") as f: t = json.load(f)["tracks"]
        ok = lambda v: isinstance(v, dict) and isinstance(v.get("file"), str)
        if not isinstance(t, dict) or not all(ok(v) or (isinstance(v, list) and all(ok(x) for x in v)) for v in t.values()): raise ValueError
    except Exception: raise RuntimeError('The preset "%s" could not be read: its file is missing or damaged.' % name)
    return tidy(t)                                 # a stage this version does not know is left out
def save_preset(name, tracks):
    os.makedirs(PRESETS, exist_ok=True)
    with open(PRESETS + name + ".json.tmp", "w", encoding="utf8") as f: json.dump({"tracks": pack(tracks)}, f, indent=1)
    os.replace(PRESETS + name + ".json.tmp", PRESETS + name + ".json")
def delete_preset(name):
    try: os.remove(PRESETS + name + ".json")
    except FileNotFoundError: pass
    except OSError as e: raise RuntimeError("The preset could not be deleted:\n%s" % e)
def missing_tracks(tracks):
    """(slot key, song number from 0) of every song whose music file is no longer there, in window order"""
    return [(s["key"], i) for s in SLOTS for i, t in enumerate(tracks.get(s["key"], [])) if not os.path.isfile(t["file"])]
def relink_presets(moved, skip=None):
    """moved = {lost path: where that file is now}: the same lost file in the other presets is pointed at its new place too -> their names"""
    done = []
    for n in preset_names() if moved else []:
        if n == skip: continue
        try: t = load_preset(n)
        except RuntimeError: continue
        hit = [v for l in t.values() for v in l if v["file"] in moved and not os.path.isfile(v["file"])]
        for v in hit: v["file"] = moved[v["file"]]
        if hit: save_preset(n, t); done.append(n)
    return done
def track_sig(tracks):
    """a set of tracks in a form that compares equal exactly when the window would show the same thing"""
    tm = lambda v: fmt_time(v) if isinstance(v, (int, float)) else ""
    return {(k, i): (os.path.normcase(os.path.normpath(t["file"])), tm(t.get("loop_start")), tm(t.get("loop_end")), "%.1f" % float(t.get("volume_db", 0.0))) for k, l in tracks.items() for i, t in enumerate(l)}
def song_title(slot, i, n):
    """how one song of a slot is named in messages: the stage, plus its number when the stage has several"""
    return slot["stage"] if n < 2 else "%s (song %d)" % (slot["stage"], i + 1)
def find_install():
    """Rivals 2 folder from the Steam libraries"""
    roots = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k: steam = winreg.QueryValueEx(k, "SteamPath")[0]
        roots.append(steam)
        roots += re.findall(r'"path"\s+"([^"]+)"', open(steam + "/steamapps/libraryfolders.vdf", encoding="utf8", errors="replace").read())
    except Exception: pass
    for r in roots:
        p = r.replace("\\\\", "/").replace("\\", "/") + "/steamapps/common/Rivals 2"
        if os.path.isdir(p + "/Rivals2/Content"): return p
    return None
def game_dirs(install):
    c = install.rstrip("/\\") + "/Rivals2/Content"
    return c + "/FMOD/Desktop", c + "/Paks/Mods"
_REV = bytes(int("{:08b}".format(i)[::-1], 2) for i in range(256))
def ogg_crc(b):
    """Ogg's checksum (CRC-32 without bit reflection, start 0), computed with zlib's reflected one on bit-reversed bytes"""
    return int("{:032b}".format(zlib.crc32(b.translate(_REV), 0xFFFFFFFF) ^ 0xFFFFFFFF)[::-1], 2)
def nus3_to_ogg(path):
    """.nus3audio (Smash Ultimate music: Switch Opus inside a NUS3 wrapper) -> path of an Ogg Opus copy that ffmpeg reads.
    The Opus packets are copied as they are (no re-encode); the file's loop points go in as LOOPSTART / LOOPEND tags.
    A file with several tracks gives its first one."""
    st = os.stat(path); out = os.path.join(tempfile.gettempdir(), "stage_music_nus3")
    out = os.path.join(out, hashlib.md5(("%s|%s|%s" % (os.path.abspath(path), st.st_mtime_ns, st.st_size)).encode()).hexdigest() + ".ogg")
    if os.path.isfile(out): return out
    d = open(path, "rb").read(); bad = RuntimeError("This nus3audio file could not be read (only Opus music, as Smash Ultimate uses for its songs, is supported).")
    if d[:4] != b"NUS3" or d[8:16] != b"AUDIINDX": raise bad
    o = 16 + 8 + struct.unpack_from("<I", d, 16)[0]; a = None
    while o + 8 <= len(d) and a is None:                       # sections: TNID NMOF ADOF (offset + size of each track) TNNM JUNK PACK
        tag, sz = d[o:o + 4], struct.unpack_from("<I", d, o + 4)[0]
        if tag == b"ADOF" and sz >= 8: a = struct.unpack_from("<I", d, o + 8)[0]
        o += 8 + sz
    try:
        if a is None or d[a:a + 4] != b"OPUS": raise bad
        samples, ch, rate, ls, le = struct.unpack_from(">5i", d, a + 8)           # big-endian track header
        h = a + struct.unpack_from(">I", d, a + 0x20)[0]                             # Switch Opus header (little-endian)
        if struct.unpack_from("<I", d, h)[0] != 0x80000001 or not 1 <= ch <= 2 or rate <= 0: raise bad
        skip = struct.unpack_from("<H", d, h + 0x1C)[0]; p = h + struct.unpack_from("<I", d, h + 0x10)[0]
        if struct.unpack_from("<I", d, p)[0] != 0x80000004: raise bad
        end = min(len(d), p + 8 + struct.unpack_from("<I", d, p + 4)[0]); p += 8; pk = []
        while p + 8 <= end:                                                          # each packet: size (big-endian), 4 bytes of encoder state, data
            n = struct.unpack_from(">I", d, p)[0]
            if not n or p + 8 + n > end: break
            pk.append(d[p + 8:p + 8 + n]); p += 8 + n
    except struct.error: raise bad
    if not pk: raise bad
    def dur(b):                                                                      # samples (at 48 kHz) in one Opus packet, from its first byte
        c = b[0] >> 3; f = (480, 960, 1920, 2880)[c & 3] if c < 12 else (480, 960)[c & 1] if c < 16 else (120, 240, 480, 960)[c & 3]
        return f * ((1, 2, 2)[b[0] & 3] if b[0] & 3 < 3 else (b[1] & 63 if len(b) > 1 else 0))
    k = RATE / rate; total = skip + round(samples * k) if samples > 0 else None
    tags = ["LOOPSTART=%d" % round(ls * k), "LOOPEND=%d" % round(le * k)] if 0 <= ls < le else []
    vendor = b"Stage Music Tool"; com = b"OpusTags" + struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", len(tags))
    for t in tags: com += struct.pack("<I", len(t)) + t.encode()
    pages = [([b"OpusHead" + struct.pack("<BBHIhB", 1, ch, skip, rate, 0, 0)], 0), ([com], 0)]; cur = []; segs = 0; pos = 0
    for b in pk:
        s = len(b) // 255 + 1
        if cur and (segs + s > 255 or len(cur) >= 50): pages.append((cur, pos)); cur = []; segs = 0
        cur.append(b); segs += s; pos += dur(b)
    pages.append((cur, min(pos, total) if total else pos)); buf = bytearray()
    for i, (ps, gran) in enumerate(pages):
        lace = b"".join(b"\xff" * (len(b) // 255) + bytes([len(b) % 255]) for b in ps)
        pg = bytearray(b"OggS" + struct.pack("<BBqIIIB", 0, 2 if i == 0 else 4 if i == len(pages) - 1 else 0, gran, 0x52325354, i, 0, len(lace)) + lace + b"".join(ps))
        pg[22:26] = struct.pack("<I", ogg_crc(bytes(pg))); buf += pg
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out + ".tmp", "wb") as f: f.write(buf)
    os.replace(out + ".tmp", out)
    return out
def readable(path):
    """the file ffmpeg should open for this music file"""
    return nus3_to_ogg(path) if path.lower().endswith(".nus3audio") else path
def decode(path):
    """whole file -> 48 kHz stereo s16 bytes"""
    src = readable(path)
    r = ff(["-hide_banner", "-loglevel", "error", "-i", src, "-vn", "-ac", "2", "-ar", str(RATE), "-f", "s16le", "-"])
    if r.returncode or not r.stdout: raise RuntimeError("Could not read this audio file:\n" + r.stderr.decode(errors="replace")[-400:])
    if src != path:                       # nus3audio: cut to the exact length its header gives (ffmpeg does not always drop the padding of the last packet)
        d = open(src, "rb").read(); n = struct.unpack_from("<q", d, d.rfind(b"OggS") + 6)[0] - struct.unpack_from("<H", d, 38)[0]
        if n > 0: return r.stdout[:n * 4]
    return r.stdout
def loudness(path):
    path = readable(path)
    r = ff(["-hide_banner", "-nostats", "-i", path, "-vn", "-af", "ebur128", "-f", "null", "-"], text=True, errors="replace").stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r)
    return float(m[-1]) if m else None
def auto_volume(path):
    l = loudness(path)
    return 0.0 if l is None else round(max(VOL_MIN, min(0.0, TARGET_LUFS - l)), 1)
def loop_tags(path):
    """LOOPSTART / LOOPLENGTH / LOOPEND tags (samples at the file's rate), as game rips often carry -> (start s, end s) or None"""
    try:
        path = readable(path)
        r = ff(["-hide_banner", "-i", path], text=True, errors="replace").stderr      # ffmpeg's own description of the file
        m = re.search(r"Audio:.*?(\d+) Hz", r); rate = int(m.group(1)) if m else None
        tags = {k.upper(): int(v) for k, v in re.findall(r"(?im)^\s*(LOOPSTART|LOOPEND|LOOPLENGTH)\s*:\s*(\d+)\s*$", r)}
        if rate and "LOOPSTART" in tags:
            a = tags["LOOPSTART"]; e = tags.get("LOOPEND") or (a + tags["LOOPLENGTH"] if "LOOPLENGTH" in tags else None)
            return a / rate, (e / rate if e else None)
    except Exception: pass
    return None
def parse_time(txt):
    """'' -> None, '12.5' -> 12.5, '1:02.5' -> 62.5"""
    txt = txt.strip()
    if not txt: return None
    v = 0.0
    for p in txt.split(":"): v = v * 60 + float(p)
    if v < 0: raise ValueError
    return v
def fmt_time(v): return "" if v is None else ("%.6f" % v).rstrip("0").rstrip(".")
def track_frames(pcm, t):
    """applies loop end (the audio is cut there) -> (pcm, frames, loop start frame)"""
    n = len(pcm) // 4; le = t.get("loop_end"); ls = t.get("loop_start") or 0.0
    if le is not None: n = max(1, min(n, round(le * RATE)))
    lsf = round(ls * RATE)
    if lsf >= n: raise RuntimeError("the loop start (%.3f s) is not before the end of the track (%.3f s)" % (ls, n / RATE))
    return pcm[:n * 4], n, lsf
def core_files(s):
    """core/ files (without extension) that give one slot its music: its stage definition pointed at this tool's event + that event,
    or, for a slot the mod kit has no stage definition for ("override": a stage newer than the kit, the main menu), the game's own music
    event replaced by one that plays this tool's event. Character select ("with") plays through the main menu's replaced event"""
    if "with" in s: return core_files(SLOT[s["with"]])
    if "repoint" in s: return [s["repoint"], s["event"]]      # a stage the kit lacks that shares its music event with another stage: the game's own stage definition pointed at an event of its own
    return [s["override"]] if "override" in s else ["Maps/GameplayLevels/" + s["skin"], "StageMusic/mus_stage_" + s["key"]]
def event_asset(uexp, guid):
    """a cooked FMOD event asset's .uexp with another event id written in: 2 header bytes, the id as 4 little-endian uint32, 4 zero bytes, end tag"""
    if len(uexp) != 26 or uexp[:2] != b"\x00\x03": raise RuntimeError("unexpected music event asset in core/")
    h = guid.strip("{}").replace("-", ""); return uexp[:2] + struct.pack("<4I", *(int(h[i:i + 8], 16) for i in (0, 8, 16, 24))) + uexp[18:]
def chosen(settings):
    return [s for s in SLOTS if settings["tracks"].get(s["key"])]
SILENCE = dict(pcm=b"\0" * (RATE // 100 * 4), frames=RATE // 100, loop_start=0, volume_db=0.0)      # what a song event without a song holds; nothing plays it
def build(settings, outdir, progress=lambda m, f: None):
    """bank pair for the chosen slots + the pak that points exactly those stages at their event: a stage without a song is left out of
    the pak and keeps the game's own music. A slot with several songs plays one of them at random each time it starts (equal chances).
    Menus: the main menu alone is one event for all menus, as the game has it. With character select music the game's menu event becomes
    one that plays the main menu songs or the character select songs by the game's own menu parameter; without main menu songs its main
    menu half plays the game's own menu music.
    progress(message, fraction done 0..1); the last step (copying into the game) is left for install, so build ends below 1"""
    T = settings["tracks"]; use = [s for s in chosen(settings) if s["key"] in READY]     # a stage whose cooked files are not in core/ yet is skipped
    stages = [s for s in SLOTS if "pool" in s]; shuffle = bool(settings.get("shuffle")) and any(s in use for s in stages)
    pool = {}; seen = set()                 # shuffle: every stage plays the pool = each different stage song once, whatever stage it was added to
    if shuffle:
        for s in stages:
            for i, t in enumerate(T[s["key"]] if s in use else []):
                k = (os.path.normcase(os.path.abspath(t["file"])), t.get("loop_start"), t.get("loop_end"), t.get("volume_db"))
                if k not in seen: seen.add(k); pool[s["songs"][i]] = 1
        use = use + [s for s in stages if s not in use and s["key"] in READY]
    own = lambda s: T.get(s["key"]) or []
    comp = bool(settings.get("compress", True)); ENC = 3 if comp else 0       # compressing a track takes about 3x as long as reading it
    count = sum(len(own(s)) for s in use); total = count * (1 + ENC) + 2.0; done = [0.0, 0, 0]; names = {}; tracks = {}; weights = {}
    def loader(s, i, t, g):
        def load():                        # called by bankpatch when this song's turn comes: one song's audio in memory at a time
            done[1] += 1; progress("Reading %s (%d of %d) ..." % (names[g], done[1], count), done[0] / total)
            try: pcm, n, ls = track_frames(decode(t["file"]), t)
            except RuntimeError as e: raise RuntimeError("%s: %s" % (song_title(s, i, len(T[s["key"]])), e))
            done[0] += 1; return dict(pcm=pcm, frames=n, loop_start=ls, volume_db=float(t.get("volume_db", 0.0)))
        return load
    for s in SLOTS:
        mine = own(s) if s in use else []
        for i, g in enumerate(s["songs"]):
            if i < len(mine): names[g] = os.path.basename(mine[i]["file"]); tracks[g] = loader(s, i, mine[i], g)
            else: tracks[g] = SILENCE
            if shuffle and s in stages: weights[g] = 0.0
            elif mine: weights[g] = 100.0 / len(mine) if i < len(mine) else 0.0
    if stages: weights[stages[0]["pool"]] = 100.0 if shuffle else 0.0      # the pool's entry in every stage's own list
    pw = {g: (100.0 / len(pool) if g in pool else 0.0) for s in stages for g in s["songs"]} if shuffle else None
    def encoding(g):
        if g in names: done[2] += 1; progress("Compressing %s (%d of %d) ..." % (names[g], done[2], count), done[0] / total); done[0] += ENC
    refs = {}; ids = {}                     # ids: replaced game event -> the event it plays, when that is not the one core/ holds
    for s in use:
        if "split" in s:
            main = SLOT[s["with"]]; ids[main["override"]] = s["split"]
            if main not in use: refs[main["guid"]] = main["stock"]
    if stages and not shuffle:              # without shuffle no stage may hold on to the pool (an event keeps the audio of every event it can play in memory):
        spare = [g for s in stages for g in s["songs"] if tracks[g] is SILENCE]      # its entry in each stage's list plays a silent, unused song instead
        refs[stages[0]["pool"]] = spare[0] if spare else stages[0]["songs"][0]
    keep = []                               # a replaced game event that another stage plays too: that stage gets its own event, which plays the game's music
    for s in use:
        for r in SLOTS:
            if "override" in s and r.get("shares") == s["override"] and r not in use and r["key"] in READY: keep.append(r); ids[r["event"]] = r["stock"]
    os.makedirs(outdir, exist_ok=True)
    sizes = bankpatch.build(H + "template/%s.bank" % BANK, H + "template/%s.assets.bank" % BANK, outdir + "/%s.bank" % BANK, outdir + "/%s.assets.bank" % BANK, tracks,
                            compress=comp, progress=encoding, weights=weights, refs=refs, pool_weights=pw)
    progress("Writing the music pak ...", (total - 2) / total)
    rel = ["FMOD/PrivateIntegrationData/BankLookup"] + sorted({x for s in use + keep for x in core_files(s)})
    files = {"Rivals2/Content/" + r + e: open(CORE + r + e, "rb").read() for r in rel for e in (".uasset", ".uexp")}
    for r, g in ids.items(): files["Rivals2/Content/" + r + ".uexp"] = event_asset(files["Rivals2/Content/" + r + ".uexp"], g)
    pakwriter.write_pak(outdir + "/" + PAK, files)
    progress("Built.", (total - 1) / total)
    if shuffle: return sizes, ["every stage (shuffle: one of %d songs)" % len(pool)] + ["%s (%d songs)" % (s["stage"], len(own(s))) if len(own(s)) > 1 else s["stage"] for s in use if s not in stages]
    return sizes, ["%s (%d songs)" % (s["stage"], len(T[s["key"]])) if len(T[s["key"]]) > 1 else s["stage"] for s in use]
HOWTO = """Custom stage music for Rivals 2, built by the Rivals 2 Stage Music Tool.

To install it, copy the "Rivals2" folder that lies next to this text file into the game's install folder (the folder that
already contains a "Rivals2" folder) and let it merge with the one that is there. No existing game file is replaced.

Steam shows the install folder under: right-click Rivals 2 > Manage > Browse local files.
On a Steam Deck (Desktop Mode) it usually is <where the Steam library is>/steamapps/common/Rivals 2.

The three files:
  Rivals2/Content/FMOD/Desktop/%s.bank
  Rivals2/Content/FMOD/Desktop/%s.assets.bank
  Rivals2/Content/Paks/Mods/%s

To go back to the game's own music, delete those three files.
""" % (BANK, BANK, PAK)
def install(settings, builddir, dest=None):
    """copies a build into the game; with dest into that folder instead, laid out like the game's install folder (for a game on another machine)"""
    fm, mods = game_dirs(dest or settings["install_dir"])
    if not dest and not os.path.isdir(fm): raise RuntimeError("This does not look like the Rivals 2 folder:\n%s\n(expected Rivals2/Content/FMOD/Desktop inside it)" % settings["install_dir"])
    try:
        os.makedirs(mods, exist_ok=True); os.makedirs(fm, exist_ok=True)
        for f in (BANK + ".bank", BANK + ".assets.bank"): shutil.copyfile(builddir + "/" + f, fm + "/" + f)
        shutil.copyfile(builddir + "/" + PAK, mods + "/" + PAK)
        if dest: open(dest.rstrip("/\\") + "/How to install.txt", "w").write(HOWTO)
    except PermissionError: raise RuntimeError("Could not write into %s." % ("the folder:\n%s" % dest if dest else "the game folder. Close Rivals 2 and try again"))
    except OSError as e:
        if dest: raise RuntimeError("Could not write into the folder:\n%s\n(%s)" % (dest, e))
        raise
def uninstall(settings):
    fm, mods = game_dirs(settings["install_dir"]); n = 0
    try:
        for f in (fm + "/" + BANK + ".bank", fm + "/" + BANK + ".assets.bank", mods + "/" + PAK):
            if os.path.exists(f): os.remove(f); n += 1
    except PermissionError: raise RuntimeError("Could not remove the files. Close Rivals 2 and try again.")
    return n

def ver_tuple(txt):
    """'v1.2' -> (1, 2, 0, 0)"""
    n = [int(x) for x in re.findall(r"\d+", txt or "")][:4]; return tuple(n + [0] * (4 - len(n)))
def latest_release():
    """the newest release published on GitHub -> dict(version, notes, url, size, sha256); url is None when the release has no exe.
    RuntimeError (with a message for the user) when it cannot be read"""
    import urllib.request, urllib.error
    try:
        with urllib.request.urlopen(urllib.request.Request(UPDATE_API, headers={"User-Agent": "stage-music-tool", "Accept": "application/vnd.github+json"}), timeout=15) as r: j = json.load(r)
    except urllib.error.HTTPError as e: raise RuntimeError("No published version was found." if e.code == 404 else "GitHub answered with error %d. Try again later." % e.code)
    except Exception as e: raise RuntimeError("Could not reach GitHub to look for updates (%s). Check your internet connection." % (getattr(e, "reason", None) or e))
    exes = [a for a in j.get("assets") or [] if str(a.get("name", "")).lower().endswith(".exe") and str(a.get("browser_download_url", "")).startswith(UPDATE_FROM)]
    a = exes[0] if exes else {}; dig = str(a.get("digest") or "")
    return dict(version=str(j.get("tag_name") or "").lstrip("vV"), notes=str(j.get("body") or "").strip(), url=a.get("browser_download_url"), size=a.get("size"),
                sha256=dig[7:].lower() if dig.startswith("sha256:") else None)
def download_update(rel, dest, progress=lambda f: None):
    """downloads the release's exe to dest and checks it (size, GitHub's checksum, is it a program); a bad download is deleted and raises RuntimeError"""
    import urllib.request
    h = hashlib.sha256(); n = 0; head = b""
    try:
        with urllib.request.urlopen(urllib.request.Request(rel["url"], headers={"User-Agent": "stage-music-tool"}), timeout=30) as r, open(dest, "wb") as f:
            total = rel.get("size") or int(r.headers.get("Content-Length") or 0)
            while True:
                b = r.read(1 << 18)
                if not b: break
                f.write(b); h.update(b); head = head or b[:2]; n += len(b); progress(min(1.0, n / total) if total else 0.0)
        if rel.get("size") and n != rel["size"]: raise RuntimeError("the download is incomplete (%d of %d bytes)" % (n, rel["size"]))
        if rel.get("sha256") and h.hexdigest() != rel["sha256"]: raise RuntimeError("the downloaded file does not match the checksum GitHub lists for it")
        if head != b"MZ": raise RuntimeError("the downloaded file is not a program")
    except Exception as e:
        try: os.remove(dest)
        except OSError: pass
        if isinstance(e, PermissionError): raise
        raise RuntimeError("The update could not be downloaded: %s" % (getattr(e, "reason", None) or e))
def swap_exe(new):
    """puts the downloaded exe in the place of the running one and starts it. Windows lets a running exe be renamed but not deleted,
    so the old one becomes <name>.old and the new copy removes it when it starts (clean_update_files)"""
    exe = sys.executable; old = exe + ".old"
    if os.path.exists(old): os.remove(old)
    os.replace(exe, old)
    try: os.replace(new, exe)
    except OSError: os.replace(old, exe); raise
    # the new exe must start as a program of its own, not as a child that shares this one's unpacked files
    env = {k: v for k, v in os.environ.items() if k not in ("_MEIPASS2", "TCL_LIBRARY", "TK_LIBRARY") and not k.startswith("_PYI_")}; env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen([exe], env=env, cwd=os.path.dirname(exe), close_fds=True)
def clean_update_files():
    """removes what an update left next to the exe (the previous exe may still be closing: try for a few seconds)"""
    for i in range(30):
        left = [p for p in (sys.executable + ".old", sys.executable + ".new") if os.path.exists(p)]
        for p in left:
            try: os.remove(p)
            except OSError: pass
        if not left: return
        time.sleep(0.5)

MEASURE_LOCK = threading.Lock()
def main():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, simpledialog
    import winsound, waveview
    S = load_settings(); root = tk.Tk()
    root.title("Rivals 2 Stage Music Tool Powered by Watherum"); root.minsize(1320, 814)
    try: root.iconbitmap(default=H + "icon.ico")      # window and taskbar icon, also for the dialogs
    except Exception: pass
    look = [S.get("theme") if S.get("theme") in THEMES else system_theme()]      # "light" or "dark"; saved once the user picks one, until then it follows Windows
    if "--theme" in sys.argv and sys.argv[sys.argv.index("--theme") + 1:][:1] in (["light"], ["dark"]): look[0] = sys.argv[sys.argv.index("--theme") + 1]      # for --shot, not saved
    C = dict(THEMES[look[0]]); style = ttk.Style()      # C: the colours now in use
    try: style.theme_use("clam")           # the same widgets in both looks
    except Exception: pass
    def restyle():
        """the colours of everything that takes them from a style (all ttk widgets), and of the plain dialogs opened from now on"""
        c = C; s = style; press = [("disabled", c["bg"]), ("pressed", c["sel"]), ("active", c["hover"])]
        s.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["field"], bordercolor=c["border"], darkcolor=c["bg"], lightcolor=c["bg"],
                    troughcolor=c["panel"], selectbackground=c["sel"], selectforeground=c["selfg"], insertcolor=c["fg"], focuscolor=c["accent"], arrowcolor=c["fg"])
        s.configure("TButton", background=c["button"], darkcolor=c["button"], lightcolor=c["button"], padding=(6, 2))
        s.map("TButton", background=press, darkcolor=press, lightcolor=press, foreground=[("disabled", c["grey"]), ("pressed", c["selfg"])])
        s.configure("Row.TButton", padding=(2, 2))      # the buttons of a song row: kept narrow so a row fits the smallest window
        s.configure("Head.TButton", background=c["headbtn"], darkcolor=c["headbtn"], lightcolor=c["headbtn"])      # + Add song, on a stage's bar
        s.configure("TEntry", fieldbackground=c["field"], darkcolor=c["field"], lightcolor=c["field"]); s.map("TEntry", bordercolor=[("focus", c["accent"])], lightcolor=[("focus", c["field"])])
        s.configure("TCombobox", fieldbackground=c["field"], background=c["button"], darkcolor=c["field"], lightcolor=c["field"])
        s.map("TCombobox", fieldbackground=[("readonly", c["field"])], foreground=[("readonly", c["fg"])], selectbackground=[("readonly", c["field"])], selectforeground=[("readonly", c["fg"])], background=[("active", c["hover"])])
        s.configure("TCheckbutton", indicatorbackground=c["field"], indicatorforeground=c["accent"], upperbordercolor=c["box"], lowerbordercolor=c["box"])
        s.map("TCheckbutton", background=[("active", c["bg"])], indicatorbackground=[("pressed", c["hover"]), ("active", c["field"])])
        s.configure("TNotebook", background=c["bg"], darkcolor=c["bg"], lightcolor=c["bg"], tabmargins=(2, 4, 2, 0))
        s.configure("TNotebook.Tab", background=c["panel"], foreground=c["dim"], darkcolor=c["panel"], lightcolor=c["panel"], padding=(8, 4))
        s.map("TNotebook.Tab", background=[("selected", c["bg"]), ("active", c["button"])], foreground=[("selected", c["fg"])], lightcolor=[("selected", c["bg"])], darkcolor=[("selected", c["bg"])])
        s.configure("TScrollbar", background=c["thumb"], troughcolor=c["panel"], darkcolor=c["thumb"], lightcolor=c["thumb"], bordercolor=c["panel"]); s.map("TScrollbar", background=[("disabled", c["panel"]), ("active", c["thumbhi"])])
        s.configure("Horizontal.TProgressbar", background=c["accent"], darkcolor=c["accent"], lightcolor=c["accent"], troughcolor=c["panel"], bordercolor=c["border"])
        s.configure("TScale", background=c["thumb"], darkcolor=c["thumb"], lightcolor=c["thumb"], troughcolor=c["field"], bordercolor=c["border"]); s.map("TScale", background=[("active", c["thumbhi"])])
        s.configure("Dim.TLabel", foreground=c["dim"])
        for k, v in (("Toplevel.background", "bg"), ("Frame.background", "bg"), ("Label.background", "bg"), ("Label.foreground", "fg"), ("Entry.background", "field"), ("Entry.foreground", "fg"),
                     ("Entry.insertBackground", "fg"), ("Button.background", "button"), ("Button.foreground", "fg"), ("Button.activeBackground", "hover"), ("Button.activeForeground", "fg"),
                     ("TCombobox*Listbox.background", "field"), ("TCombobox*Listbox.foreground", "fg"), ("TCombobox*Listbox.selectBackground", "sel"), ("TCombobox*Listbox.selectForeground", "selfg")):
            root.option_add("*" + k, c[v])      # widgets that are not ttk (the name box of Save as new..., a preset list not opened yet)
        root.configure(bg=c["bg"])
    restyle()
    def dress(win):
        """a second window gets the look's background and title bar"""
        win.configure(bg=C["bg"]); dark_title_bar(win, look[0] == "dark")
    T = "Stage Music Tool"; parked = {}     # parked: {(slot key, song number): track} whose file was not found at start and that the user has not decided about yet
    pad = dict(padx=4, pady=2); rows = {}; cache = {}; prev = os.path.join(tempfile.gettempdir(), "stage_music_preview.wav")
    top = ttk.Frame(root, padding=8); top.pack(fill="x")
    ttk.Label(top, text="Rivals 2 install folder:").pack(side="left")
    darkv = tk.BooleanVar(value=look[0] == "dark"); ttk.Checkbutton(top, text="Dark mode", variable=darkv, command=lambda: set_look("dark" if darkv.get() else "light")).pack(side="right", padx=(10, 0))
    inst = tk.StringVar(value=S["install_dir"]); ttk.Entry(top, textvariable=inst).pack(side="left", fill="x", expand=True, padx=6)
    def browse_inst():
        d = filedialog.askdirectory(title="Rivals 2 install folder (the one that contains Rivals2)", initialdir=inst.get() or "/")
        if d: inst.set(d)
    def detect():
        d = find_install()
        if d: inst.set(d)
        else: messagebox.showinfo("Not found", "Rivals 2 was not found in your Steam libraries. Use Browse.")
    ttk.Button(top, text="Browse...", command=browse_inst).pack(side="left"); ttk.Button(top, text="Detect", command=detect).pack(side="left", padx=4)
    pbar = ttk.Frame(root, padding=(8, 0, 8, 6)); pbar.pack(fill="x")
    ttk.Label(pbar, text="Music preset:").pack(side="left")
    pvar = tk.StringVar(); pbox = ttk.Combobox(pbar, textvariable=pvar, state="readonly", width=36); pbox.pack(side="left", padx=6)
    pbtn = [ttk.Button(pbar, text=t) for t in ("Save preset", "Save as new...", "Delete preset")]
    for b in pbtn: b.pack(side="left", padx=(0, 4))
    upd = ttk.Button(pbar, text="Check for updates"); upd.pack(side="right")
    ttk.Label(pbar, text="Version " + VERSION, style="Dim.TLabel").pack(side="right", padx=8)
    ttk.Label(pbar, text="A preset is a saved set of music choices: pick one from the list to load it.", style="Dim.TLabel").pack(side="left", padx=8)
    book = ttk.Notebook(root); book.pack(fill="both", expand=True, padx=8); grids = {}; scrolls = {}; cvs = {}; wide = {}; rs = dict(size=None, timer=None, live=False)
    def fit(tab):
        """gives the file name column the width the tab has to spare (the empty last column takes what is left over)"""
        g = grids[tab]; cv, item = cvs[tab]; cur = wide.get(tab, 0)
        own = max([w.winfo_reqwidth() + 8 for w in g.grid_slaves(column=1) if int(w.grid_info()["column"]) == 1 and int(w.grid_info()["columnspan"]) == 1] or [0])      # not the stage bars, which only pass through this column
        new = max(0, cv.winfo_width() - (g.winfo_reqwidth() - max(cur, own)))
        if abs(new - cur) > 6: wide[tab] = new; g.columnconfigure(1, minsize=new)
        cv.itemconfigure(item, width=cv.winfo_width())
    def resized(e):
        """Redrawing hundreds of buttons and boxes for every step of a resize makes the window drag behind the mouse. So the song rows
        are taken off the screen while the window changes size, and laid out once for the new size when it has stopped"""
        if e.widget is not root or (e.width, e.height) == rs["size"]: return
        first = rs["size"] is None; rs["size"] = (e.width, e.height)
        if first or not rs["live"]: return
        if rs["timer"]: root.after_cancel(rs["timer"])
        else:
            for cv, item in cvs.values(): cv.itemconfigure(item, state="hidden")
        rs["timer"] = root.after(140, settled)
    def settled():
        rs["timer"] = None
        for tab, (cv, item) in cvs.items(): fit(tab); cv.itemconfigure(item, state="normal")
    root.bind("<Configure>", resized, add="+"); root.after(1200, lambda: rs.update(live=True))
    for tab, title in TABS:               # each tab scrolls: a stage with several songs takes a row per song
        page = ttk.Frame(book); book.add(page, text="  %s  " % title)
        allbar = ttk.Frame(page, padding=(6, 6, 6, 5)); allbar.pack(fill="x")      # above the list, so it stays in place while the list scrolls
        for t, shut in (("Collapse all", True), ("Expand all", False)): ttk.Button(allbar, text=t, width=12, command=lambda tab=tab, shut=shut: toggle_all(tab, shut)).pack(side="left", padx=(0, 4))
        cv = tk.Canvas(page, highlightthickness=0, background=C["bg"], yscrollincrement=30); sb = ttk.Scrollbar(page, orient="vertical", command=cv.yview); cv.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y"); cv.pack(side="left", fill="both", expand=True)
        grid = grids[tab] = ttk.Frame(cv, padding=(6, 6)); item = cv.create_window(0, 0, window=grid, anchor="nw")
        grid.bind("<Configure>", lambda e, cv=cv, tab=tab: (cv.config(scrollregion=cv.bbox("all")), rs["timer"] or root.after_idle(fit, tab)))      # rows came or went: the name column may have to give width back
        cv.bind("<Configure>", lambda e, tab=tab: rs["timer"] or fit(tab))      # a tab that is opened, the first drawing; a resize is handled by resized()
        cvs[tab] = (cv, item); grid.columnconfigure(13, weight=1)
        scrolls[str(page)] = cv
        for c, (h, w) in enumerate([("", 0), ("Music file", 0), ("", 0), ("", 0), ("Loop start (seconds)", 0), ("Loop end (seconds)", 0), ("Loop length (seconds)", 0), ("Volume", 0), ("", 0), ("", 0), ("Preview", 0), ("", 0), ("Loop finder", 0)]):
            ttk.Label(grid, text=h, font=("Segoe UI", 9, "bold")).grid(row=0, column=c, sticky="w", **pad); grid.columnconfigure(c, weight=w, minsize=(70, 0, 72, 64, 0, 0, 0, 148, 60, 46, 90, 90, 76)[c])      # the headings keep their place on a tab without songs
    wpage = ttk.Frame(book); book.add(wpage, text="  Waveform  ")
    def wheel(e):                          # the mouse wheel scrolls the open tab when its rows do not fit
        try:
            cv = scrolls.get(book.select())
            if cv is not None and e.widget.winfo_toplevel() is root and cv.bbox("all")[3] > cv.winfo_height(): cv.yview_scroll(-2 if e.delta > 0 else 2, "units")
        except Exception: pass             # a wheel turn over something that is not a widget of this window
    root.bind_all("<MouseWheel>", wheel)
    status = tk.StringVar(value="Press + Add song on the stages you want (menus are on the Menus tab) and pick one or more music files. A stage without songs keeps the game's own music; with several songs, one of them is picked at random each time the stage starts. Loop start and loop end are typed in SECONDS, for example 12.5 (m:ss.xxx such as 1:02.5 also works); empty loop start = loop from the beginning, empty loop end = end of the file (both empty = the whole track loops). Loop length = loop end minus loop start: type it and the loop end is filled in for you. Waveform shows the song's waveform to find the loop points by eye.")
    def pcm_of(path):
        k = (path, os.path.getmtime(path))
        if k not in cache: cache.clear(); cache[k] = decode(path)
        return cache[k]
    playing = {"btn": None, "timer": None, "done": None}      # btn: the preview button that currently reads "Stop preview"
    def stop():
        winsound.PlaySound(None, 0)
        if playing["timer"]: root.after_cancel(playing["timer"])
        if playing["btn"]: playing["btn"].config(text=playing["text"])
        done = playing["done"]; playing.update(btn=None, timer=None, done=None)
        if done: done()
    def start_clip(seg, btn=None, done=None):
        """plays 48 kHz stereo audio once. btn reads "Stop preview" meanwhile; done() is called when the clip ends or is stopped"""
        stop()
        w = wave.open(prev, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(seg); w.close()
        winsound.PlaySound(prev, winsound.SND_FILENAME | winsound.SND_ASYNC)
        playing.update(btn=btn, text=btn.cget("text") if btn else None, timer=root.after(int(len(seg) / 4 / RATE * 1000) + 300, stop), done=done)
        if btn: btn.config(text="Stop preview")
    wv = waveview.WaveView(wpage, tk, ttk, filedialog, messagebox, pcm_of, parse_time, fmt_time, lambda seg, done: start_clip(seg, None, done), stop, status.set, AUDIO_TYPES)
    def title(key, r):
        R = rows[key]; return song_title(R["slot"], R["songs"].index(r), len(R["songs"]))
    def collect_row(key, r):
        """one song's widgets -> track dict (None when no file); raises ValueError with a message on bad input"""
        if not r["file"]: return None
        try: ls = parse_time(r["ls"].get()); le = parse_time(r["le"].get())
        except ValueError: raise ValueError("%s: loop times must be seconds (12.5) or m:ss (1:02.5)" % title(key, r))
        if ls is not None and le is not None and ls >= le: raise ValueError("%s: loop start must be before loop end" % title(key, r))
        return dict(file=r["file"], loop_start=ls, loop_end=le, volume_db=round(r["vol"].get(), 1))
    def current():
        """the window's choices as a set of tracks {slot key: [track, ...]}; ValueError (with the message to show) when a loop time is wrong"""
        out = {}
        for k, R in rows.items():
            l = [t for t in (collect_row(k, r) for r in R["songs"]) if t]
            if l: out[k] = l
        return out
    def save():
        t = current()
        for (k, i), p in sorted(parked.items()): l = t.setdefault(k, []); l.insert(min(i, len(l)), p)      # still undecided: asked about again at the next start
        S["install_dir"] = inst.get().strip(); S["compress"] = bool(comp.get()); S["shuffle"] = bool(shuf.get()); S["tracks"] = tidy(t); S["collapsed"] = sorted(k for k, R in rows.items() if R["shut"] and R["songs"]); save_settings(S)
    jobs = []; results = []; meas = dict(lock=MEASURE_LOCK, busy=0, threads=0, polling=False)      # loudness / loop tags are read off the window's thread
    def measure_worker():
        while True:
            with meas["lock"]:
                if not jobs: meas["threads"] -= 1; return
                key, r, path, tags = jobs.pop(0)
            try: res = (loop_tags(path) if tags else None, auto_volume(path), None)
            except Exception as e: res = (None, 0.0, e)
            results.append((key, r, path, tags) + res)
    def measure_poll():
        while results:
            key, r, path, tags, lt, vol, err = results.pop(0); meas["busy"] -= 1
            if r.get("gone") or r["file"] != path: continue      # the song was removed or given another file meanwhile
            r["wait"] = False
            if err: messagebox.showerror(T, "%s\n\n%s" % (os.path.basename(path), err)); drop_row(key, r); continue
            if tags: r["ls"].set(fmt_time(lt[0]) if lt else ""); r["le"].set(fmt_time(lt[1]) if lt else "")
            r["vol"].set(vol)
            status.set("%s: volume set automatically to %+.1f dB%s.%s" % (os.path.basename(path), vol, "; loop points read from the file's tags" if lt else "",
                       "  Measuring %d more ..." % meas["busy"] if meas["busy"] else "  Set the loop points, then use Preview." if tags else ""))
        if meas["busy"]: root.after(60, measure_poll)
        else: meas["polling"] = False
    def measure(key, r, tags):
        """measures a song's loudness (and reads its loop tags) without holding up the window; the row shows "measuring" until its volume is set"""
        r["wait"] = True; r["db"].set("measuring"); meas["busy"] += 1
        with meas["lock"]:
            jobs.append((key, r, r["file"], tags)); start = meas["threads"] < 3
            if start: meas["threads"] += 1
        if start: threading.Thread(target=measure_worker, daemon=True).start()
        if not meas["polling"]: meas["polling"] = True; root.after(60, measure_poll)
    def set_file(key, r, path, fresh=True):
        r["file"] = path; r["name"].set(os.path.basename(path)); r["wait"] = False
        if wv.linked_to(r["apply"]): wv.unlink()      # the Waveform tab was showing this row's previous file
        if fresh: r["ls"].set(""); r["le"].set(""); measure(key, r, True)
    def relabel(key):
        """puts a stage's song rows in order under its heading (none while the stage is collapsed), and says in the heading how many there are"""
        R = rows[key]; n = len(R["songs"]); what = "it" if R["slot"]["tab"] == "menu" else "the stage"
        for i, r in enumerate(R["songs"]):
            r["tag"].config(text="Song %d" % (i + 1))
            for w in r["w"]:
                w.grid_configure(row=R["base"] + 1 + i)
                if R["shut"]: w.grid_remove()
        R["chev"].config(text="\u25B6" if R["shut"] and n else "\u25BC", foreground=C["fg"] if n else C["grey"])
        R["note"].config(text="No song: the game's own music plays" if n == 0 else ("1 song" if n == 1 else "%d songs: one is picked at random each time %s starts" % (n, what)) + ("   (hidden: click to show)" if R["shut"] else ""))
        for w in R["bar"]: w.config(cursor="hand2" if n else "")
        R["add"].state(["disabled" if n >= MAX_SONGS else "!disabled"])
    def toggle(key, shut=None):
        """hides / shows a stage's songs; a stage without songs has nothing to hide and stays open, so songs a preset brings later are seen"""
        R = rows[key]
        if R["songs"]: R["shut"] = (not R["shut"]) if shut is None else shut; relabel(key)
    def toggle_all(tab, shut):
        for k, R in rows.items():
            if R["slot"]["tab"] == tab and R["shut"] != shut: toggle(k, shut)
    def add_row(key):
        R = rows[key]; g = R["grid"]; y = R["base"] + 1 + len(R["songs"])
        r = dict(file=None, name=tk.StringVar(), ls=tk.StringVar(), le=tk.StringVar(), ll=tk.StringVar(), busy=[False], vol=tk.DoubleVar(value=0.0), db=tk.StringVar(value="+0.0 dB"), w=[], wait=False)
        def put(w, c, **kw): w.grid(row=y, column=c, **dict(pad, **kw)); r["w"].append(w); return w
        r["tag"] = put(ttk.Label(g, style="Dim.TLabel"), 0, sticky="e", padx=(22, 6))
        put(ttk.Label(g, textvariable=r["name"], width=30), 1, sticky="we")
        put(ttk.Button(g, text="Choose...", style="Row.TButton", width=9, command=lambda: pick(key, r)), 2)
        put(ttk.Button(g, text="Remove", style="Row.TButton", width=8, command=lambda: drop_row(key, r)), 3)
        for c, v in ((4, "ls"), (5, "le"), (6, "ll")): put(ttk.Entry(g, textvariable=r[v], width=11), c)
        def sync(src):                   # loop length <-> loop end; the loop end is what gets saved
            if r["busy"][0]: return
            r["busy"][0] = True
            try:
                ls = parse_time(r["ls"].get()) or 0.0
                if src == "ll":
                    ll = parse_time(r["ll"].get())
                    if ll: r["le"].set(fmt_time(round(ls + ll, 6)))
                else:
                    le = parse_time(r["le"].get())
                    r["ll"].set(fmt_time(round(le - ls, 6)) if le is not None and le > ls else "")
            except ValueError: pass      # half-typed number
            finally: r["busy"][0] = False
        for v in ("ls", "le", "ll"): r[v].trace_add("write", lambda *a, v=v: sync(v))
        put(ttk.Scale(g, from_=VOL_MIN, to=VOL_MAX, variable=r["vol"], length=140), 7)
        put(ttk.Label(g, textvariable=r["db"], width=8), 8, sticky="w")
        r["vol"].trace_add("write", lambda *a: r["wait"] or r["db"].set("%+.1f dB" % r["vol"].get()))
        put(ttk.Button(g, text="Auto", style="Row.TButton", width=5, command=lambda: auto(key, r)), 9)
        r["play_loop"] = put(ttk.Button(g, text="Loop join", style="Row.TButton", width=12, command=lambda: play(key, r, "loop")), 10)
        r["play_start"] = put(ttk.Button(g, text="Start", style="Row.TButton", width=12, command=lambda: play(key, r, "start")), 11)
        put(ttk.Button(g, text="Waveform", style="Row.TButton", width=10, command=lambda: show_wave(key, r)), 12)
        r["apply"] = lambda ls, le: apply_loop(key, r, ls, le)      # where the Waveform tab sends this song's loop points
        R["songs"].append(r); relabel(key); return r
    def drop_row(key, r):
        if playing["btn"] in (r["play_loop"], r["play_start"]): stop()
        if wv.linked_to(r["apply"]): wv.unlink()
        for w in r["w"]: w.destroy()
        r["gone"] = True
        rows[key]["songs"].remove(r); relabel(key)
    def apply_tracks(tracks):
        """fills every slot's rows from a set of tracks (a track whose file is not there is left out)"""
        parked.clear()
        for k, R in rows.items():
            ok = [t for t in tracks.get(k, []) if os.path.isfile(t["file"])]
            while len(R["songs"]) > len(ok): drop_row(k, R["songs"][-1])
            while len(R["songs"]) < len(ok): add_row(k)
            for r, t in zip(R["songs"], ok):
                set_file(k, r, t["file"], fresh=False); r["ls"].set(fmt_time(t.get("loop_start"))); r["le"].set(fmt_time(t.get("loop_end"))); r["vol"].set(float(t.get("volume_db", 0.0)))
    def pick(key, r):
        cur = r["file"]
        p = filedialog.askopenfilename(title="Music for " + title(key, r), initialdir=os.path.dirname(cur) if cur else None, filetypes=AUDIO_TYPES)
        if p:
            try: set_file(key, r, p)
            except Exception as e: messagebox.showerror(T, str(e))
    def add_songs(key):
        R = rows[key]; have = [r["file"] for r in R["songs"]]; room = MAX_SONGS - len(have)
        ps = filedialog.askopenfilenames(title="Songs for %s (you can pick several files)" % R["slot"]["stage"], initialdir=os.path.dirname(have[-1]) if have else None, filetypes=AUDIO_TYPES)
        ps = list(root.tk.splitlist(ps)) if ps else []
        if len(ps) > room: messagebox.showinfo(T, "%s can have up to %d songs: only the first %d of the %d files were added." % (R["slot"]["stage"], MAX_SONGS, room, len(ps))); ps = ps[:room]
        if ps: R["shut"] = False
        for p in ps: set_file(key, add_row(key), p)
        n = len(R["songs"])
        if ps and n > 1: status.set("%s now has %d songs: each time it starts, one of them is picked at random. Each song has its own loop points and volume." % (R["slot"]["stage"], n))
    def auto(key, r):
        if r["file"] and not r["wait"]: status.set("Measuring loudness of %s ..." % os.path.basename(r["file"])); measure(key, r, False)
    def play(key, r, mode):
        """mode 'loop' = the 4 s before the loop end, then 4 s from the loop start, exactly as the game will join them; 'start' = the whole track from its start, once.
        The pressed button reads "Stop preview" while its clip plays: pressing it again stops, and it changes back when the clip ends"""
        btn = r["play_" + mode]; mine = playing["btn"] is btn; stop()
        if mine: return
        try:
            t = collect_row(key, r)
            if not t: return
            pcm, n, ls = track_frames(pcm_of(t["file"]), t)
            seg = pcm[max(0, n - 4 * RATE) * 4:n * 4] + pcm[ls * 4:min(n, ls + 4 * RATE) * 4] if mode == "loop" else pcm[:n * 4]
            if abs(t["volume_db"]) > 0.01:      # ffmpeg applies the volume: fast enough for a whole song
                x = subprocess.run([bankpatch.FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-i", "-", "-af", "volume=%.2fdB" % t["volume_db"], "-f", "s16le", "-"], input=seg, capture_output=True, **bankpatch.NOWIN)
                if x.returncode or len(x.stdout) != len(seg): raise RuntimeError("could not prepare the preview: " + x.stderr.decode(errors="replace")[-200:])
                seg = x.stdout
            start_clip(seg, btn)
            status.set("%s: playing %s (track %.2f s, loop back to %.3f s, %+.1f dB)" % (title(key, r), "the loop join: last 4 s, then from the loop start" if mode == "loop" else "the whole track from the start", n / RATE, ls / RATE, t["volume_db"]))
        except Exception as e: messagebox.showerror(T, str(e))
    def show_wave(key, r):
        try: t = collect_row(key, r)
        except ValueError as e: messagebox.showerror(T, str(e)); return
        if not t: status.set("Choose a music file for this song first, then press Waveform."); return
        if wv.load(t["file"], t["loop_start"], t["loop_end"], title(key, r), r["apply"]): book.select(wpage)
    def apply_loop(key, r, ls, le):
        r["ls"].set(fmt_time(ls)); r["le"].set(fmt_time(le))
        status.set("%s: loop start set to %s and loop end to %s, from the Waveform tab." % (title(key, r), fmt_time(ls) + " s" if ls is not None else "the beginning", fmt_time(le) + " s" if le is not None else "the end of the file"))
    count = {}; HEAD = C["head"]; shut0 = set(S.get("collapsed") or [])
    for s in SLOTS:                        # one section per stage: a heading with its name and + Add song, its songs in rows under it
        i = count[s["tab"]] = count.get(s["tab"], 0) + 1; k = s["key"]; g = grids[s["tab"]]
        R = rows[k] = dict(slot=s, grid=g, base=1 + (i - 1) * (MAX_SONGS + 1), songs=[], shut=k in shut0)      # a section owns a heading row + MAX_SONGS rows; unused ones take no room
        hd = R["head"] = tk.Frame(g, background=HEAD); hd.grid(row=R["base"], column=0, columnspan=14, sticky="we", padx=2, pady=(8 if i > 1 else 2, 2))
        R["chev"] = tk.Label(hd, font=("Segoe UI Symbol", 9), background=HEAD, width=3); R["chev"].pack(side="left", padx=(4, 0))
        nm = tk.Label(hd, text=s["stage"] + ("" if k in READY else "   (not available yet)"), font=("Segoe UI", 10, "bold"), background=HEAD, foreground=C["fg"], width=24, anchor="w"); nm.pack(side="left", padx=(0, 4), pady=3); R["name"] = nm
        R["add"] = ttk.Button(hd, text="+ Add song", width=11, style="Head.TButton", command=lambda k=k: add_songs(k)); R["add"].pack(side="left", padx=4, pady=3)
        R["note"] = tk.Label(hd, background=HEAD, foreground=C["dim"]); R["note"].pack(side="left", padx=8)
        R["bar"] = (hd, R["chev"], nm, R["note"])
        for w in R["bar"]: w.bind("<Button-1>", lambda e, k=k: toggle(k))      # a click anywhere on the bar except + Add song: hide / show the stage's songs
        relabel(k)
    ttk.Label(grids["menu"], wraplength=1150, justify="left", style="Dim.TLabel", text="Main Menu music alone plays through all the menus, the way the game's own menu music does. "
              "Character Select music takes over on the character select screen (and the stage select screen after it); the main menu music starts again when you go back to the main menu. "
              "Character Select music without Main Menu music keeps the game's own music on the main menu.").grid(row=2 + len(SLOTS) * (MAX_SONGS + 1), column=0, columnspan=14, sticky="w", padx=4, pady=(14, 2))
    first = json.loads(json.dumps(S["tracks"])); lost = missing_tracks(first)
    apply_tracks(first); parked.update({(k, i): first[k][i] for k, i in lost})
    bot = ttk.Frame(root, padding=8); bot.pack(fill="x")
    ttk.Label(bot, text="Volume: 0 dB = the file as it is; Auto matches the loudness of the game's own stage music. The game's music slider still applies on top.", style="Dim.TLabel").pack(anchor="w")
    ttk.Label(bot, textvariable=status, wraplength=1280, justify="left").pack(anchor="w", pady=(4, 6))
    prog = ttk.Progressbar(bot, mode="determinate", maximum=1000); prog.pack(fill="x", pady=(0, 6))
    def show(m, f):                      # called from the build thread
        root.after(0, lambda: (status.set("%s  (%d%%)" % (m, round(f * 100))), prog.config(value=f * 1000)))
    bar = ttk.Frame(bot); bar.pack(fill="x")
    comp = tk.BooleanVar(value=bool(S.get("compress", True)))
    ttk.Checkbutton(bar, text="Compress the music (about 1 MB per minute instead of 11.5 MB; uncompressed = the exact original sound)", variable=comp).pack(side="left")
    shuf = tk.BooleanVar(value=bool(S.get("shuffle")))
    ttk.Checkbutton(bot, text="Shuffle: every stage plays a random song out of ALL the songs on the two stage tabs, whichever stage they were added to (the menus keep their own songs)", variable=shuf).pack(anchor="w", before=bar, pady=(0, 4))
    go = ttk.Button(bar, text="Build & Install"); go.pack(side="right")
    def run_build(dest=None):
        """builds the music and installs it into the game; with dest it goes into that folder instead and the game is not touched"""
        if meas["busy"]: messagebox.showinfo(T, "The loudness of %d song%s is still being measured. Try again in a moment." % (meas["busy"], "" if meas["busy"] == 1 else "s")); return
        try: save(); now = current()
        except ValueError as e: messagebox.showerror("Stage Music Tool", str(e)); return
        if not dest and not os.path.isdir(game_dirs(S["install_dir"])[0]): messagebox.showerror("Stage Music Tool", "Set the Rivals 2 install folder first (the folder that contains Rivals2).\n\nTo build for a game on another machine, such as a Steam Deck, use Build to folder..."); return
        go.state(["disabled"]); out.state(["disabled"]); snap = dict(json.loads(json.dumps(S)), tracks=json.loads(json.dumps(now))); prog.config(value=0); status.set("Starting ...")      # what the window shows: a track still waiting for its lost file is not built
        def work():
            end = 0
            try:
                (b, a), used = build(snap, DATA + "build", show)
                show("Copying the music into %s ..." % ("the folder" if dest else "the game folder"), 0.97); install(snap, DATA + "build", dest); end = 1000
                if dest: msg = 'Built into %s (%.1f MB), the game on this computer was not changed. To install it, copy the "Rivals2" folder from there into the game\'s install folder (How to install.txt in the folder explains it). Custom music on: %s.' % (dest, a / 1e6, ", ".join(used) or "nothing")
                else: msg = "Installed (%.1f MB). Custom music on: %s. Everything else plays the game's own music." % (a / 1e6, ", ".join(used) or "nothing")
                skipped = [s["stage"] for s in chosen(snap) if s["key"] not in READY]
                if skipped: msg += "  Skipped (not available yet): " + ", ".join(skipped) + "."
            except Exception as e: msg = "FAILED: %s" % e; root.after(0, messagebox.showerror, "Stage Music Tool", str(e))
            root.after(0, lambda: (status.set(msg), prog.config(value=end), go.state(["!disabled"]), out.state(["!disabled"])))
        threading.Thread(target=work, daemon=True).start()
    go.config(command=run_build)
    def build_to_folder():
        d = filedialog.askdirectory(title="Folder to build the music into (the game is not touched)", initialdir=S.get("output_dir") or None)
        if not d: return
        if os.path.isdir(game_dirs(d)[0]) and not messagebox.askyesno(T, "This folder is a Rivals 2 install folder:\n%s\n\nBuilding into it installs the music into that game. Go on?" % d): return
        S["output_dir"] = d; run_build(d)
    out = ttk.Button(bar, text="Build to folder...", command=build_to_folder); out.pack(side="right", padx=(0, 6))
    def run_uninstall():
        if not messagebox.askyesno("Stage Music Tool", "Remove the custom stage music from the game?\n(Your choices in this window are kept.)"): return
        try: save(); n = uninstall(S); status.set("Removed %d file(s) from the game: everything plays the game's own music again." % n)
        except Exception as e: messagebox.showerror("Stage Music Tool", str(e))
    ttk.Button(bar, text="Uninstall", command=run_uninstall).pack(side="right", padx=(0, 14))
    def fix_missing(tracks, miss, preset=None):
        """window for the songs whose music file is gone (miss = [(slot key, song number)]): each one is relinked (the user points at the file's
        new place) or removed. -> (tracks with the answers applied, {lost path: new path}, how many were relinked), "delete" (delete the whole
        preset) or None (cancelled, nothing decided)"""
        win = tk.Toplevel(root); win.title("Music files not found"); win.transient(root); win.resizable(False, False)
        ans = {}; out = [None]; lab = {}; info = tk.StringVar()       # ans: (slot key, song number) -> new path, or None = remove the track
        lost_file = lambda m: tracks[m[0]][m[1]]["file"]
        ttk.Label(win, wraplength=860, justify="left", padding=(12, 10), text=(('The preset "%s" uses' % preset) if preset else "Your saved music choices use")
                  + " %d music file%s that could not be found. They may have been moved, renamed or deleted.\n\n" % (len(miss), "" if len(miss) == 1 else "s")
                  + "For each one: Relink... lets you point at where the file is now (its loop points and volume are kept), Remove takes that track out"
                  + (" of the preset" if preset else "") + ". A stage left without a track plays the game's own music.").pack(anchor="w")
        box = ttk.Frame(win, padding=(12, 0)); box.pack(fill="both", expand=True); body = box
        if len(miss) > 8:                 # a long list scrolls
            cv = tk.Canvas(box, highlightthickness=0, height=380, background=C["bg"]); sb = ttk.Scrollbar(box, orient="vertical", command=cv.yview); cv.config(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y"); cv.pack(side="left", fill="both", expand=True); body = ttk.Frame(cv); cv.create_window(0, 0, window=body, anchor="nw")
            body.bind("<Configure>", lambda e: cv.config(scrollregion=cv.bbox("all"), width=body.winfo_reqwidth()))
            win.bind("<MouseWheel>", lambda e: cv.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        def refresh(note=""):
            left = 0
            for m in miss:
                if m not in ans: lab[m].config(text="Not found", foreground=C["red"]); left += 1
                elif ans[m]: lab[m].config(text="Relinked to " + ans[m], foreground=C["green"])
                else: lab[m].config(text="Will be removed", foreground=C["dim"])
            ok.state(["disabled" if left else "!disabled"]); allb.state(["disabled" if left == 0 else "!disabled"])
            info.set((note + "  " if note else "") + ("%d still to decide." % left if left else "All decided: press Continue."))
        def relink(m):
            old = lost_file(m)
            p = filedialog.askopenfilename(parent=win, title="Where is %s now?" % os.path.basename(old), initialfile=os.path.basename(old), filetypes=AUDIO_TYPES)
            if not p: return
            ans[m] = p; n = 0
            for o in miss:                # the undecided others: the same lost file on another stage, or a lost file that lies in the folder just picked
                if o in ans: continue
                f = lost_file(o); c = p if f == old else os.path.dirname(p) + "/" + os.path.basename(f)
                if os.path.isfile(c): ans[o] = c; n += 1
            refresh("Found %d more of the missing files in the same folder and relinked %s too." % (n, "it" if n == 1 else "them") if n else "")
        def remove(m): ans[m] = None; refresh()
        for i, m in enumerate(miss):
            ttk.Label(body, text=song_title(SLOT[m[0]], m[1], len(tracks[m[0]])), font=("Segoe UI", 9, "bold")).grid(row=2 * i, column=0, sticky="w", padx=(0, 12), pady=(6, 0))
            ttk.Label(body, text=lost_file(m), wraplength=560, justify="left").grid(row=2 * i, column=1, sticky="w", pady=(6, 0))
            ttk.Button(body, text="Relink...", width=9, command=lambda m=m: relink(m)).grid(row=2 * i, column=2, rowspan=2, padx=(12, 4))
            ttk.Button(body, text="Remove", width=9, command=lambda m=m: remove(m)).grid(row=2 * i, column=3, rowspan=2, padx=(0, 8))
            lab[m] = ttk.Label(body, wraplength=560, justify="left"); lab[m].grid(row=2 * i + 1, column=1, sticky="w")
        body.columnconfigure(1, weight=1, minsize=570)
        ttk.Label(win, textvariable=info, padding=(12, 8, 12, 0), style="Dim.TLabel").pack(anchor="w")
        bar = ttk.Frame(win, padding=12); bar.pack(fill="x")
        def remove_all():
            for m in miss: ans.setdefault(m, None)
            refresh()
        def kill():
            if messagebox.askyesno(T, 'Delete the preset "%s"?\n(No music file is touched.)' % preset, parent=win): out[0] = "delete"; win.destroy()
        def done():
            new = {k: [dict(t) for t in l] for k, l in tracks.items()}
            for k, i in miss:
                if ans[(k, i)]: new[k][i]["file"] = ans[(k, i)]
                else: new[k][i] = None
            new = {k: [t for t in l if t] for k, l in new.items()}; new = {k: l for k, l in new.items() if l}
            out[0] = (new, {lost_file(m): ans[m] for m in miss if ans[m]}, len([m for m in miss if ans[m]])); win.destroy()
        allb = ttk.Button(bar, text="Remove all not found", command=remove_all); allb.pack(side="left")
        if preset: ttk.Button(bar, text="Delete this preset", command=kill).pack(side="left", padx=6)
        ok = ttk.Button(bar, text="Continue", command=done); ok.pack(side="right")
        ttk.Button(bar, text="Cancel" if preset else "Not now", command=win.destroy).pack(side="right", padx=6)
        refresh(); dress(win); win.update_idletasks()
        win.geometry("+%d+%d" % (root.winfo_rootx() + max(0, (root.winfo_width() - win.winfo_reqwidth()) // 2), root.winfo_rooty() + 60))
        win.grab_set(); win.focus_set(); root.wait_window(win)
        return out[0]
    def moved_note(moved, skip=None):
        try: n = len(relink_presets(moved, skip))
        except OSError: n = 0
        return "  The relinked files were also updated in %d other preset%s." % (n, "" if n == 1 else "s") if n else ""
    def show_preset():
        names = preset_names(); pbox.config(values=names)
        if S.get("preset") not in names: S["preset"] = ""
        pvar.set(S["preset"])
    def changed():
        """do the window's choices differ from the loaded preset (no preset loaded: is there anything to lose)"""
        try: cur = track_sig(current())
        except ValueError: return True
        try: return cur != track_sig(load_preset(S["preset"])) if S["preset"] else bool(cur)
        except RuntimeError: return bool(cur)
    def write_preset(name):
        try: save_preset(name, current()); return True
        except ValueError as e: messagebox.showerror(T, str(e))
        except OSError as e: messagebox.showerror(T, "The preset could not be saved:\n%s" % e)
        return False
    def keep():                           # remember which preset is loaded
        try: save()
        except Exception: pass
    def preset_save_as():
        while True:
            txt = simpledialog.askstring(T, "Name for the new preset:", parent=root)
            if txt is None: return
            try: name = preset_name(txt)
            except ValueError as e: messagebox.showerror(T, str(e)); continue
            old = [n for n in preset_names() if n.lower() == name.lower()]
            if not old or messagebox.askyesno(T, 'A preset named "%s" already exists. Replace it?' % old[0]): break
        if old: name = old[0]
        if write_preset(name): S["preset"] = name; show_preset(); keep(); status.set('Preset "%s" saved. It holds the music choices now in this window.' % name)
    def preset_save():
        if not S["preset"]: return preset_save_as()
        if write_preset(S["preset"]): status.set('Preset "%s" saved.' % S["preset"])
    def preset_delete():
        name = S["preset"]
        if not name: messagebox.showinfo(T, "No preset is loaded. Pick the one to delete from the list first."); return
        if not messagebox.askyesno(T, 'Delete the preset "%s"?\n\nNo music file is touched, and the choices now in this window stay as they are.' % name): return
        try: delete_preset(name)
        except RuntimeError as e: messagebox.showerror(T, str(e)); return
        S["preset"] = ""; show_preset(); keep(); status.set('Preset "%s" deleted.' % name)
    def preset_pick(*a):
        name = pvar.get(); cur = S["preset"]; stop()
        if changed():
            if name == cur:
                if not messagebox.askyesno(T, 'Load "%s" again and drop the changes made since it was saved?' % name): return
            elif cur:
                a = messagebox.askyesnocancel(T, 'Save your changes to the preset "%s" before loading "%s"?' % (cur, name))
                if a is None or (a and not write_preset(cur)): return show_preset()
            elif not messagebox.askokcancel(T, 'The music choices now in this window are not saved in a preset and will be replaced.\n\nLoad "%s" anyway?' % name): return show_preset()
        elif name == cur: return
        try: tracks = load_preset(name)
        except RuntimeError as e:
            try:
                if messagebox.askyesno(T, "%s\n\nDelete this preset?" % e, icon="warning"): delete_preset(name)
            except RuntimeError as e2: messagebox.showerror(T, str(e2))
            return show_preset()
        miss = missing_tracks(tracks); note = ""
        if miss:
            res = fix_missing(tracks, miss, name)
            if res is None: show_preset(); status.set('Preset "%s" was not loaded.' % name); return
            if res == "delete":
                try: delete_preset(name)
                except RuntimeError as e: messagebox.showerror(T, str(e)); return show_preset()
                if cur == name: S["preset"] = ""
                show_preset(); keep(); status.set('Preset "%s" deleted.' % name); return
            tracks, moved, nrel = res
            try: save_preset(name, tracks)      # the answers are kept, so the preset does not ask again
            except OSError: pass
            note = "  %d track%s relinked, %d removed." % (nrel, "" if nrel == 1 else "s", len(miss) - nrel) + moved_note(moved, name)
        apply_tracks(tracks); S["preset"] = name; show_preset(); keep(); songs = sum(len(l) for l in tracks.values())
        status.set('Preset "%s" loaded: custom music on %d stage%s%s.%s  Press Build & Install to put it in the game.' % (name, len(tracks), "" if len(tracks) == 1 else "s", " (%d songs)" % songs if songs > len(tracks) else "", note))
    for b, c in zip(pbtn, (preset_save, preset_save_as, preset_delete)): b.config(command=c)
    pbox.bind("<<ComboboxSelected>>", preset_pick); show_preset()
    def startup_missing():                # the choices saved last time point at files that are gone
        res = fix_missing(first, lost)
        if res is None: status.set("%d track%s with a missing music file left undecided: you will be asked again the next time the tool starts." % (len(lost), "" if len(lost) == 1 else "s")); return
        apply_tracks(res[0]); note = moved_note(res[1]); keep()
        status.set("Missing music files sorted out: %d relinked, %d removed.%s" % (res[2], len(lost) - res[2], note))
    def offer(rel):
        """window for a newer version -> "now" (download and install it), "skip" (do not offer this version again) or None"""
        win = tk.Toplevel(root); win.title("Update available"); win.transient(root); win.resizable(False, False); out = [None]
        can = FROZEN and bool(rel["url"])
        txt = "Version %s of the Stage Music Tool is available. You have version %s.\n\n" % (rel["version"], VERSION)
        if can: txt += "Update now downloads it%s, replaces this program and starts the new version. Your settings, music choices and presets are kept, and nothing in the game changes until you press Build & Install." % (" (%.0f MB)" % (rel["size"] / 1e6) if rel["size"] else "")
        elif FROZEN: txt += "Its program file has not been uploaded yet, so it cannot be installed from here. Try again later."
        else: txt += "You are running the tool from its source code: get the new version with git pull."
        ttk.Label(win, wraplength=560, justify="left", padding=(12, 10), text=txt).pack(anchor="w")
        if rel["notes"]:
            ttk.Label(win, text="What is new:", font=("Segoe UI", 9, "bold"), padding=(12, 0)).pack(anchor="w")
            box = ttk.Frame(win, padding=(12, 4, 12, 0)); box.pack(fill="both")
            t = tk.Text(box, width=72, height=10, wrap="word", font=("Segoe UI", 9), relief="flat", borderwidth=0, highlightthickness=1, highlightbackground=C["border"], highlightcolor=C["border"], padx=6, pady=4,
                        background=C["field"], foreground=C["fg"], selectbackground=C["sel"], selectforeground=C["selfg"])
            sb = ttk.Scrollbar(box, orient="vertical", command=t.yview); t.config(yscrollcommand=sb.set); sb.pack(side="right", fill="y"); t.pack(side="left", fill="both")
            t.insert("1.0", rel["notes"][:6000]); t.config(state="disabled")
        bar = ttk.Frame(win, padding=12); bar.pack(fill="x")
        def pick(a): out[0] = a; win.destroy()
        if can: ttk.Button(bar, text="Update now", command=lambda: pick("now")).pack(side="right")
        ttk.Button(bar, text="Not now" if can else "Close", command=win.destroy).pack(side="right", padx=6)
        ttk.Button(bar, text="Skip this version", command=lambda: pick("skip")).pack(side="left")
        dress(win); win.update_idletasks()
        win.geometry("+%d+%d" % (root.winfo_rootx() + max(0, (root.winfo_width() - win.winfo_reqwidth()) // 2), root.winfo_rooty() + 60))
        win.grab_set(); win.focus_set(); root.wait_window(win)
        return out[0]
    def run_update(rel):
        if "disabled" in go.state(): messagebox.showinfo(T, "Wait until Build & Install has finished, then update."); return
        try: save()
        except ValueError as e: messagebox.showerror(T, "%s\n\nCorrect it first: the update restarts the program." % e); return
        stop(); go.state(["disabled"]); out.state(["disabled"]); upd.state(["disabled"]); new = sys.executable + ".new"; prog.config(value=0)
        def finish(err):
            if not err:
                try: swap_exe(new); root.destroy(); return
                except OSError as e: err = e
            try: os.remove(new)
            except OSError: pass
            if isinstance(err, OSError): err = "The tool could not replace its own program file (%s).\n\nIf it sits in a protected folder, move it somewhere like the Desktop or Documents and try again." % err
            go.state(["!disabled"]); out.state(["!disabled"]); upd.state(["!disabled"]); prog.config(value=0); status.set("The update was not installed: you still have version %s." % VERSION)
            messagebox.showerror(T, str(err))
        def work():
            err = None
            try: download_update(rel, new, lambda f: show("Downloading version %s ..." % rel["version"], f))
            except Exception as e: err = e
            root.after(0, finish, err)
        threading.Thread(target=work, daemon=True).start()
    def checked(rel, err, manual):
        upd.state(["!disabled"])
        if err:
            if manual: messagebox.showerror(T, err)
            return
        if ver_tuple(rel["version"]) <= ver_tuple(VERSION):
            if manual: messagebox.showinfo(T, "You have the newest version (%s)." % VERSION)
            return
        if not manual and S.get("skip_update") == rel["version"]: return      # the button still offers a skipped version
        a = offer(rel)
        if a == "skip": S["skip_update"] = rel["version"]; keep(); status.set("Version %s will not be offered at start again. Check for updates still shows it." % rel["version"])
        elif a == "now": run_update(rel)
    def check_updates(manual=True):
        """asks GitHub for the newest release without holding up the window; the check at program start stays silent unless there is something newer"""
        upd.state(["disabled"])
        def work():
            rel = err = None
            try: rel = latest_release()
            except Exception as e: err = str(e)
            root.after(0, checked, rel, err, manual)
        threading.Thread(target=work, daemon=True).start()
    upd.config(command=check_updates)
    def close():
        stop()
        try: save()
        except Exception: pass
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    def paint():
        """the colours of what does not take them from a style: the song lists' backgrounds, the stage bars, the Waveform tab, the title bar"""
        for cv, item in cvs.values(): cv.configure(background=C["bg"])
        for k, R in rows.items():
            for w in (R["head"], R["chev"], R["name"], R["note"]): w.configure(background=C["head"])
            R["name"].configure(foreground=C["fg"]); R["note"].configure(foreground=C["dim"]); relabel(k)
        wv.colours(C["wave"])
        try: root.tk.eval("[ttk::combobox::PopdownWindow %s].f.l configure -background %s -foreground %s -selectbackground %s -selectforeground %s" % (pbox, C["field"], C["fg"], C["sel"], C["selfg"]))      # the preset list
        except tk.TclError: pass
        dark_title_bar(root, look[0] == "dark")
    def set_look(name):
        """light or dark, at once and from now on"""
        look[0] = name; darkv.set(name == "dark"); C.clear(); C.update(THEMES[name]); S["theme"] = name; restyle(); paint(); keep()
    paint()
    root.smt = dict(rows=rows, wave=wv, book=book, status=status, busy=lambda: meas["busy"], toggle=toggle, tabs=cvs, look=lambda: look[0], set_look=set_look, colours=C)      # for the tests that drive the window (test/)
    if lost and "--shot" not in sys.argv: root.after(400, startup_missing)
    if FROZEN and "--shot" not in sys.argv:      # the exe looks for a newer version each time it starts, and tidies up after an update
        threading.Thread(target=clean_update_files, daemon=True).start(); root.after(1500, check_updates, False)
    if not FFMPEG: root.after(300, lambda: messagebox.showerror("Stage Music Tool", NO_FFMPEG))
    if "--shot" in sys.argv:      # self-check: draw the window, save a picture, quit.  --casual / --menus / --waveform [file] pick the tab, --theme light|dark the look
        def shot():
            from PIL import ImageGrab
            if "--casual" in sys.argv: book.select(1)
            if "--menus" in sys.argv: book.select(2)
            if "--waveform" in sys.argv:
                book.select(3); root.update(); f = sys.argv[sys.argv.index("--waveform") + 1:][:1]
                if f and os.path.isfile(f[0]): wv.load(f[0], 2.0, None)
            root.update(); x, y, w, h = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
            ImageGrab.grab((x, y, x + w, y + h)).save(sys.argv[sys.argv.index("--shot") + 1]); root.destroy()
        root.attributes("-topmost", True); root.after(1500, shot)
    root.mainloop()

if __name__ == "__main__":
    if "--build" in sys.argv:
        out = sys.argv[sys.argv.index("--build") + 1]; st = load_settings()
        if "--pcm" in sys.argv: st["compress"] = False
        if "--vorbis" in sys.argv: st["compress"] = True
        print(build(st, out, lambda m, f: print("%3d%%  %s" % (round(f * 100), m))))
    else: main()
