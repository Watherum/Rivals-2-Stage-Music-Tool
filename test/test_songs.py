"""Drives the real window through what version 2.0 added, in a throw-away folder (your settings are not touched, nothing is played):
several songs per stage (add, clear, the limit, how they are saved and loaded back, presets), the Character Select row, and the
Waveform tab (opening a song, cursor, loop points, zoom levels, sending the loop points back to the song's row).
   python test/test_songs.py [--shots <folder>]"""
import json, os, sys, shutil, tempfile, wave, math, struct
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, H)
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import winsound
import stage_music_tool as m
TMP = tempfile.mkdtemp(prefix="smt_songs_").replace("\\", "/") + "/"
m.DATA = TMP; m.PRESETS = TMP + "presets/"
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
K = [s["key"] for s in m.SLOTS if "skin" in s][:4]
def tone(name, hz, sec=3.0):
    p = TMP + name + ".wav"; n = int(sec * 48000); w = wave.open(p, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<hh", v, v) for v in (int(9000 * math.sin(2 * math.pi * hz * i / 48000) * min(1.0, i / 24000)) for i in range(n)))); w.close(); return p
F = [tone("song%d" % i, 200 + 60 * i) for i in range(14)]
def trk(f, ls=None, le=None, vol=0.0): return dict(file=f, loop_start=ls, loop_end=le, volume_db=vol)
def settings(): return json.load(open(TMP + "settings.json"))
def walk(w):
    yield w
    for c in w.winfo_children(): yield from walk(c)
def button(w, text): return [b for b in walk(w) if isinstance(b, ttk.Button) and b.cget("text") == text]
asked = []; played = []; files = []
messagebox.showinfo = lambda *a, **k: asked.append("info: %s" % a[1]); messagebox.showerror = lambda *a, **k: asked.append("error: %s" % a[1])
messagebox.askyesno = messagebox.askokcancel = lambda *a, **k: True; messagebox.askyesnocancel = lambda *a, **k: False
filedialog.askopenfilenames = lambda *a, **k: tuple(files); simpledialog.askstring = lambda *a, **k: "Many"
winsound.PlaySound = lambda *a: played.append(a[0])
m.auto_volume = lambda p: -4.0                      # the loudness measurement itself is not what is tested here
def shot(w, name):
    if not SHOTS: return
    from PIL import ImageGrab
    w.update(); x, y = w.winfo_rootx(), w.winfo_rooty(); os.makedirs(SHOTS, exist_ok=True)
    ImageGrab.grab((x, y, x + w.winfo_width(), y + w.winfo_height())).save(os.path.join(SHOTS, name + ".png"))
def run(script):
    def loop(root):
        root.attributes("-topmost", True); root.update(); script(root); root.tk.call(root.protocol("WM_DELETE_WINDOW"))
    tk.Tk.mainloop = loop; m.main()
def settle(root):
    """waits for the loudness measurements that run beside the window"""
    import time
    t0 = time.time()
    while root.smt["busy"]() and time.time() - t0 < 30: root.update(); time.sleep(0.01)
    root.update(); assert not root.smt["busy"]()
def names(R): return [os.path.basename(r["file"]) if r["file"] else None for r in R["songs"]]

def songs(root):
    rows, wv, book = root.smt["rows"], root.smt["wave"], root.smt["book"]; A, B = rows[K[0]], rows[K[1]]
    assert names(A) == ["song0.wav", "song1.wav", "song2.wav"] and names(B) == ["song3.wav"] and names(rows[K[2]]) == [], (names(A), names(B))
    assert [r["tag"].cget("text") for r in A["songs"]] == ["Song 1", "Song 2", "Song 3"]
    # every stage is a section: a heading with the stage's name and + Add song, which says how many songs lie under it
    head = lambda R: [w.cget("text") for w in R["head"].winfo_children()]
    assert head(A)[1:3] == [A["slot"]["stage"], "+ Add song"] and head(A)[3].startswith("3 songs: one is picked at random") and head(B)[3] == "1 song" and "game's own music" in head(rows[K[2]])[3], head(A)
    assert int(A["head"].grid_info()["row"]) == A["base"] and not button(rows[K[2]]["grid"], "Choose...")[3 + 1:] and len(button(root, "+ Add song")) == len(m.SLOTS)
    assert A["songs"][1]["ls"].get() == "1.5" and A["songs"][1]["vol"].get() == -3.0
    assert "characterselect" in rows and rows["characterselect"]["slot"]["tab"] == "menu"
    shot(root, "1_songs")
    # + Add song: two more files; the new songs get the file's automatic volume
    files[:] = F[4:6]; A["add"].invoke()
    assert names(A)[3:] == ["song4.wav", "song5.wav"] and A["songs"][4]["db"].get() == "measuring"      # the rows are there at once, the measuring runs beside the window
    settle(root); assert A["songs"][4]["db"].get() == "-4.0 dB"
    # the arrow on a stage's bar hides its songs and shows them again; adding a song opens the stage
    shown = lambda R: [bool(r["tag"].winfo_ismapped()) for r in R["songs"]]
    A["chev"].event_generate("<Button-1>"); root.update(); assert A["shut"] and shown(A) == [False] * 5 and A["chev"].cget("text") == "\u25B6" and "hidden" in head(A)[-1]
    shot(root, "1b_collapsed")
    A["chev"].event_generate("<Button-1>"); root.update(); assert not A["shut"] and shown(A) == [True] * 5 and A["chev"].cget("text") == "\u25BC"
    assert names(A) == ["song%d.wav" % i for i in (0, 1, 2, 4, 5)] and A["songs"][4]["vol"].get() == -4.0, names(A)
    # so does a click anywhere else on the bar, one change per click; + Add song only adds, and a bar without songs does nothing
    hx, hy = A["head"].winfo_width() - 10, A["head"].winfo_height() // 2
    assert root.winfo_containing(A["head"].winfo_rootx() + hx, A["head"].winfo_rooty() + hy) is A["head"]      # the bar's empty right end
    for w in (A["head"], A["name"], A["note"], A["chev"]):
        for want in (True, False): w.event_generate("<Button-1>", x=5, y=5); w.event_generate("<ButtonRelease-1>", x=5, y=5); root.update(); assert A["shut"] is want and shown(A) == [not want] * 5, w
    files[:] = []; A["add"].event_generate("<Enter>"); A["add"].event_generate("<Button-1>", x=5, y=5); A["add"].event_generate("<ButtonRelease-1>", x=5, y=5); root.update(); assert not A["shut"]
    E = rows[K[2]]; E["head"].event_generate("<Button-1>", x=5, y=5); root.update(); assert not E["songs"] and not E["shut"] and E["head"].cget("cursor") == "" and A["head"].cget("cursor") == "hand2"
    # Collapse all / Expand all: one pair per stage tab, for that tab's stages only; the list is back inside its tab afterwards
    ca, ea = button(root, "Collapse all"), button(root, "Expand all"); assert len(ca) == len(ea) == len(m.TABS)
    tabs = [t for t, _ in m.TABS]; on = [k for k in rows if rows[k]["songs"]]; a = tabs.index(A["slot"]["tab"]); cv = root.smt["tabs"][tabs[a]][0]
    cv.yview_moveto(1.0); root.update(); ca[a].invoke(); root.update()
    assert all(rows[k]["shut"] == (rows[k]["slot"]["tab"] == tabs[a]) for k in on) and not any(R["shut"] for R in rows.values() if not R["songs"])
    assert shown(A) == [False] * 5 and 0 <= cv.yview()[0] <= cv.yview()[1] <= 1; shot(root, "1c_collapse_all")
    ca[a].invoke(); ea[(a + 1) % len(tabs)].invoke(); root.update(); assert A["shut"]      # pressing it again, or another tab's button, changes nothing here
    ea[a].invoke(); root.update(); assert not any(R["shut"] for R in rows.values()) and shown(A) == [True] * 5
    cv.yview_moveto(0); shot(root, "1d_expand_all")
    # Remove on the second song takes its row away, the others move up and keep their own loop points
    A["songs"][3]["ls"].set("0.25"); [b for b in A["songs"][1]["w"] if isinstance(b, ttk.Button) and b.cget("text") == "Remove"][0].invoke(); root.update()
    assert names(A) == ["song%d.wav" % i for i in (0, 2, 4, 5)] and A["songs"][2]["ls"].get() == "0.25" and [r["tag"].cget("text") for r in A["songs"]] == ["Song 1", "Song 2", "Song 3", "Song 4"]
    rowof = lambda r: {int(w.grid_info()["row"]) for w in r["w"]}
    assert [rowof(r) for r in A["songs"]] == [{A["base"] + 1 + i} for i in range(4)]
    # + Add song on a stage without songs; the limit is MAX_SONGS
    C = rows[K[2]]; files[:] = F[:14]; del asked[:]; C["add"].invoke(); settle(root)
    assert len(C["songs"]) == m.MAX_SONGS and names(C) == ["song%d.wav" % i for i in range(m.MAX_SONGS)] and asked and asked[0].startswith("info"), (names(C), asked)
    assert "disabled" in C["add"].state() and "disabled" not in A["add"].state()
    shot(root, "2_many")
    # removing the only song of a stage leaves the heading alone
    [b for b in B["songs"][0]["w"] if isinstance(b, ttk.Button) and b.cget("text") == "Remove"][0].invoke()
    assert names(B) == [] and "game's own music" in head(B)[3]
    root.smt["toggle"](K[2], True)                  # left collapsed: the next start shows it collapsed
    # a preset keeps every song
    button(root, "Save as new...")[0].invoke()
    p = json.load(open(m.PRESETS + "Many.json"))["tracks"]
    assert [t["file"] for t in p[K[0]]] == [F[0], F[2], F[4], F[5]] and p[K[0]][2]["loop_start"] == 0.25 and len(p[K[2]]) == m.MAX_SONGS and K[1] not in p, p
    # the Waveform tab, opened from the third song of the first stage
    r = A["songs"][2]; [b for b in r["w"] if isinstance(b, ttk.Button) and b.cget("text") == "Waveform"][0].invoke(); root.update()
    assert book.index(book.select()) == 3 and wv.n == 3 * 48000 and wv.ls == 12000 and wv.le is None and wv.cursor == 12000, (wv.n, wv.ls, wv.le)
    assert wv.linked_to(r["apply"]) and "song 3" in wv.title.get().lower()
    shot(root, "3_wave_whole")
    w = wv.cv.winfo_width(); x = w // 2
    wv.cv.event_generate("<Button-1>", x=x, y=100); root.update()
    assert abs(wv.cursor - 72000) <= wv.fpp + 1 and wv.cur.get() == m.fmt_time(round(wv.cursor / 48000, 6)), (wv.cursor, wv.cur.get())
    for view in (wv.around, wv.samples, lambda: wv.zoom(0.5), lambda: wv.zoom(2.0), wv.fit, lambda: (wv.set_cursor(100000), wv.samples())):      # every way of drawing
        view(); root.update(); assert wv.cv.find_all()
    shot(root, "4_wave_samples")
    # the zoom line next to the View buttons follows every change of the view
    assert "1 sample = 8 pixels" in wv.zoomv.get() and "samples" in wv.zoomv.get().split("showing")[1], wv.zoomv.get()
    wv.fit(); assert wv.zoomv.get().startswith("Zoom: 1.0x     showing 3.00 seconds     1 pixel = "), wv.zoomv.get()
    wv.zoom(0.5); assert wv.zoomv.get().startswith("Zoom: 2.0x     showing 1.50 seconds"), wv.zoomv.get()
    wv.around(); assert wv.zoomv.get().startswith("Zoom: 1.5x     showing 2.00 seconds"), wv.zoomv.get()
    wv.cv.event_generate("<MouseWheel>", x=50, y=100, delta=120); root.update(); assert wv.zoomv.get().startswith("Zoom: 1.9x     showing 1.60 seconds"), wv.zoomv.get()
    # every button of the tab explains itself when the mouse rests on it
    tab = wv.cv.master; tipped = {t.w for t in wv.tips}; bare = [b.cget("text") for b in walk(tab) if isinstance(b, ttk.Button) and b not in tipped]
    assert not bare and len(wv.tips) == 16 and all(t.text for t in wv.tips), bare
    t = [t for t in wv.tips if t.w.cget("text") == "Zoom to Cursor"][0]; t.w.event_generate("<Enter>"); assert t.timer and not t.win
    t.show(); root.update(); assert t.win and "two seconds" in t.win.winfo_children()[0].cget("text") and t.win.winfo_rooty() >= t.w.winfo_rooty() + t.w.winfo_height()
    shot(root, "4b_wave_tip"); t.w.event_generate("<Leave>"); root.update(); assert not t.win and not t.timer
    wv.samples(); wv.set_cursor(100000)
    c0 = wv.cursor; wv.snap(); a = wv.a; mono = lambda f: a[f * 2] + a[f * 2 + 1]
    assert abs(wv.cursor - c0) < 200 and ((mono(wv.cursor - 1) < 0) != (mono(wv.cursor) < 0) or (mono(wv.cursor) < 0) != (mono(wv.cursor + 1) < 0)), (c0, wv.cursor)
    wv.nudge(1); assert wv.cursor == min(wv.n, wv.cursor)
    wv.set_cursor(48000); wv.mark("ls"); wv.cur.set("2.5"); wv.typed_cursor(); assert wv.cursor == 120000
    wv.mark("le"); assert (wv.ls, wv.le) == (48000, 120000) and wv.v["ls"].get() == "1" and wv.v["le"].get() == "2.5" and "1.5 seconds" in wv.len.get(), wv.len.get()
    wv.v["le"].set("2.75"); assert wv.le == 132000                       # typing in the loop boxes moves the markers
    wv.fit(); root.update(); shot(root, "5_wave_loop")
    del played[:]; wv.b_join.invoke(); root.update(); assert played and wv.playing and wv.b_join.cget("text") == "Stop"
    assert wv.playing["parts"] == [(0, 132000), (48000, 84000)], wv.playing["parts"]
    wv.b_join.invoke(); assert not wv.playing and wv.b_join.cget("text") == "Play loop join" and played[-1] is None
    wv.b_play.invoke(); assert wv.playing["parts"] == [(120000, 24000)]; wv.b_play.invoke(); assert not wv.playing
    wv.apply_btn.invoke(); assert r["ls"].get() == "1" and r["le"].get() == "2.75" and r["ll"].get() == "1.75", (r["ls"].get(), r["le"].get(), r["ll"].get())
    # a row preview while the tab plays stops the tab's playback, and taking the row away unlinks the tab
    wv.b_play.invoke(); A["songs"][0]["play_start"].invoke(); root.update()
    assert not wv.playing and A["songs"][0]["play_start"].cget("text") == "Stop preview"
    [b for b in r["w"] if isinstance(b, ttk.Button) and b.cget("text") == "Remove"][0].invoke(); root.update()
    assert not wv.linked_to(r["apply"]) and not wv.apply_btn.winfo_ismapped() and names(A) == ["song0.wav", "song2.wav", "song5.wav"]
    book.select(0); root.update()
    [c for c in walk(root) if isinstance(c, ttk.Checkbutton) and c.cget("text").startswith("Shuffle")][0].invoke()      # the shuffle switch is kept with the settings

def folder(root):
    """Build to folder...: the build goes into a folder laid out like the game's, no install folder is needed and none is touched"""
    out = TMP + "deck"; os.makedirs(out); filedialog.askdirectory = lambda *a, **k: out; del asked[:]
    class Now:                                      # the test has no main loop for a build thread to report to: build on this thread
        def __init__(self, target, **k): self.start = target
    import types; m.threading = types.SimpleNamespace(Thread=Now)      # only the tool's own threads
    b = button(root, "Build to folder...")[0]; b.invoke(); root.update(); assert "disabled" not in b.state()
    root.update(); st = root.smt["status"].get(); assert not st.startswith("FAILED") and not asked, (st, asked)
    got = sorted(os.path.relpath(os.path.join(r, f), out).replace("\\", "/") for r, d, fs in os.walk(out) for f in fs)
    assert got == ["How to install.txt", "Rivals2/Content/FMOD/Desktop/%s.assets.bank" % m.BANK, "Rivals2/Content/FMOD/Desktop/%s.bank" % m.BANK, "Rivals2/Content/Paks/Mods/" + m.PAK], got
    st = root.smt["status"].get(); assert st.startswith("Built into " + out) and not asked and "every stage (shuffle: one of" in st, (st, asked)
    assert os.path.getsize(out + "/Rivals2/Content/FMOD/Desktop/%s.assets.bank" % m.BANK) > 100000 and settings()["output_dir"] == out
    del asked[:]; button(root, "Build & Install")[0].invoke(); assert asked and "Build to folder" in asked[0], asked      # no game folder set: nothing is built, and the message points at the other button
    shot(root, "6_built_to_folder")

def fits(root):
    """a tab that starts without songs: the first song's row must fit inside the tab (nothing cut off on the right), also after a resize"""
    import time
    rows = root.smt["rows"]; R = rows[K[0]]; root.update(); time.sleep(0.3); root.update()
    def inside():
        t0 = time.time()
        while time.time() - t0 < 0.6: root.update(); time.sleep(0.01)
        cv = R["grid"].master; last = [w for r in R["songs"] for w in r["w"]][-1]
        assert last.winfo_ismapped() and last.winfo_rootx() + last.winfo_width() <= cv.winfo_rootx() + cv.winfo_width(), (last.winfo_rootx() + last.winfo_width(), cv.winfo_rootx() + cv.winfo_width())
    files[:] = F[:2]; R["add"].invoke(); settle(root); inside(); shot(root, "7_first_song_fits")
    for g in ("1700x860", "1330x820"): root.geometry(g); inside()

def looks(root):
    """Dark mode: the tick box swaps the colours of the same widgets at once (nothing is rebuilt), and the choice is saved"""
    import waveview
    smt = root.smt; rows = smt["rows"]; R = rows[K[0]]; box = [w for w in walk(root) if isinstance(w, ttk.Checkbutton) and w.cget("text") == "Dark mode"][0]
    before = [str(w) for w in walk(root)]; sizes = lambda: [(w.winfo_width(), w.winfo_height()) for w in R["songs"][0]["w"]]; root.update(); size0 = sizes()
    start = smt["look"](); other = "light" if start == "dark" else "dark"
    for name in (other, start, other):
        box.invoke(); root.update(); c = m.THEMES[name]
        assert smt["look"]() == name and settings()["theme"] == name, (smt["look"](), settings().get("theme"))
        assert R["head"].cget("background") == c["head"] and R["name"].cget("foreground") == c["fg"] and R["grid"].master.cget("background") == c["bg"]
        assert ttk.Style().lookup("TButton", "background") == c["button"] and ttk.Style().lookup("TFrame", "background") == c["bg"] and root.cget("bg") == c["bg"]
        assert smt["wave"].cv.cget("background") == c["wave"]["bg"] and waveview.COL["wave"] == c["wave"]["wave"]
        assert [str(w) for w in walk(root)] == before and sizes() == size0, "the window was rebuilt or its rows changed size"
        shot(root, "8_" + name)
    return other
def looks_kept(root, want):
    assert root.smt["look"]() == want and root.smt["rows"][K[0]]["head"].cget("background") == m.THEMES[want]["head"]

def again(root):
    rows = root.smt["rows"]
    assert names(rows[K[0]]) == ["song0.wav", "song2.wav", "song5.wav"] and len(rows[K[2]]["songs"]) == m.MAX_SONGS and names(rows[K[1]]) == []
    assert rows[K[2]]["shut"] and not rows[K[0]]["shut"] and not rows[K[2]]["songs"][0]["tag"].winfo_ismapped() and settings()["collapsed"] == [K[2]]
    box = [w for w in walk(root) if isinstance(w, ttk.Combobox)][0]; box.set("Many"); box.event_generate("<<ComboboxSelected>>"); root.update()
    assert names(rows[K[0]]) == ["song0.wav", "song2.wav", "song4.wav", "song5.wav"] and rows[K[0]]["songs"][2]["ls"].get() == "0.25", names(rows[K[0]])

try:
    json.dump({"install_dir": "", "tracks": {K[0]: [trk(F[0]), trk(F[1], 1.5, None, -3.0), trk(F[2])], K[1]: trk(F[3])}}, open(TMP + "settings.json", "w"))
    run(songs)
    s = settings()["tracks"]
    assert [t["file"] for t in s[K[0]]] == [F[0], F[2], F[5]] and isinstance(s[K[2]], list) and K[1] not in s, s      # several songs = a list
    assert settings()["shuffle"] is True
    run(again)
    run(folder)
    json.dump(dict(settings(), tracks={K[3]: [trk(F[6])]}), open(TMP + "settings.json", "w"))
    run(lambda root: None)
    assert settings()["tracks"] == {K[3]: trk(F[6])}, settings()["tracks"]                                               # one song = the form older versions read
    json.dump({"install_dir": "", "tracks": {}}, open(TMP + "settings.json", "w")); run(fits)
    seen = []; run(lambda root: seen.append(looks(root))); run(lambda root: looks_kept(root, seen[0]))
    print("songs + waveform: ALL OK")
finally: shutil.rmtree(TMP, ignore_errors=True)
