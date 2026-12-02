"""Stage Music Tool: pick a music file, loop points and volume for each Rivals 2 stage, then build + install the music bank.
No FMOD Studio needed: bankpatch.py writes the bank from template/. Needs ffmpeg on PATH (decoding, loudness).
   python stage_music_tool.py            the window
   python stage_music_tool.py --build <dir>   build from settings.json into <dir> without the window (for checks)"""
import hashlib, json, os, re, subprocess, sys, threading, shutil, struct, tempfile, time, wave, zlib
VERSION = "1.1.0"                                 # raise this before every release; the release's tag on GitHub must be the same number (v1.1.0)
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
SLOTS = json.load(open(H + "slots.json"))        # one music event per Rivals stage: key, guid, stage, skin, tab
CORE = H + "core/Rivals2/Content/"                # cooked files: bank list + every stage's repointed StageSkin + its music event asset
READY = set(json.load(open(H + "core/ready.json")))   # stages whose cooked skin is in core/
TABS = [("competitive", "Competitive Stages"), ("casual", "Casual Stages"), ("menu", "Menus")]
NOWIN = dict(creationflags=0x08000000) if os.name == "nt" else {}

def load_settings():
    try: s = json.load(open(DATA + "settings.json"))
    except Exception: s = {}
    s.setdefault("install_dir", ""); s.setdefault("tracks", {}); s.setdefault("preset", "")     # a fresh install starts empty: the user sets the game folder (Browse / Detect)
    return s
PRESETS = DATA + "presets/"                       # one file per preset: <name>.json = {"tracks": {stage key: track}}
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
        if not isinstance(t, dict) or not all(isinstance(v, dict) and isinstance(v.get("file"), str) for v in t.values()): raise ValueError
    except Exception: raise RuntimeError('The preset "%s" could not be read: its file is missing or damaged.' % name)
    keys = {s["key"] for s in SLOTS}
    return {k: v for k, v in t.items() if k in keys and v["file"]}      # a stage this version does not know is left out
def save_preset(name, tracks):
    os.makedirs(PRESETS, exist_ok=True)
    with open(PRESETS + name + ".json.tmp", "w", encoding="utf8") as f: json.dump({"tracks": tracks}, f, indent=1)
    os.replace(PRESETS + name + ".json.tmp", PRESETS + name + ".json")
def delete_preset(name):
    try: os.remove(PRESETS + name + ".json")
    except FileNotFoundError: pass
    except OSError as e: raise RuntimeError("The preset could not be deleted:\n%s" % e)
def missing_tracks(tracks):
    """stage keys (in window order) whose music file is no longer there"""
    return [s["key"] for s in SLOTS if (tracks.get(s["key"]) or {}).get("file") and not os.path.isfile(tracks[s["key"]]["file"])]
def relink_presets(moved, skip=None):
    """moved = {lost path: where that file is now}: the same lost file in the other presets is pointed at its new place too -> their names"""
    done = []
    for n in preset_names() if moved else []:
        if n == skip: continue
        try: t = load_preset(n)
        except RuntimeError: continue
        hit = [v for v in t.values() if v["file"] in moved and not os.path.isfile(v["file"])]
        for v in hit: v["file"] = moved[v["file"]]
        if hit: save_preset(n, t); done.append(n)
    return done
def track_sig(tracks):
    """a set of tracks in a form that compares equal exactly when the window would show the same thing"""
    tm = lambda v: fmt_time(v) if isinstance(v, (int, float)) else ""
    return {k: (os.path.normcase(os.path.normpath(t["file"])), tm(t.get("loop_start")), tm(t.get("loop_end")), "%.1f" % float(t.get("volume_db", 0.0))) for k, t in tracks.items() if t.get("file")}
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
    """core/ files (without extension) that give one stage its music: its stage definition pointed at this tool's event + that event,
    or, for a stage newer than the mod kit ("override"), the game's own music event replaced by one that plays this tool's event"""
    return [s["override"]] if "override" in s else ["Maps/GameplayLevels/" + s["skin"], "StageMusic/mus_stage_" + s["key"]]
def chosen(settings):
    return [s for s in SLOTS if (settings["tracks"].get(s["key"]) or {}).get("file")]
