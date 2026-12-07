"""The Waveform tab of the Stage Music Tool: draws a music file's waveform so a loop point can be found by eye and by ear.
Zoom goes from the whole track down to single samples; a click places the cursor and its exact time is shown in seconds.
The audio is the 48 kHz stereo version the tool puts in the game, so a time read here is the time to type in a loop box."""
import array, math, os, time
RATE = 48000
BLOCK = 256                        # frames per entry of the overview (highest and lowest sample of each block)
RULER = 22                         # height of the time ruler
# the colours now in use (the main window hands over the ones of its light or dark look: WaveView.colours)
COL = dict(bg="#ffffff", wave="#4a6fa5", wave2="#9bb3d4", grid="#e3e6ea", line="#c9ccd1", text="#555555", cursor="#0a58ca", start="#1a7f37", end="#b00020",
           loop="#eef6ee", play="#d9822b", edge="#b5b5b5", none="#999999", tip="#ffffe1", tipfg="#222222", tipedge="#222222")
STEPS = [s * m for m in (0.00001, 0.0001, 0.001, 0.01, 0.1, 1, 10, 100, 1000) for s in (1, 2, 5)]      # seconds between ruler marks

def clock(sec):
    """12.5 -> '0:12.500'"""
    return "%d:%06.3f" % (sec // 60, sec % 60)

def zoom_text(n, width, fpp):
    """the line that tells how far the view is zoomed in: 1x = the whole track fills the view"""
    z = max(1.0, n / width / fpp); sec = min(n, width * fpp) / RATE
    zoom = "%.1fx" % z if z < 10 else "{:,}x".format(int(round(z)))
    span = clock(sec) if sec >= 60 else "%.2f seconds" % sec if sec >= 1 else "%.1f milliseconds" % (sec * 1000) if sec >= 0.01 else "%d samples" % round(sec * RATE)
    scale = "1 pixel = %s samples" % "{:,}".format(int(round(fpp))) if fpp >= 1.5 else "1 pixel = 1 sample" if fpp >= 0.75 else "1 sample = %d pixels" % round(1 / fpp)
    return "Zoom: %s     showing %s     %s" % (zoom, span, scale)

class Tip:
    """a short explanation that appears under a widget while the mouse rests on it"""
    WAIT = 500                         # milliseconds the mouse must rest first
    def __init__(self, tk, widget, text):
        self.tk, self.w, self.text, self.timer, self.win = tk, widget, text, None, None
        widget.bind("<Enter>", self.enter, add="+"); widget.bind("<Leave>", self.hide, add="+"); widget.bind("<ButtonPress>", self.hide, add="+")
    def enter(self, e=None): self.hide(); self.timer = self.w.after(self.WAIT, self.show)
    def show(self):
        self.timer = None
        if self.win or not self.w.winfo_viewable(): return
        tk, w = self.tk, self.w; text = self.text() if callable(self.text) else self.text
        if not text: return
        self.win = win = tk.Toplevel(w); win.wm_overrideredirect(True); win.attributes("-topmost", True)
        tk.Label(win, text=text, justify="left", wraplength=360, background=COL["tip"], foreground=COL["tipfg"], relief="flat", borderwidth=0, highlightthickness=1, highlightbackground=COL["tipedge"], padx=6, pady=3, font=("Segoe UI", 9)).pack()
        win.update_idletasks(); x = w.winfo_rootx() + 8; y = w.winfo_rooty() + w.winfo_height() + 4
        x = max(0, min(x, w.winfo_screenwidth() - win.winfo_reqwidth() - 4))
        if y + win.winfo_reqheight() > w.winfo_screenheight() - 4: y = w.winfo_rooty() - win.winfo_reqheight() - 4      # no room below: above the widget
        win.wm_geometry("+%d+%d" % (x, y))
    def hide(self, e=None):
        if self.timer: self.w.after_cancel(self.timer); self.timer = None
        if self.win: self.win.destroy(); self.win = None

class WaveView:
    def __init__(self, parent, tk, ttk, filedialog, messagebox, decode, parse_time, fmt_time, play, stop, status, filetypes):
        """decode(path) -> 48 kHz stereo s16 bytes; play(bytes, done) starts a clip and calls done() when it ends or is stopped; stop() stops it;
        status(text) shows a line at the bottom of the main window"""
        self.tk, self.ttk, self.fd, self.mb = tk, ttk, filedialog, messagebox
        self.decode, self.parse, self.fmt, self.play, self.stop, self.status, self.types = decode, parse_time, fmt_time, play, stop, status, filetypes
        self.a = array.array("h"); self.n = 0; self.hi = self.lo = array.array("h"); self.path = None
        self.x0 = 0.0; self.fpp = 1.0          # frame at the left edge, frames per pixel
        self.cursor = 0; self.ls = None; self.le = None      # frames
        self.apply = None; self.playing = None; self.busy = False; self.pending = None
        pad = dict(padx=4, pady=2); self.tips = []
        def btn(row, text, command, tip, side="left", show=True, **kw):
            b = ttk.Button(row, text=text, command=command, **kw); self.tips.append(Tip(tk, b, tip))
            if show: b.pack(side=side, **pad)
            return b
        top = ttk.Frame(parent, padding=(6, 6, 6, 2)); top.pack(fill="x")
        btn(top, "Open file...", self.open, "Pick any music file to look at. The file itself is not changed.")
        self.title = tk.StringVar(value="No file open. Use Open file..., or the Waveform button of a song on one of the other tabs.")
        ttk.Label(top, textvariable=self.title).pack(side="left", padx=8)
        self.info = tk.StringVar(); ttk.Label(top, textvariable=self.info, style="Dim.TLabel").pack(side="right")
        self.cv = tk.Canvas(parent, height=250, background=COL["bg"], highlightthickness=1, highlightbackground=COL["edge"], highlightcolor=COL["edge"], takefocus=1)
        self.cv.pack(fill="both", expand=True, padx=6)
        self.sb = ttk.Scrollbar(parent, orient="horizontal", command=self.scroll); self.sb.pack(fill="x", padx=6)
        ttk.Label(parent, style="Dim.TLabel", padding=(6, 2), text="Click or drag in the waveform to place the cursor. Mouse wheel = zoom in and out at the mouse pointer. "
                  "Shift + mouse wheel or the bar below the waveform = move along the track. Left / Right arrow keys = move the cursor one sample (hold Shift: 100 samples).").pack(anchor="w")
        r1 = ttk.Frame(parent, padding=(6, 2)); r1.pack(fill="x")
        ttk.Label(r1, text="Cursor (seconds):", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.cur = tk.StringVar(); e = ttk.Entry(r1, textvariable=self.cur, width=13); e.pack(side="left", **pad)
        e.bind("<Return>", self.typed_cursor); e.bind("<FocusOut>", self.typed_cursor)
        self.cur2 = tk.StringVar(); ttk.Label(r1, textvariable=self.cur2, width=34, style="Dim.TLabel").pack(side="left", **pad)
        btn(r1, "Copy", self.copy, "Copies the cursor's time in seconds, ready to paste into a loop box.", width=6)
        btn(r1, "Set loop start here", lambda: self.mark("ls"), "Puts the loop start at the cursor: the point the song jumps back to.")
        btn(r1, "Set loop end here", lambda: self.mark("le"), "Puts the loop end at the cursor: the point where the song jumps back to the loop start.")
        btn(r1, "Snap cursor to zero crossing", self.snap, "Moves the cursor to the nearest sample where the wave crosses the middle line. A loop point placed there is the least likely to click.")
        r2 = ttk.Frame(parent, padding=(6, 2)); r2.pack(fill="x")
        self.v = {k: tk.StringVar() for k in ("ls", "le")}; self.len = tk.StringVar(); self.named = []
        for k, name, col in (("ls", "Loop start (seconds):", "start"), ("le", "Loop end (seconds):", "end")):
            l = ttk.Label(r2, text=name, foreground=COL[col], font=("Segoe UI", 9, "bold")); l.pack(side="left"); self.named.append((l, col))
            ttk.Entry(r2, textvariable=self.v[k], width=13).pack(side="left", **pad)
            btn(r2, "Go to", lambda k=k: self.goto(k), "Moves the cursor and the view to the %s." % name.split(" (")[0].lower(), width=6).pack_configure(padx=(0, 10))
            self.v[k].trace_add("write", lambda *a, k=k: self.typed_loop(k))
        ttk.Label(r2, textvariable=self.len, style="Dim.TLabel", width=30).pack(side="left", **pad)
        btn(r2, "Clear loop points", self.clear_loop, "Empties the loop start and the loop end on this tab. The song's row keeps its loop points until you press Apply.")
        self.apply_btn = btn(r2, "Apply loop points", self.do_apply, "Writes this loop start and loop end into the loop boxes of the song's row. They are used at the next build.", show=False)
        r3 = ttk.Frame(parent, padding=(6, 2, 6, 8)); r3.pack(fill="x")
        self.b_play = btn(r3, "Play from cursor", lambda: self.start("cursor"), "Plays the track from the cursor to its end. Press again to stop.", width=17)
        self.b_join = btn(r3, "Play loop join", lambda: self.start("join"), "Plays the 4 seconds before the loop end, then 4 seconds from the loop start, as the game will play it. Press again to stop.", width=17)
        ttk.Label(r3, text="   View:").pack(side="left")
        for t, c, tip in (("Zoom in", lambda: self.zoom(0.5), "Shows half as much of the track, so twice the detail. The middle of the view stays where it is."),
                          ("Zoom out", lambda: self.zoom(2.0), "Shows twice as much of the track. The middle of the view stays where it is."),
                          ("Whole track", self.fit, "Shows the whole track at once (zoom 1x)."),
                          ("Zoom to Cursor", self.around, "Shows two seconds of the track with the cursor in the middle."),
                          ("Single samples", self.samples, "Zooms all the way in at the cursor: every sample is drawn as a dot, 8 pixels apart.")):
            btn(r3, t, c, tip)
        self.zoomv = tk.StringVar(); ttk.Label(r3, textvariable=self.zoomv, font=("Segoe UI", 9, "bold")).pack(side="left", padx=10)
        cv = self.cv
        cv.bind("<Configure>", lambda e: self.draw()); cv.bind("<Button-1>", self.click); cv.bind("<B1-Motion>", self.click)
        cv.bind("<MouseWheel>", self.wheel); cv.bind("<Shift-MouseWheel>", lambda e: self.pan(-e.delta / 120 * 0.15))
        for key, d in (("<Left>", -1), ("<Right>", 1), ("<Shift-Left>", -100), ("<Shift-Right>", 100)): cv.bind(key, lambda e, d=d: self.nudge(d))
        cv.bind("<Home>", lambda e: self.set_cursor(0, True)); cv.bind("<End>", lambda e: self.set_cursor(self.n, True))
        self.refresh()
    def colours(self, c):
        """takes over another set of colours (the main window's light or dark look) and draws everything again in them"""
        COL.update(c); self.cv.configure(background=COL["bg"], highlightbackground=COL["edge"], highlightcolor=COL["edge"])
        for l, k in self.named: l.configure(foreground=COL[k])
        self.draw()

    # ---- the file ----
    def open(self):
        p = self.fd.askopenfilename(title="Music file to look at", initialdir=os.path.dirname(self.path) if self.path else None, filetypes=self.types)
        if p: self.load(p)
    def load(self, path, loop_start=None, loop_end=None, title=None, apply=None):
        """shows a file; loop_start / loop_end in seconds or None. apply(loop start s or None, loop end s or None) = where Apply loop points sends them
        (title = the name of that place, such as a stage); without it the tab only shows the file. -> False when the file could not be read"""
        self.stop(); self.status("Reading %s ..." % os.path.basename(path)); self.cv.update_idletasks()
        try: pcm = self.decode(path)
        except Exception as e: self.status(""); self.mb.showerror("Stage Music Tool", str(e)); return False
        a = array.array("h"); a.frombytes(pcm[:len(pcm) // 4 * 4]); del pcm
        n = len(a) // 2; hi = array.array("h"); lo = array.array("h")
        for i in range(0, len(a), BLOCK * 2): s = a[i:i + BLOCK * 2]; hi.append(max(s)); lo.append(min(s))
        self.a, self.n, self.hi, self.lo, self.path, self.apply = a, n, hi, lo, path, apply
        fr = lambda s: None if s is None else max(0, min(n, round(s * RATE)))
        self.ls, self.le = fr(loop_start), fr(loop_end); self.cursor = self.ls or 0
        self.title.set(os.path.basename(path) + ("   (%s)" % title if title else ""))
        self.info.set("%s long   %d samples at %d per second" % (clock(n / RATE), n, RATE))
        if apply: self.apply_btn.config(text="Apply loop points to %s" % title); self.apply_btn.pack(side="right", padx=4, pady=2)
        else: self.apply_btn.pack_forget()
        self.fit(); self.refresh()
        self.status("%s: click in the waveform to read a time, set the loop start and loop end, and use Play loop join to hear the result." % os.path.basename(path))
        return True
    def linked_to(self, apply): return self.apply is apply
    def unlink(self):
        self.apply = None; self.apply_btn.pack_forget()
        if self.path: self.title.set(os.path.basename(self.path))

    # ---- view ----
    def width(self): return max(50, self.cv.winfo_width())
    def clamp(self):
        w = self.width(); most = max(self.n / w, 1 / 32); self.fpp = max(1 / 32, min(most, self.fpp))
        self.x0 = max(0.0, min(self.x0, self.n - w * self.fpp))
    def xof(self, f): return (f - self.x0) / self.fpp
    def fit(self): self.fpp = max(1, self.n) / self.width(); self.x0 = 0.0; self.draw()
    def zoom(self, k, x=None):
        x = self.width() / 2 if x is None else x; f = self.x0 + x * self.fpp
        self.fpp *= k; self.clamp(); self.x0 = f - x * self.fpp; self.draw()
    def around(self): self.fpp = RATE * 2 / self.width(); self.clamp(); self.x0 = self.cursor - self.width() / 2 * self.fpp; self.draw()      # two seconds across
    def samples(self): self.fpp = 1 / 8; self.x0 = self.cursor - self.width() / 2 * self.fpp; self.draw()
    def pan(self, part): self.x0 += part * self.width() * self.fpp; self.draw()
    def wheel(self, e):
        if self.n: self.zoom(0.8 if e.delta > 0 else 1.25, e.x)
        return "break"
    def scroll(self, how, v, unit=None):
        if not self.n: return
        if how == "moveto": self.x0 = float(v) * self.n
        else: self.x0 += int(v) * self.width() * self.fpp * (0.9 if unit == "pages" else 0.1)
        self.draw()
    def show(self, f):
        """moves the view when frame f is outside it"""
        w = self.width()
        if not 0 <= self.xof(f) <= w - 1: self.x0 = f - w / 2 * self.fpp; self.draw()
        else: self.marks()

    # ---- drawing ----
    def draw(self):
        cv = self.cv; cv.delete("all"); w = self.width(); h = max(60, cv.winfo_height())
        if not self.n:
            cv.create_text(w / 2, h / 2, text="No file open", fill=COL["none"]); self.sb.set(0, 1); self.zoomv.set(""); return
        self.clamp(); x0, fpp, a, n = self.x0, self.fpp, self.a, self.n; self.zoomv.set(zoom_text(n, w, fpp))
        mid = RULER + (h - RULER) / 2; sc = (h - RULER) / 2 * 0.94 / 32768
        # loop region
        if self.ls is not None or self.le is not None:
            xa = max(0, self.xof(self.ls or 0)); xb = min(w, self.xof(self.le if self.le is not None else n))
            if xb > xa: cv.create_rectangle(xa, RULER, xb, h, fill=COL["loop"], outline="")
        # ruler
        step = next((s for s in STEPS if s * RATE / fpp >= 95), STEPS[-1]); dec = max(0, -math.floor(math.log10(step) + 1e-9)); k = math.floor(x0 / RATE / step)
        while True:
            t = k * step; x = self.xof(t * RATE); k += 1
            if x > w: break
            if x < -1: continue
            cv.create_line(x, 0, x, h, fill=COL["grid"])
            cv.create_text(x + 3, 2, anchor="nw", fill=COL["text"], font=("Segoe UI", 8), text=(clock(t) if step >= 1 and t >= 60 else "%.*f s" % (dec, t)))
        cv.create_line(0, RULER, w, RULER, fill=COL["line"]); cv.create_line(0, mid, w, mid, fill=COL["grid"])
        # waveform
        if fpp >= 1:
            top = []; bot = []; last = min(w, int(math.ceil((n - x0) / fpp)))
            for x in range(last):
                f0 = int(x0 + x * fpp); f1 = min(n, max(f0 + 1, int(x0 + (x + 1) * fpp)))
                if f0 >= n: break
                if fpp >= BLOCK * 2: i0 = f0 // BLOCK; i1 = max(i0 + 1, -(-f1 // BLOCK)); mx = max(self.hi[i0:i1]); mn = min(self.lo[i0:i1])
                else: s = a[f0 * 2:f1 * 2]; mx = max(s); mn = min(s)
                top += [x, mid - mx * sc]; bot += [mid - mn * sc + 1, x]
            if len(top) >= 4: bot.reverse(); cv.create_polygon(top + bot, fill=COL["wave"], outline=COL["wave"])
        else:                             # single samples: one line per channel, a dot per sample when there is room
            f0 = max(0, int(x0) - 1); f1 = min(n, int(x0 + w * fpp) + 2)
            for ch, col in ((0, COL["wave"]), (1, COL["wave2"])):
                pts = []
                for f in range(f0, f1): pts += [self.xof(f), mid - a[f * 2 + ch] * sc]
                if len(pts) >= 4: cv.create_line(pts, fill=col)
                if fpp <= 1 / 6:
                    for i in range(0, len(pts), 2): cv.create_rectangle(pts[i] - 2, pts[i + 1] - 2, pts[i] + 2, pts[i + 1] + 2, fill=col, outline="")
        self.sb.set(x0 / n, min(1.0, (x0 + w * fpp) / n)); self.marks()
    def marks(self):
        cv = self.cv; cv.delete("mark"); w = self.width(); h = max(60, cv.winfo_height())
        if not self.n: return
        def line(f, col, text, y):
            x = self.xof(f)
            if -1 <= x <= w:
                cv.create_line(x, 0, x, h, fill=col, width=2 if text else 1, tags="mark")
                if text:
                    left = x > w - 80; cv.create_text(x + (-4 if left else 4), y, anchor="ne" if left else "nw", fill=col, font=("Segoe UI", 8, "bold"), text=text, tags="mark")
        if self.ls is not None: line(self.ls, COL["start"], "Loop start", RULER + 2)
        if self.le is not None: line(self.le, COL["end"], "Loop end", RULER + 14)
        line(self.cursor, COL["cursor"], "", 0)
        if self.playing: line(self.playing["at"], COL["play"], "", 0)

    # ---- cursor and loop points ----
    def refresh(self):
        """the numbers next to the waveform"""
        self.busy = True
        try:
            on = bool(self.n); sec = self.cursor / RATE
            self.cur.set(self.fmt(round(sec, 6)) if on else ""); self.cur2.set("sample %d    %s" % (self.cursor, clock(sec)) if on else "")
            for k, f in (("ls", self.ls), ("le", self.le)): self.v[k].set("" if f is None else self.fmt(round(f / RATE, 6)))
        finally: self.busy = False
        self.loop_note()
    def loop_note(self):
        if not self.n: self.len.set(""); return
        a = self.ls or 0; b = self.le if self.le is not None else self.n
        self.len.set("Loop length: %s seconds" % self.fmt(round((b - a) / RATE, 6)) if b > a else "Loop start is not before the loop end")
    def set_cursor(self, f, show=False):
        if not self.n: return
        self.cursor = max(0, min(self.n, int(round(f)))); self.refresh()
        if show: self.show(self.cursor)
        else: self.marks()
    def click(self, e):
        self.cv.focus_set(); self.set_cursor(self.x0 + e.x * self.fpp)
    def nudge(self, d): self.set_cursor(self.cursor + d, True)
    def typed_cursor(self, e=None):
        if self.busy or not self.n: return
        try: v = self.parse(self.cur.get())
        except ValueError: v = None
        if v is None: self.refresh()
        elif round(v * RATE) != self.cursor: self.set_cursor(v * RATE, True)
    def typed_loop(self, k):
        if self.busy or not self.n: return
        try: v = self.parse(self.v[k].get())
        except ValueError: return          # half-typed number
        f = None if v is None else max(0, min(self.n, round(v * RATE)))
        if k == "ls": self.ls = f
        else: self.le = f
        self.loop_note(); self.draw()
    def mark(self, k):
        if not self.n: return
        if k == "ls": self.ls = self.cursor
        else: self.le = self.cursor
        self.refresh(); self.draw()
    def clear_loop(self): self.ls = self.le = None; self.refresh(); self.draw()
    def goto(self, k):
        f = self.ls if k == "ls" else self.le
        if f is None: f = 0 if k == "ls" else self.n
        self.set_cursor(f, True)
    def copy(self):
        if self.n: self.cv.clipboard_clear(); self.cv.clipboard_append(self.cur.get()); self.status("Copied %s (the cursor's time in seconds)." % self.cur.get())
    def snap(self):
        """moves the cursor to the nearest sample where the wave crosses zero: a loop point there is the least likely to click"""
        if not self.n: return
        a, n, c = self.a, self.n, min(self.cursor, self.n - 1); m = lambda f: a[f * 2] + a[f * 2 + 1]
        for d in range(0, RATE // 10):
            for f in (c - d, c + d):
                if 1 <= f < n and (m(f - 1) < 0) != (m(f) < 0):
                    self.set_cursor(f - 1 if abs(m(f - 1)) < abs(m(f)) else f, True)
                    self.status("Cursor moved %d sample%s to where the wave crosses zero." % (abs(self.cursor - c), "" if abs(self.cursor - c) == 1 else "s")); return
        self.status("No zero crossing within a tenth of a second of the cursor.")
    def do_apply(self):
        if not self.apply: return
        a = self.ls or 0; b = self.le if self.le is not None else self.n
        if b <= a: self.mb.showerror("Stage Music Tool", "The loop start must be before the loop end."); return
        self.apply(None if self.ls is None else round(self.ls / RATE, 6), None if self.le is None else round(self.le / RATE, 6))

    # ---- playback ----
    def start(self, mode):
        btn = self.b_play if mode == "cursor" else self.b_join; mine = self.playing and self.playing["btn"] is btn
        self.stop()                        # ends whatever is playing (finished() puts the button back)
        if mine or not self.n: return
        if mode == "cursor":
            c = 0 if self.cursor >= self.n else self.cursor; parts = [(c, self.n - c)]
        else:
            a = self.ls or 0; b = self.le if self.le is not None else self.n
            if b <= a: self.mb.showerror("Stage Music Tool", "The loop start must be before the loop end."); return
            p0 = max(0, b - 4 * RATE); parts = [(p0, b - p0), (a, min(4 * RATE, b - a))]
        seg = b"".join(self.a[f * 2:(f + c) * 2].tobytes() for f, c in parts)
        self.playing = dict(btn=btn, text=btn.cget("text"), parts=parts, t0=time.perf_counter(), at=parts[0][0], timer=None)
        btn.config(text="Stop"); self.play(seg, self.finished); self.tick()
    def tick(self):
        p = self.playing
        if not p: return
        f = (time.perf_counter() - p["t0"]) * RATE
        for start, count in p["parts"]:
            if f < count: p["at"] = int(start + f); break
            f -= count
        w = self.width()
        if p["parts"][0][1] and not 0 <= self.xof(p["at"]) <= w: self.x0 = p["at"] - w * 0.1 * self.fpp; self.draw()      # follow the playback
        else: self.marks()
        p["timer"] = self.cv.after(40, self.tick)
    def finished(self):
        p, self.playing = self.playing, None
        if p:
            if p["timer"]: self.cv.after_cancel(p["timer"])
            p["btn"].config(text=p["text"]); self.marks()
