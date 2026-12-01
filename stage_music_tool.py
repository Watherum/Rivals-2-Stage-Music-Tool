"""Stage Music Tool: pick a music file, loop points and volume for each Rivals 2 stage, then build + install the music bank.
No FMOD Studio needed: bankpatch.py writes the bank from template/. Needs ffmpeg on PATH (decoding, loudness).
   python stage_music_tool.py            the window
   python stage_music_tool.py --build <dir>   build from settings.json into <dir> without the window (for checks)"""
import hashlib, json, os, re, subprocess, sys, threading, shutil, struct, tempfile, wave, zlib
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
TABS = [("competitive", "Competitive Stages"), ("casual", "Casual Stages")]
NOWIN = dict(creationflags=0x08000000) if os.name == "nt" else {}

def load_settings():
    try: s = json.load(open(DATA + "settings.json"))
    except Exception: s = {}
    s.setdefault("install_dir", ""); s.setdefault("tracks", {})     # a fresh install starts empty: the user sets the game folder (Browse / Detect)
    return s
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
    rel = ["FMOD/PrivateIntegrationData/BankLookup"] + [x for s in use for x in ("Maps/GameplayLevels/" + s["skin"], "StageMusic/mus_stage_" + s["key"])]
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

def main():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    import winsound
    S = load_settings(); root = tk.Tk()
    for k in list(S["tracks"]):           # tracks of an older layout whose stage no longer exists
        if k not in {s["key"] for s in SLOTS}: del S["tracks"][k]
    root.title("Rivals 2 Stage Music Tool Powered by Watherum"); root.minsize(1180, 780)
    try: root.iconbitmap(default=H + "icon.ico")      # window and taskbar icon, also for the dialogs
    except Exception: pass
    try: ttk.Style().theme_use("vista")
    except Exception: pass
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
    book = ttk.Notebook(root); book.pack(fill="both", expand=True, padx=8); grids = {}
    for tab, title in TABS:
        grid = grids[tab] = ttk.Frame(book, padding=(6, 6)); book.add(grid, text="  %s  " % title)
        for c, (h, w) in enumerate([("Stage", 0), ("Music file", 1), ("", 0), ("", 0), ("Loop start (seconds)", 0), ("Loop end (seconds)", 0), ("Loop length (seconds)", 0), ("Volume", 0), ("", 0), ("", 0), ("Preview", 0), ("", 0)]):
            ttk.Label(grid, text=h, font=("Segoe UI", 9, "bold")).grid(row=0, column=c, sticky="w", **pad); grid.columnconfigure(c, weight=w)
    status = tk.StringVar(value="Choose a file for the stages you want. A stage without a file keeps the game's own music. Loop start and loop end are typed in SECONDS, for example 12.5 (m:ss.xxx such as 1:02.5 also works); empty loop start = loop from the beginning, empty loop end = end of the file (both empty = the whole track loops). Loop length = loop end minus loop start: type it and the loop end is filled in for you.")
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
    def pick(key):
        cur = rows[key]["file"]
        p = filedialog.askopenfilename(title="Music for " + rows[key]["slot"]["stage"], initialdir=os.path.dirname(cur) if cur else None,
                                       filetypes=[("Audio", "*.wav *.mp3 *.ogg *.flac *.m4a *.opus *.aac *.wma *.brstm *.aiff *.nus3audio"), ("All files", "*.*")])
        if p:
            try: set_file(key, p)
            except Exception as e: messagebox.showerror("Stage Music Tool", str(e))
    def auto(key):
        r = rows[key]
        if r["file"]: status.set("Measuring loudness ..."); root.update_idletasks(); r["vol"].set(auto_volume(r["file"])); status.set("%s: volume set to %+.1f dB (same loudness as the other stage tracks)." % (r["slot"]["stage"], r["vol"].get()))
    def play(key, mode):
        """mode 'loop' = the 4 s before the loop end, then 4 s from the loop start, exactly as the game will join them; 'start' = first 8 s"""
        try:
            t = collect(key)
            if not t: return
            pcm, n, ls = track_frames(pcm_of(t["file"]), t)
            seg = pcm[max(0, n - 4 * RATE) * 4:n * 4] + pcm[ls * 4:min(n, ls + 4 * RATE) * 4] if mode == "loop" else pcm[:min(n, 8 * RATE) * 4]
            import array
            a = array.array("h", seg); g = 10 ** (t["volume_db"] / 20)
            if abs(g - 1) > 1e-3: a = array.array("h", [max(-32768, min(32767, int(x * g))) for x in a])
            w = wave.open(prev, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(a.tobytes()); w.close()
            winsound.PlaySound(prev, winsound.SND_FILENAME | winsound.SND_ASYNC)
            status.set("%s: playing %s (track %.2f s, loop back to %.3f s, %+.1f dB)" % (rows[key]["slot"]["stage"], "the loop join: last 4 s, then from the loop start" if mode == "loop" else "the first 8 s", n / RATE, ls / RATE, t["volume_db"]))
        except Exception as e: messagebox.showerror("Stage Music Tool", str(e))
    def stop(): winsound.PlaySound(None, 0)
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
        ttk.Button(grid, text="Loop join", width=9, command=lambda k=k: play(k, "loop")).grid(row=i, column=10, **pad)
        ttk.Button(grid, text="Start", width=6, command=lambda k=k: play(k, "start")).grid(row=i, column=11, **pad)
        t = S["tracks"].get(k)
        set_file(k, t["file"] if t and t.get("file") and os.path.exists(t["file"]) else None, fresh=False)
        if r["file"]: r["ls"].set(fmt_time(t.get("loop_start"))); r["le"].set(fmt_time(t.get("loop_end"))); r["vol"].set(float(t.get("volume_db", 0.0)))
        else: r["vol"].set(0.0)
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
    ttk.Button(bar, text="Stop preview", command=stop).pack(side="right", padx=6)
    ttk.Button(bar, text="Save settings", command=lambda: (save(), status.set("Settings saved."))).pack(side="right")
    def run_build():
        try: save()
        except ValueError as e: messagebox.showerror("Stage Music Tool", str(e)); return
        if not os.path.isdir(game_dirs(S["install_dir"])[0]): messagebox.showerror("Stage Music Tool", "Set the Rivals 2 install folder first (the folder that contains Rivals2)."); return
        go.state(["disabled"]); snap = json.loads(json.dumps(S)); prog.config(value=0); status.set("Starting ...")
        def work():
            end = 0
            try:
                (b, a), used = build(snap, DATA + "build", show)
                show("Copying the music into the game folder ...", 0.97); install(snap, DATA + "build"); end = 1000
                msg = "Installed (%.0f MB). Custom music on %d stage%s: %s. Every other stage plays the game's own music." % (a / 1e6, len(used), "" if len(used) == 1 else "s", ", ".join(used) or "none")
                skipped = [s["stage"] for s in chosen(snap) if s["key"] not in READY]
                if skipped: msg += "  Skipped (not available yet): " + ", ".join(skipped) + "."
            except Exception as e: msg = "FAILED: %s" % e; root.after(0, messagebox.showerror, "Stage Music Tool", str(e))
            root.after(0, lambda: (status.set(msg), prog.config(value=end), go.state(["!disabled"])))
        threading.Thread(target=work, daemon=True).start()
    go.config(command=run_build)
    def run_uninstall():
        if not messagebox.askyesno("Stage Music Tool", "Remove the custom stage music from the game?\n(Your choices in this window are kept.)"): return
        try: save(); n = uninstall(S); status.set("Removed %d file(s) from the game: every stage plays the game's own music again." % n)
        except Exception as e: messagebox.showerror("Stage Music Tool", str(e))
    ttk.Button(bar, text="Uninstall", command=run_uninstall).pack(side="right", padx=(0, 6))
    def close():
        stop()
        try: save()
        except Exception: pass
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    if not FFMPEG: root.after(300, lambda: messagebox.showerror("Stage Music Tool", NO_FFMPEG))
    if "--shot" in sys.argv:      # self-check: draw the window, save a picture, quit
        def shot():
            from PIL import ImageGrab
            if "--casual" in sys.argv: book.select(1)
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