def build(settings, outdir, progress=lambda m, f: None):
    """bank pair for the chosen stages (the other events get a short silent placeholder that nothing plays) + the pak that points
    exactly those stages at their event: a stage without a file is left out of the pak and keeps the game's own music.
    progress(message, fraction done 0..1); the last step (copying into the game) is left for install, so build ends below 1"""
    tracks = {}; use = [s for s in chosen(settings) if s["key"] in READY]     # a stage whose cooked skin is not in core/ yet is skipped
    comp = bool(settings.get("compress", True)); ENC = 3 if comp else 0       # compressing a track takes about 3x as long as reading it
    total = len(use) * (1 + ENC) + 2.0; done = 0; names = {}
    for s in SLOTS:
        t = settings["tracks"].get(s["key"])
        if s not in use: tracks[s["guid"]] = dict(pcm=b"\0" * (RATE // 10 * 4), frames=RATE // 10, loop_start=0, volume_db=0.0); continue
        progress("Reading %s (%d of %d) ..." % (os.path.basename(t["file"]), done + 1, len(use)), done / total)
        names[s["guid"]] = os.path.basename(t["file"])
        try: pcm, n, ls = track_frames(decode(t["file"]), t)
        except RuntimeError as e: raise RuntimeError("%s: %s" % (s["stage"], e))
        tracks[s["guid"]] = dict(pcm=pcm, frames=n, loop_start=ls, volume_db=float(t.get("volume_db", 0.0))); done += 1
    enc = [0]
    def encoding(guid):
        if guid in names:
            progress("Compressing %s (%d of %d) ..." % (names[guid], enc[0] + 1, len(use)), (len(use) + enc[0] * ENC) / total); enc[0] += 1
    if not comp: progress("Writing the music bank ...", len(use) / total)
    os.makedirs(outdir, exist_ok=True)
    sizes = bankpatch.build(H + "template/%s.bank" % BANK, H + "template/%s.assets.bank" % BANK, outdir + "/%s.bank" % BANK, outdir + "/%s.assets.bank" % BANK, tracks, compress=comp, progress=encoding)
    progress("Writing the music pak ...", (total - 2) / total)
    rel = ["FMOD/PrivateIntegrationData/BankLookup"] + [x for s in use for x in core_files(s)]
    files = {"Rivals2/Content/" + r + e: open(CORE + r + e, "rb").read() for r in rel for e in (".uasset", ".uexp")}
    pakwriter.write_pak(outdir + "/" + PAK, files)
    progress("Built.", (total - 1) / total)
    return sizes, [s["stage"] for s in use]
def install(settings, builddir):
    fm, mods = game_dirs(settings["install_dir"])
    if not os.path.isdir(fm): raise RuntimeError("This does not look like the Rivals 2 folder:\n%s\n(expected Rivals2/Content/FMOD/Desktop inside it)" % settings["install_dir"])
    os.makedirs(mods, exist_ok=True)
    try:
        for f in (BANK + ".bank", BANK + ".assets.bank"): shutil.copyfile(builddir + "/" + f, fm + "/" + f)
        shutil.copyfile(builddir + "/" + PAK, mods + "/" + PAK)
    except PermissionError: raise RuntimeError("Could not write into the game folder. Close Rivals 2 and try again.")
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

def main():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, simpledialog
    import winsound
    S = load_settings(); root = tk.Tk()
    for k in list(S["tracks"]):           # tracks of an older layout whose stage no longer exists
        if k not in {s["key"] for s in SLOTS}: del S["tracks"][k]
    root.title("Rivals 2 Stage Music Tool Powered by Watherum"); root.minsize(1180, 814)
    try: root.iconbitmap(default=H + "icon.ico")      # window and taskbar icon, also for the dialogs
    except Exception: pass
    try: ttk.Style().theme_use("vista")
    except Exception: pass
    T = "Stage Music Tool"; parked = {}     # parked: tracks whose file was not found at start and that the user has not decided about yet
    pad = dict(padx=4, pady=2); rows = {}; cache = {}; prev = os.path.join(tempfile.gettempdir(), "stage_music_preview.wav")
    top = ttk.Frame(root, padding=8); top.pack(fill="x")
    ttk.Label(top, text="Rivals 2 install folder:").pack(side="left")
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
    ttk.Label(pbar, text="Version " + VERSION, foreground="#555").pack(side="right", padx=8)
    ttk.Label(pbar, text="A preset is a saved set of music choices: pick one from the list to load it.", foreground="#555").pack(side="left", padx=8)
    book = ttk.Notebook(root); book.pack(fill="both", expand=True, padx=8); grids = {}
    for tab, title in TABS:
        grid = grids[tab] = ttk.Frame(book, padding=(6, 6)); book.add(grid, text="  %s  " % title)
        for c, (h, w) in enumerate([("Menu" if tab == "menu" else "Stage", 0), ("Music file", 1), ("", 0), ("", 0), ("Loop start (seconds)", 0), ("Loop end (seconds)", 0), ("Loop length (seconds)", 0), ("Volume", 0), ("", 0), ("", 0), ("Preview", 0), ("", 0)]):
            ttk.Label(grid, text=h, font=("Segoe UI", 9, "bold")).grid(row=0, column=c, sticky="w", **pad); grid.columnconfigure(c, weight=w)
    status = tk.StringVar(value="Choose a file for the stages you want (the main menu is on the Menus tab). A stage without a file keeps the game's own music. Loop start and loop end are typed in SECONDS, for example 12.5 (m:ss.xxx such as 1:02.5 also works); empty loop start = loop from the beginning, empty loop end = end of the file (both empty = the whole track loops). Loop length = loop end minus loop start: type it and the loop end is filled in for you.")
    def pcm_of(path):
        k = (path, os.path.getmtime(path))
        if k not in cache: cache.clear(); cache[k] = decode(path)
        return cache[k]
    def collect(key, quiet=False):
        """row widgets -> track dict (None when no file); raises ValueError with a message on bad input"""
        r = rows[key]
        if not r["file"]: return None
        try: ls = parse_time(r["ls"].get()); le = parse_time(r["le"].get())
        except ValueError: raise ValueError("%s: loop times must be seconds (12.5) or m:ss (1:02.5)" % r["slot"]["stage"])
        if ls is not None and le is not None and ls >= le: raise ValueError("%s: loop start must be before loop end" % r["slot"]["stage"])
        return dict(file=r["file"], loop_start=ls, loop_end=le, volume_db=round(r["vol"].get(), 1))
    def save():
        S["install_dir"] = inst.get().strip(); S["tracks"] = {}; S["compress"] = bool(comp.get())
        for k in rows:
            t = collect(k)
            if t: S["tracks"][k] = t
        for k, t in parked.items(): S["tracks"].setdefault(k, t)      # still undecided: asked about again at the next start
        json.dump(S, open(DATA + "settings.json", "w"), indent=1)
    def set_file(key, path, fresh=True):
        r = rows[key]; r["file"] = path
        r["name"].set(os.path.basename(path) if path else "(game's own music)")
        if path and fresh:
            status.set("Measuring loudness of %s ..." % os.path.basename(path)); root.update_idletasks()
            lt = loop_tags(path); r["ls"].set(fmt_time(lt[0]) if lt else ""); r["le"].set(fmt_time(lt[1]) if lt else "")
            r["vol"].set(auto_volume(path))
            status.set("%s: volume set automatically to %+.1f dB%s. Set the loop points, then use Preview." % (os.path.basename(path), r["vol"].get(), "; loop points read from the file's tags" if lt else ""))
        if not path: r["ls"].set(""); r["le"].set(""); r["vol"].set(0.0)
    def apply_tracks(tracks):
        """fills every row from a set of tracks (a track whose file is not there leaves its row empty)"""
        parked.clear()
        for k, r in rows.items():
            t = tracks.get(k); ok = bool(t and t.get("file") and os.path.isfile(t["file"]))
            set_file(k, t["file"] if ok else None, fresh=False)
            if ok: r["ls"].set(fmt_time(t.get("loop_start"))); r["le"].set(fmt_time(t.get("loop_end"))); r["vol"].set(float(t.get("volume_db", 0.0)))
    def pick(key):
        cur = rows[key]["file"]
        p = filedialog.askopenfilename(title="Music for " + rows[key]["slot"]["stage"], initialdir=os.path.dirname(cur) if cur else None,
                                       filetypes=AUDIO_TYPES)
        if p:
            try: set_file(key, p)
            except Exception as e: messagebox.showerror("Stage Music Tool", str(e))
    def auto(key):
        r = rows[key]
        if r["file"]: status.set("Measuring loudness ..."); root.update_idletasks(); r["vol"].set(auto_volume(r["file"])); status.set("%s: volume set to %+.1f dB (same loudness as the other stage tracks)." % (r["slot"]["stage"], r["vol"].get()))
    playing = {"btn": None, "timer": None}      # the preview button that currently reads "Stop preview"
    def stop():
        winsound.PlaySound(None, 0)
        if playing["timer"]: root.after_cancel(playing["timer"])
        if playing["btn"]: playing["btn"].config(text=playing["text"])
        playing.update(btn=None, timer=None)
    def play(key, mode):
        """mode 'loop' = the 4 s before the loop end, then 4 s from the loop start, exactly as the game will join them; 'start' = the whole track from its start, once.
        The pressed button reads "Stop preview" while its clip plays: pressing it again stops, and it changes back when the clip ends"""
        btn = rows[key]["play_" + mode]; mine = playing["btn"] is btn; stop()
        if mine: return
        try:
            t = collect(key)
            if not t: return
            pcm, n, ls = track_frames(pcm_of(t["file"]), t)
            seg = pcm[max(0, n - 4 * RATE) * 4:n * 4] + pcm[ls * 4:min(n, ls + 4 * RATE) * 4] if mode == "loop" else pcm[:n * 4]
            if abs(t["volume_db"]) > 0.01:      # ffmpeg applies the volume: fast enough for a whole song
                r = subprocess.run([bankpatch.FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-i", "-", "-af", "volume=%.2fdB" % t["volume_db"], "-f", "s16le", "-"], input=seg, capture_output=True, **bankpatch.NOWIN)
                if r.returncode or len(r.stdout) != len(seg): raise RuntimeError("could not prepare the preview: " + r.stderr.decode(errors="replace")[-200:])
                seg = r.stdout
            w = wave.open(prev, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(seg); w.close()
            winsound.PlaySound(prev, winsound.SND_FILENAME | winsound.SND_ASYNC)
            playing.update(btn=btn, text=btn.cget("text"), timer=root.after(int(len(seg) / 4 / RATE * 1000) + 300, stop)); btn.config(text="Stop preview")
            status.set("%s: playing %s (track %.2f s, loop back to %.3f s, %+.1f dB)" % (rows[key]["slot"]["stage"], "the loop join: last 4 s, then from the loop start" if mode == "loop" else "the whole track from the start", n / RATE, ls / RATE, t["volume_db"]))
        except Exception as e: messagebox.showerror("Stage Music Tool", str(e))
    count = {}
    for s in SLOTS:
        grid = grids[s["tab"]]; i = count[s["tab"]] = count.get(s["tab"], 0) + 1
        k = s["key"]; r = rows[k] = dict(slot=s, file=None, name=tk.StringVar(), ls=tk.StringVar(), le=tk.StringVar(), ll=tk.StringVar(), busy=[False], vol=tk.DoubleVar(value=0.0), db=tk.StringVar())
        ttk.Label(grid, text=s["stage"] + ("" if k in READY else "   (not available yet)")).grid(row=i, column=0, sticky="w", **pad)
        ttk.Label(grid, textvariable=r["name"], foreground="#333", width=34).grid(row=i, column=1, sticky="we", **pad)
        ttk.Button(grid, text="Choose...", width=9, command=lambda k=k: pick(k)).grid(row=i, column=2, **pad)
        ttk.Button(grid, text="Clear", width=6, command=lambda k=k: set_file(k, None)).grid(row=i, column=3, **pad)
        ttk.Entry(grid, textvariable=r["ls"], width=11).grid(row=i, column=4, **pad); ttk.Entry(grid, textvariable=r["le"], width=11).grid(row=i, column=5, **pad)
        ttk.Entry(grid, textvariable=r["ll"], width=11).grid(row=i, column=6, **pad)
        def sync(src, r=r):              # loop length <-> loop end; the loop end is what gets saved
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
        for v in ("ls", "le", "ll"): r[v].trace_add("write", lambda *a, v=v, sync=sync: sync(v))
        ttk.Scale(grid, from_=VOL_MIN, to=VOL_MAX, variable=r["vol"], length=170).grid(row=i, column=7, **pad)
        ttk.Label(grid, textvariable=r["db"], width=8).grid(row=i, column=8, sticky="w", **pad)
        r["vol"].trace_add("write", lambda *a, r=r: r["db"].set("%+.1f dB" % r["vol"].get()))
        ttk.Button(grid, text="Auto", width=5, command=lambda k=k: auto(k)).grid(row=i, column=9, **pad)
        r["play_loop"] = ttk.Button(grid, text="Loop join", width=12, command=lambda k=k: play(k, "loop")); r["play_loop"].grid(row=i, column=10, **pad)
        r["play_start"] = ttk.Button(grid, text="Start", width=12, command=lambda k=k: play(k, "start")); r["play_start"].grid(row=i, column=11, **pad)
    first = json.loads(json.dumps(S["tracks"])); lost = missing_tracks(first)
    apply_tracks(first); parked.update({k: first[k] for k in lost})
    bot = ttk.Frame(root, padding=8); bot.pack(fill="x")
    ttk.Label(bot, text="Volume: 0 dB = the file as it is; Auto matches the loudness of the game's own stage music. The game's music slider still applies on top.", foreground="#555").pack(anchor="w")
    ttk.Label(bot, textvariable=status, wraplength=1150, justify="left").pack(anchor="w", pady=(4, 6))
    prog = ttk.Progressbar(bot, mode="determinate", maximum=1000); prog.pack(fill="x", pady=(0, 6))
    def show(m, f):                      # called from the build thread
        root.after(0, lambda: (status.set("%s  (%d%%)" % (m, round(f * 100))), prog.config(value=f * 1000)))
    bar = ttk.Frame(bot); bar.pack(fill="x")
    comp = tk.BooleanVar(value=bool(S.get("compress", True)))
    ttk.Checkbutton(bar, text="Compress the music (about 1 MB per minute instead of 11.5 MB; uncompressed = the exact original sound)", variable=comp).pack(side="left")
    go = ttk.Button(bar, text="Build & Install"); go.pack(side="right")
    def run_build():
        try: save()
        except ValueError as e: messagebox.showerror("Stage Music Tool", str(e)); return
        if not os.path.isdir(game_dirs(S["install_dir"])[0]): messagebox.showerror("Stage Music Tool", "Set the Rivals 2 install folder first (the folder that contains Rivals2)."); return
        go.state(["disabled"]); snap = json.loads(json.dumps(S)); prog.config(value=0)
        for k in parked:
            if not rows[k]["file"]: snap["tracks"].pop(k, None); status.set("Starting ...")
        def work():
            end = 0
            try:
                (b, a), used = build(snap, DATA + "build", show)
                show("Copying the music into the game folder ...", 0.97); install(snap, DATA + "build"); end = 1000
                msg = "Installed (%.0f MB). Custom music on: %s. Everything else plays the game's own music." % (a / 1e6, ", ".join(used) or "nothing")
                skipped = [s["stage"] for s in chosen(snap) if s["key"] not in READY]
                if skipped: msg += "  Skipped (not available yet): " + ", ".join(skipped) + "."
            except Exception as e: msg = "FAILED: %s" % e; root.after(0, messagebox.showerror, "Stage Music Tool", str(e))
            root.after(0, lambda: (status.set(msg), prog.config(value=end), go.state(["!disabled"])))
        threading.Thread(target=work, daemon=True).start()
    go.config(command=run_build)
    def run_uninstall():
        if not messagebox.askyesno("Stage Music Tool", "Remove the custom stage music from the game?\n(Your choices in this window are kept.)"): return
        try: save(); n = uninstall(S); status.set("Removed %d file(s) from the game: everything plays the game's own music again." % n)
        except Exception as e: messagebox.showerror("Stage Music Tool", str(e))
    ttk.Button(bar, text="Uninstall", command=run_uninstall).pack(side="right", padx=(0, 6))
    def fix_missing(tracks, miss, preset=None):
        """window for the tracks whose music file is gone: each one is relinked (the user points at the file's new place) or removed.
        -> (tracks with the answers applied, {lost path: new path}), "delete" (delete the whole preset) or None (cancelled, nothing decided)"""
        win = tk.Toplevel(root); win.title("Music files not found"); win.transient(root); win.resizable(False, False)
        ans = {}; out = [None]; lab = {}; info = tk.StringVar()       # ans: stage key -> new path, or None = remove the track
        ttk.Label(win, wraplength=860, justify="left", padding=(12, 10), text=(('The preset "%s" uses' % preset) if preset else "Your saved music choices use")
                  + " %d music file%s that could not be found. They may have been moved, renamed or deleted.\n\n" % (len(miss), "" if len(miss) == 1 else "s")
                  + "For each one: Relink... lets you point at where the file is now (its loop points and volume are kept), Remove takes that track out"
                  + (" of the preset" if preset else "") + ", so the stage plays the game's own music.").pack(anchor="w")
        box = ttk.Frame(win, padding=(12, 0)); box.pack(fill="both", expand=True); body = box
        if len(miss) > 8:                 # a long list scrolls
            cv = tk.Canvas(box, highlightthickness=0, height=380); sb = ttk.Scrollbar(box, orient="vertical", command=cv.yview); cv.config(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y"); cv.pack(side="left", fill="both", expand=True); body = ttk.Frame(cv); cv.create_window(0, 0, window=body, anchor="nw")
            body.bind("<Configure>", lambda e: cv.config(scrollregion=cv.bbox("all"), width=body.winfo_reqwidth()))
            win.bind("<MouseWheel>", lambda e: cv.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        def refresh(note=""):
            left = 0
            for k in miss:
                if k not in ans: lab[k].config(text="Not found", foreground="#b00020"); left += 1
                elif ans[k]: lab[k].config(text="Relinked to " + ans[k], foreground="#1a7f37")
                else: lab[k].config(text="Will be removed", foreground="#555")
            ok.state(["disabled" if left else "!disabled"]); allb.state(["disabled" if left == 0 else "!disabled"])
            info.set((note + "  " if note else "") + ("%d still to decide." % left if left else "All decided: press Continue."))
        def relink(k):
            old = tracks[k]["file"]
            p = filedialog.askopenfilename(parent=win, title="Where is %s now?" % os.path.basename(old), initialfile=os.path.basename(old), filetypes=AUDIO_TYPES)
            if not p: return
            ans[k] = p; n = 0
            for o in miss:                # the undecided others: the same lost file on another stage, or a lost file that lies in the folder just picked
                if o in ans: continue
                f = tracks[o]["file"]; c = p if f == old else os.path.dirname(p) + "/" + os.path.basename(f)
                if os.path.isfile(c): ans[o] = c; n += 1
            refresh("Found %d more of the missing files in the same folder and relinked %s too." % (n, "it" if n == 1 else "them") if n else "")
        def remove(k): ans[k] = None; refresh()
        for i, k in enumerate(miss):
            ttk.Label(body, text=rows[k]["slot"]["stage"], font=("Segoe UI", 9, "bold")).grid(row=2 * i, column=0, sticky="w", padx=(0, 12), pady=(6, 0))
            ttk.Label(body, text=tracks[k]["file"], wraplength=560, justify="left").grid(row=2 * i, column=1, sticky="w", pady=(6, 0))
            ttk.Button(body, text="Relink...", width=9, command=lambda k=k: relink(k)).grid(row=2 * i, column=2, rowspan=2, padx=(12, 4))
            ttk.Button(body, text="Remove", width=9, command=lambda k=k: remove(k)).grid(row=2 * i, column=3, rowspan=2, padx=(0, 8))
            lab[k] = ttk.Label(body, wraplength=560, justify="left"); lab[k].grid(row=2 * i + 1, column=1, sticky="w")
        body.columnconfigure(1, weight=1, minsize=570)
        ttk.Label(win, textvariable=info, padding=(12, 8, 12, 0), foreground="#555").pack(anchor="w")
        bar = ttk.Frame(win, padding=12); bar.pack(fill="x")
        def remove_all():
            for k in miss: ans.setdefault(k, None)
            refresh()
        def kill():
            if messagebox.askyesno(T, 'Delete the preset "%s"?\n(No music file is touched.)' % preset, parent=win): out[0] = "delete"; win.destroy()
        def done():
            new = {k: dict(t) for k, t in tracks.items()}
            for k in miss:
                if ans[k]: new[k]["file"] = ans[k]
                else: del new[k]
            out[0] = (new, {tracks[k]["file"]: ans[k] for k in miss if ans[k]}); win.destroy()
        allb = ttk.Button(bar, text="Remove all not found", command=remove_all); allb.pack(side="left")
        if preset: ttk.Button(bar, text="Delete this preset", command=kill).pack(side="left", padx=6)
        ok = ttk.Button(bar, text="Continue", command=done); ok.pack(side="right")
        ttk.Button(bar, text="Cancel" if preset else "Not now", command=win.destroy).pack(side="right", padx=6)
        refresh(); win.update_idletasks()
        win.geometry("+%d+%d" % (root.winfo_rootx() + max(0, (root.winfo_width() - win.winfo_reqwidth()) // 2), root.winfo_rooty() + 60))
        win.grab_set(); win.focus_set(); root.wait_window(win)
        return out[0]
    def moved_note(moved, skip=None):
        try: n = len(relink_presets(moved, skip))
        except OSError: n = 0
        return "  The relinked files were also updated in %d other preset%s." % (n, "" if n == 1 else "s") if n else ""
    def current():
        """the window's choices as a set of tracks; ValueError (with the message to show) when a loop time is wrong"""
        return {k: t for k in rows for t in [collect(k)] if t}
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
            tracks, moved = res
            try: save_preset(name, tracks)      # the answers are kept, so the preset does not ask again
            except OSError: pass
            note = "  %d track%s relinked, %d removed." % (len(moved_keys := [k for k in miss if k in tracks]), "" if len(moved_keys) == 1 else "s", len(miss) - len(moved_keys)) + moved_note(moved, name)
        apply_tracks(tracks); S["preset"] = name; show_preset(); keep()
        status.set('Preset "%s" loaded: custom music on %d stage%s.%s  Press Build & Install to put it in the game.' % (name, len(tracks), "" if len(tracks) == 1 else "s", note))
    for b, c in zip(pbtn, (preset_save, preset_save_as, preset_delete)): b.config(command=c)
    pbox.bind("<<ComboboxSelected>>", preset_pick); show_preset()
    def startup_missing():                # the choices saved last time point at files that are gone
        res = fix_missing(first, lost)
        if res is None: status.set("%d track%s with a missing music file left undecided: you will be asked again the next time the tool starts." % (len(lost), "" if len(lost) == 1 else "s")); return
        apply_tracks(res[0]); note = moved_note(res[1]); keep()
        status.set("Missing music files sorted out: %d relinked, %d removed.%s" % (len([k for k in lost if k in res[0]]), len([k for k in lost if k not in res[0]]), note))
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
            t = tk.Text(box, width=72, height=10, wrap="word", font=("Segoe UI", 9), relief="solid", borderwidth=1, padx=6, pady=4)
            sb = ttk.Scrollbar(box, orient="vertical", command=t.yview); t.config(yscrollcommand=sb.set); sb.pack(side="right", fill="y"); t.pack(side="left", fill="both")
            t.insert("1.0", rel["notes"][:6000]); t.config(state="disabled")
        bar = ttk.Frame(win, padding=12); bar.pack(fill="x")
        def pick(a): out[0] = a; win.destroy()
        if can: ttk.Button(bar, text="Update now", command=lambda: pick("now")).pack(side="right")
        ttk.Button(bar, text="Not now" if can else "Close", command=win.destroy).pack(side="right", padx=6)
        ttk.Button(bar, text="Skip this version", command=lambda: pick("skip")).pack(side="left")
        win.update_idletasks()
        win.geometry("+%d+%d" % (root.winfo_rootx() + max(0, (root.winfo_width() - win.winfo_reqwidth()) // 2), root.winfo_rooty() + 60))
        win.grab_set(); win.focus_set(); root.wait_window(win)
        return out[0]
    def run_update(rel):
        if "disabled" in go.state(): messagebox.showinfo(T, "Wait until Build & Install has finished, then update."); return
        try: save()
        except ValueError as e: messagebox.showerror(T, "%s\n\nCorrect it first: the update restarts the program." % e); return
        stop(); go.state(["disabled"]); upd.state(["disabled"]); new = sys.executable + ".new"; prog.config(value=0)
        def finish(err):
            if not err:
                try: swap_exe(new); root.destroy(); return
                except OSError as e: err = e
            try: os.remove(new)
            except OSError: pass
            if isinstance(err, OSError): err = "The tool could not replace its own program file (%s).\n\nIf it sits in a protected folder, move it somewhere like the Desktop or Documents and try again." % err
            go.state(["!disabled"]); upd.state(["!disabled"]); prog.config(value=0); status.set("The update was not installed: you still have version %s." % VERSION)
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
    if lost and "--shot" not in sys.argv: root.after(400, startup_missing)
    if FROZEN and "--shot" not in sys.argv:      # the exe looks for a newer version each time it starts, and tidies up after an update
        threading.Thread(target=clean_update_files, daemon=True).start(); root.after(1500, check_updates, False)
    if not FFMPEG: root.after(300, lambda: messagebox.showerror("Stage Music Tool", NO_FFMPEG))
    if "--shot" in sys.argv:      # self-check: draw the window, save a picture, quit
        def shot():
            from PIL import ImageGrab
            if "--casual" in sys.argv: book.select(1)
            if "--menus" in sys.argv: book.select(2)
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
