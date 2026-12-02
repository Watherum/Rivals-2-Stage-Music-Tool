"""Checks the update code against a throw-away web server on this computer (GitHub is never contacted, your settings are not touched):
version comparing, reading a release, the download checks (size, checksum, not a program, other download address refused) and the
window's Check for updates button (newest already / newer offered / skip remembered / no release).      python test/test_update.py"""
import hashlib, http.server, json, os, sys, tempfile, threading, time
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, H)
import tkinter as tk
from tkinter import ttk, messagebox
import stage_music_tool as m
TMP = tempfile.mkdtemp(prefix="smt_update_").replace("\\", "/") + "/"
m.DATA = TMP; m.PRESETS = TMP + "presets/"
EXE = b"MZ" + bytes(range(256)) * 2000; SHA = hashlib.sha256(EXE).hexdigest()
state = {}                                  # what the fake GitHub answers: release (dict or None = 404), asset bytes

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/latest": body = json.dumps(state["release"]).encode() if state["release"] else None
        elif self.path.startswith("/dl/"): body = state["asset"]
        else: body = None
        self.send_response(200 if body is not None else 404); self.send_header("Content-Length", str(len(body or b""))); self.end_headers(); self.wfile.write(body or b"")
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d/" % srv.server_port; m.UPDATE_API = BASE + "latest"; m.UPDATE_FROM = BASE + "dl/"
def release(tag, size=len(EXE), sha=SHA, url=None, notes="- first change\n- second change"):
    a = dict(name="Rivals.2.Stage.Music.Tool.exe", browser_download_url=url or m.UPDATE_FROM + tag + "/Rivals.2.Stage.Music.Tool.exe", size=size)
    if sha: a["digest"] = "sha256:" + sha
    return dict(tag_name=tag, body=notes, assets=[dict(name="ffmpeg.notice.txt", browser_download_url=m.UPDATE_FROM + "x.txt", size=3), a])
def fails(f, part):
    try: f()
    except RuntimeError as e: assert part in str(e), e; return
    raise AssertionError("expected an error with: " + part)

# --- versions ---
assert m.ver_tuple("v1.2") == (1, 2, 0, 0) and m.ver_tuple("1.10.0") > m.ver_tuple("1.9.9") and m.ver_tuple("v1.1.0") == m.ver_tuple("1.1")
assert m.ver_tuple(m.VERSION) > (0, 0, 0, 0)

# --- reading a release ---
state.update(release=release("v9.9.9"), asset=EXE); r = m.latest_release()
assert r["version"] == "9.9.9" and r["size"] == len(EXE) and r["sha256"] == SHA and r["url"].endswith(".exe") and "second" in r["notes"], r
state["release"] = release("v9.9.9", url="http://127.0.0.1:1/elsewhere/tool.exe"); assert m.latest_release()["url"] is None      # an exe from another address is ignored
state["release"] = None; fails(m.latest_release, "No published version")
old = m.UPDATE_API; m.UPDATE_API = "http://127.0.0.1:1/latest"; fails(m.latest_release, "Could not reach GitHub"); m.UPDATE_API = old

# --- downloading ---
dest = TMP + "tool.exe.new"; seen = []
state["release"] = release("v9.9.9"); r = m.latest_release(); m.download_update(r, dest, seen.append)
assert open(dest, "rb").read() == EXE and seen[-1] == 1.0 and seen == sorted(seen), seen[-3:]
for bad, part in ((dict(r, size=len(EXE) + 5), "incomplete"), (dict(r, sha256="0" * 64), "checksum"), (dict(r, url=m.UPDATE_FROM + "missing"), "could not be downloaded")):
    if "missing" in bad["url"]: state["asset"] = None
    fails(lambda: m.download_update(bad, dest), part); assert not os.path.exists(dest), "a bad download must not be left behind"
state["asset"] = b"<html>not a program</html>"; fails(lambda: m.download_update(dict(r, size=None, sha256=None), dest), "not a program"); assert not os.path.exists(dest)
state["asset"] = EXE

# --- the window ---
asked = []
messagebox.showinfo = lambda *a, **k: asked.append("info: " + a[1]); messagebox.showerror = lambda *a, **k: asked.append("error: " + str(a[1]))
def walk(w):
    yield w
    for c in w.winfo_children(): yield from walk(c)
def button(w, text): return [b for b in walk(w) if isinstance(b, ttk.Button) and b.cget("text") == text]
def wait(root, cond, what):
    end = time.time() + 10
    while not cond():
        root.update(); time.sleep(0.02)
        assert time.time() < end, "timed out waiting for " + what
def script(root):
    root.update(); upd = button(root, "Check for updates")[0]
    assert [l for l in walk(root) if isinstance(l, ttk.Label) and l.cget("text") == "Version " + m.VERSION], "version label"
    def check(press=None):
        """presses Check for updates; press = the button to press in the offer window (None = no window expected) -> texts of that window"""
        n = len(asked); seen = []
        def answer():
            wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
            if not wins: root.after(50, answer); return
            seen.extend(str(l.cget("text")) for l in walk(wins[0]) if isinstance(l, ttk.Label)); seen.extend(b.cget("text") for b in walk(wins[0]) if isinstance(b, ttk.Button))
            seen.extend(t.get("1.0", "end") for t in walk(wins[0]) if isinstance(t, tk.Text)); button(wins[0], press)[0].invoke()
        if press: root.after(50, answer)
        upd.invoke()
        wait(root, lambda: "disabled" not in upd.state() and (press is None or seen), "the check"); return seen, asked[n:]
    state["release"] = release("v" + m.VERSION); assert check() == ([], ["info: You have the newest version (%s)." % m.VERSION])
    state["release"] = release("v0.9"); assert check()[1][0].startswith("info: You have the newest")
    state["release"] = None; assert check()[1] == ["error: No published version was found."]
    state["release"] = release("v9.9.9"); seen, said = check("Skip this version")
    assert not said and any("Version 9.9.9" in s and "You have version " + m.VERSION in s and "git pull" in s for s in seen) and any("second change" in s for s in seen), seen
    assert "Update now" not in seen, "running from source: nothing to install"
    assert json.load(open(TMP + "settings.json"))["skip_update"] == "9.9.9"
    seen, said = check("Close"); assert seen and not said, "the button still offers a skipped version"
    root.destroy()
class Now:                                  # the window's worker threads hand their result to Tk's event loop, which this script replaces: run them in line
    def __init__(self, target, daemon=None): self.start = target
class Threads: Thread = Now
m.threading = Threads
real = tk.Tk.mainloop; tk.Tk.mainloop = lambda root, *a: script(root); sys.argv = sys.argv[:1]
try: m.main()
finally: tk.Tk.mainloop = real
srv.shutdown()
print("update checks: ALL OK")
