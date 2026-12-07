"""Drives the real window through the preset system in a throw-away folder (no audio, no game, your settings are not touched):
save as, load, the "music files not found" window (relink, same-folder relink, remove, cancel, delete the preset), a damaged
preset file, delete, and missing files at start (not now / relink).      python test/test_presets.py [--shots <folder>]"""
import json, os, sys, shutil, tempfile
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, H)
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import stage_music_tool as m
TMP = tempfile.mkdtemp(prefix="smt_presets_").replace("\\", "/") + "/"
m.DATA = TMP; m.PRESETS = TMP + "presets/"
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
K = [s["key"] for s in m.SLOTS if s["key"] in m.READY][:5]
def touch(p):
    os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").close(); return p
A, B, C = (touch(TMP + "music1/%s.wav" % n) for n in "abc")
X, Y = (touch(TMP + "music2/%s.wav" % n) for n in "xy")
GONE = TMP + "gone/"
def trk(f, ls=None, le=None, vol=0.0): return dict(file=f, loop_start=ls, loop_end=le, volume_db=vol)
def settings(): return json.load(open(TMP + "settings.json"))
def preset(n): return json.load(open(m.PRESETS + n + ".json"))["tracks"]
def walk(w):
    yield w
    for c in w.winfo_children(): yield from walk(c)
def button(w, text): return [b for b in walk(w) if isinstance(b, ttk.Button) and b.cget("text") == text]
answers = {}; asked = []
def canned(name):
    def f(*a, **k): asked.append(name); return answers[name]
    return f
messagebox.askyesno = canned("yesno"); messagebox.askyesnocancel = canned("yesnocancel"); messagebox.askokcancel = canned("okcancel")
messagebox.showerror = lambda *a, **k: asked.append("error: %s" % (a[1] if len(a) > 1 else k)); messagebox.showinfo = lambda *a, **k: asked.append("info")
simpledialog.askstring = canned("string"); filedialog.askopenfilename = canned("file")
shot_n = [0]
def shot(w, name):
    if not SHOTS: return
    from PIL import ImageGrab
    w.update(); x, y = w.winfo_rootx(), w.winfo_rooty(); os.makedirs(SHOTS, exist_ok=True)
    ImageGrab.grab((x - 8, y - 32, x + w.winfo_width() + 8, y + w.winfo_height() + 8)).save(os.path.join(SHOTS, name + ".png"))

def run(script, draw=True):
    """starts the window and runs script(root) in place of the event loop. draw=False: the script gets the window before anything is
    drawn or any timer has run (the not-found window of the start would otherwise open, and wait for an answer, before the script is there)"""
    def loop(root):
        if draw: root.update()
        script(root)
        root.tk.call(root.protocol("WM_DELETE_WINDOW"))          # close the window as the user would: this saves the settings
    tk.Tk.mainloop = loop; m.main()
def pick(root, name, modal=None):
    box = [w for w in walk(root) if isinstance(w, ttk.Combobox)][0]
    assert name in box.cget("values"), (name, box.cget("values"))
    seen = []
    def drive():
        win = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        assert win, "the not-found window did not open"
        seen.append(1); modal(win[0])
    if modal: root.after(300, drive)
    box.set(name); box.event_generate("<<ComboboxSelected>>"); root.update()
    assert bool(modal) == bool(seen)
    return box.get()

def first(root):
    # save the starting choices (a, b) as "Set A"
    answers["string"] = "  Set  A. "; button(root, "Save as new...")[0].invoke()
    assert preset("Set A") == {K[0]: trk(A, 1.5, 20.0, -3.0), K[1]: trk(B)}, preset("Set A")
    # other presets, written as another machine / an older folder layout would leave them
    m.save_preset("Set B", {K[0]: trk(GONE + "x.wav", 2.0, None, -6.0), K[1]: trk(GONE + "y.wav"), K[2]: trk(GONE + "z.wav"), K[3]: trk(C), K[4]: trk(GONE + "x.wav")})
    m.save_preset("Set C", {K[2]: trk(GONE + "x.wav"), K[3]: trk(GONE + "q.wav")})
    m.save_preset("Set D", {K[0]: trk(GONE + "n.wav")})
    open(m.PRESETS + "Broken.json", "w").write("{ not json")
    button(root, "Save preset")[0].invoke()            # refreshes nothing by itself; the list is re-read on every pick
    [w for w in walk(root) if isinstance(w, ttk.Combobox)][0].config(values=m.preset_names())
    # load Set B: 4 lost tracks -> relink x (y is found beside it, the second x follows), remove z
    def modal_b(win):
        shot(win, "1_not_found")
        assert "disabled" in button(win, "Continue")[0].state()
        answers["file"] = X; button(win, "Relink...")[0].invoke()
        assert "disabled" in button(win, "Continue")[0].state()          # z is still undecided
        button(win, "Remove")[2].invoke(); shot(win, "2_decided")
        assert "disabled" not in button(win, "Continue")[0].state()
        button(win, "Continue")[0].invoke()
    assert pick(root, "Set B", modal_b) == "Set B"
    want = {K[0]: trk(X, 2.0, None, -6.0), K[1]: trk(Y), K[3]: trk(C), K[4]: trk(X)}
    assert preset("Set B") == want, preset("Set B")
    assert preset("Set C") == {K[2]: trk(X), K[3]: trk(GONE + "q.wav")}, preset("Set C")     # the same lost file in another preset follows
    s = settings()
    assert s["preset"] == "Set B" and s["tracks"] == want, s
    shot(root, "3_loaded")
    # cancel: nothing loaded, nothing changed
    assert pick(root, "Set D", lambda win: button(win, "Cancel")[0].invoke()) == "Set B"
    assert preset("Set D") == {K[0]: trk(GONE + "n.wav")}
    # unchanged window -> Set A loads without a question
    del asked[:]; assert pick(root, "Set A") == "Set A" and not asked, asked
    assert settings()["tracks"] == preset("Set A")
    # change something (remove a song), then pick Set B: asked to save; "no" leaves Set A as it was
    [b for b in root.smt["rows"][K[1]]["songs"][0]["w"] if isinstance(b, ttk.Button) and b.cget("text") == "Remove"][0].invoke()
    answers["yesnocancel"] = None; assert pick(root, "Set B") == "Set A" and asked == ["yesnocancel"], asked     # cancel stays
    answers["yesnocancel"] = True; assert pick(root, "Set B") == "Set B"
    assert preset("Set A") == {K[0]: trk(A, 1.5, 20.0, -3.0)}, preset("Set A")                                   # yes saved the change first
    # delete from inside the not-found window
    answers["yesno"] = True
    assert pick(root, "Set D", lambda win: button(win, "Delete this preset")[0].invoke()) == "Set B"
    assert not os.path.exists(m.PRESETS + "Set D.json")
    # a damaged preset file: offered for deletion
    assert pick(root, "Broken") == "Set B" and not os.path.exists(m.PRESETS + "Broken.json")
    # Save as onto an existing name replaces it; bad names are refused
    seq = iter(['bad/name', "set c"]); simpledialog.askstring = lambda *a, **k: next(seq)
    button(root, "Save as new...")[0].invoke()
    assert any(a.startswith("error") for a in asked) and m.preset_names() == ["Set A", "Set B", "Set C"], (asked, m.preset_names())
    assert preset("Set C") == want
    # delete the loaded preset: the window keeps its choices
    button(root, "Delete preset")[0].invoke()
    assert m.preset_names() == ["Set A", "Set B"]
    s = settings(); assert s["preset"] == "" and s["tracks"] == want, s

def at_start(root, modal):
    """waits for the not-found window that opens shortly after the tool starts, then lets modal(window) answer it"""
    def look(tries=60):
        win = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        if win: modal(win[0])
        elif tries: root.after(50, look, tries - 1)
        else: raise AssertionError("the not-found window did not open at start")
    root.after(50, look)
    for _ in range(40): root.update(); root.after(30)
def start_not_now(root):
    def modal(win):
        shot(win, "4_start_not_found"); assert not button(win, "Delete this preset"); button(win, "Not now")[0].invoke()
    at_start(root, modal)
def start_relink(root):
    def modal(win):
        answers["file"] = A; button(win, "Relink...")[0].invoke(); button(win, "Continue")[0].invoke()
    at_start(root, modal)

try:
    json.dump({"install_dir": "", "tracks": {K[0]: trk(A, 1.5, 20.0, -3.0), K[1]: trk(B)}}, open(TMP + "settings.json", "w"))
    run(first)
    # the saved choices point at files that are gone when the tool starts
    lostset = {K[0]: trk(GONE + "a.wav", 3.0, 9.0, -2.0), K[3]: trk(C)}
    json.dump({"install_dir": "", "tracks": lostset, "preset": ""}, open(TMP + "settings.json", "w"))
    os.remove(m.PRESETS + "Set A.json"); os.remove(m.PRESETS + "Set B.json")
    run(start_not_now, draw=False); assert settings()["tracks"] == lostset, settings()            # undecided: kept, asked again
    run(start_relink, draw=False); assert settings()["tracks"] == {K[0]: trk(A, 3.0, 9.0, -2.0), K[3]: trk(C)}, settings()
    print("presets: ALL OK")
finally: shutil.rmtree(TMP, ignore_errors=True)
