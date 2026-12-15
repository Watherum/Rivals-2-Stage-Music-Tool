"""Builds real banks from test tones and plays them with the real FMOD runtime (the kit's, plus the game's own banks), to check
what version 2.0 added: several songs per stage picked at random, loop points per song, the character select music beside the
main menu music (and beside the game's own menu music), and what goes in the pak. Needs the mod kit and the game (local_paths.json).
   python test/test_multisong.py"""
import collections, json, os, shutil, struct, sys, tempfile, wave
import numpy as np
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/"); sys.path.insert(0, H)
import stage_music_tool as T, pakwriter, fmod_render, devpaths
TMP = tempfile.mkdtemp(prefix="smt_multi_").replace("\\", "/") + "/"; GB = devpaths.game_banks(); bad = []
MASTER = [GB + "Master.bank", GB + "Master.assets.bank", GB + "Master.strings.bank"]; MUSIC = [GB + "Music.bank", GB + "Music.assets.bank"]
def tone(hz, sec=2.0):
    """a file that is silent for its first half second, then a tone: a loop start of 0.5 s must never play the silence again"""
    p = TMP + "tone%d.wav" % hz; n = int(sec * 48000); x = (np.sin(2 * np.pi * hz * np.arange(n) / 48000) * 8000).astype("<i2"); x[:24000] = 0
    w = wave.open(p, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000); w.writeframes(np.repeat(x, 2).tobytes()); w.close(); return p
def trk(hz, ls=0.5): return dict(file=tone(hz), loop_start=ls, loop_end=None, volume_db=0.0)
def build(name, tracks, compress, **more):
    files = {}; real = pakwriter.write_pak
    pakwriter.write_pak = lambda path, f: (files.update(f), real(path, f))[1]
    try: T.build(dict(tracks=T.tidy(tracks), compress=compress, **more), TMP + name)
    finally: pakwriter.write_pak = real
    return TMP + name, files
def heard(x, a, b):
    s = x[int(a * 48000):int(b * 48000)]
    if np.sqrt((s ** 2).mean()) < 20: return 0
    return int(round(np.fft.rfftfreq(len(s), 1 / 48000)[np.abs(np.fft.rfft(s * np.hanning(len(s)))).argmax()] / 50.0) * 50)
def play(d, guid, times=1, sec=1.0, sets=(), extra=()):
    step = fmod_render.starts(d + "/r.wav", guid, MASTER + list(extra) + [d + "/StageMod_Music.bank", d + "/StageMod_Music.assets.bank"], times, sec, sets)
    w = wave.open(d + "/r.wav"); x = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).mean(1).astype(float); w.close(); return x, step
def check(what, ok, detail=""):
    print("%-74s %s  %s" % (what, "OK" if ok else "WRONG", detail))
    if not ok: bad.append(what)
def event_id(uexp): a, b, c, d = struct.unpack("<4I", uexp[2:18]); return "{%08x-%04x-%04x-%04x-%04x%08x}" % (a, b >> 16, b & 0xffff, c >> 16, c & 0xffff, d)
S = T.SLOT; A, B2, ONE = [s["key"] for s in T.SLOTS if "skin" in s][:3]; MM = "Rivals2/Content/" + S["mainmenu"]["override"] + ".uexp"
try:
    for comp in (False, True):
        kind = "compressed" if comp else "uncompressed"
        d, files = build("a%d" % comp, {A: [trk(400), trk(600), trk(800)], B2: [trk(1000), trk(1200)], ONE: trk(1400), "mainmenu": trk(1600)}, comp)
        x, st = play(d, S[A]["guid"], 45)
        got = collections.Counter(heard(x, k * st + 0.6, k * st + 0.95) for k in range(45))
        check("%s: a stage with 3 songs plays each of them, nothing else" % kind, set(got) == {400, 600, 800} and min(got.values()) >= 5, dict(got))
        x, st = play(d, S[B2]["guid"], 30); got = collections.Counter(heard(x, k * st + 0.6, k * st + 0.95) for k in range(30))
        check("%s: a stage with 2 songs plays both" % kind, set(got) == {1000, 1200} and min(got.values()) >= 5, dict(got))
        x, st = play(d, S[ONE]["guid"], 6); got = {heard(x, k * st + 0.6, k * st + 0.95) for k in range(6)}
        check("%s: a stage with 1 song always plays it" % kind, got == {1400}, got)
        x, st = play(d, S[ONE]["guid"], 1, 6.0); got = [heard(x, t / 2 + 0.05, t / 2 + 0.45) for t in range(11)]
        check("%s: the song loops from its loop start (silent intro only once)" % kind, got[0] == 0 and set(got[2:]) == {1400}, got)
        x, st = play(d, S["mainmenu"]["guid"], 1, 2.0)
        check("%s: main menu alone: the game's menu event plays the main menu song" % kind, event_id(files[MM]) == S["mainmenu"]["guid"] and heard(x, 0.6, 1.9) == 1600)
        want = {"FMOD/PrivateIntegrationData/BankLookup", S["mainmenu"]["override"]} | {x for k in (A, B2, ONE) for x in T.core_files(S[k])}
        check("%s: the pak holds the bank list and exactly the chosen stages" % kind, {f[len("Rivals2/Content/"):-7 if f.endswith(".uasset") else -5] for f in files} == want, len(files))
        d, files = build("b%d" % comp, {"mainmenu": [trk(500), trk(700)], "characterselect": [trk(900), trk(1100)]}, comp)
        split = S["characterselect"]["split"]; ok = event_id(files[MM]) == split
        x, st = play(d, split, 12, 3.0, [(k, 1.0, "par_mus_menu", 1.0) for k in range(12)] + [(k, 2.0, "par_mus_menu", 0.0) for k in range(12)])
        a = collections.Counter(heard(x, k * st + 0.6, k * st + 0.95) for k in range(12)); b = collections.Counter(heard(x, k * st + 1.65, k * st + 1.95) for k in range(12))
        c = collections.Counter(heard(x, k * st + 2.65, k * st + 2.95) for k in range(12))
        check("%s: main menu + character select: each plays its own songs" % kind, ok and set(a) == {500, 700} and set(b) == {900, 1100} and set(c) == {500, 700}, "%s -> %s -> %s" % (dict(a), dict(b), dict(c)))
        d, files = build("c%d" % comp, {"characterselect": trk(900, None)}, comp)
        x, st = play(d, split, 1, 12.0, [(0, 6.0, "par_mus_menu", 1.0), (0, 9.0, "par_mus_menu", 0.0)], MUSIC)
        stock = lambda a, b: np.sqrt((x[int(a * 48000):int(b * 48000)] ** 2).mean()) > 20 and heard(x, a, b) != 900
        check("%s: character select alone: the game's own music on the main menu" % kind, event_id(files[MM]) == split and stock(3.0, 5.9) and heard(x, 7.0, 8.9) == 900 and stock(10.5, 11.9),
              "main %s, select %s, back %s" % (heard(x, 3.0, 5.9), heard(x, 7.0, 8.9), heard(x, 10.5, 11.9)))
        # shuffle: every stage plays one of ALL the stage songs (the same file on two stages counts once), the menus keep their own
        NONE = [s["key"] for s in T.SLOTS if "skin" in s][3]
        d, files = build("s%d" % comp, {A: [trk(400), trk(600)], B2: [trk(1000), trk(600)], ONE: trk(1400), "mainmenu": trk(1600)}, comp, shuffle=True)
        for k, n in ((A, 60), (NONE, 60)):
            x, st = play(d, S[k]["guid"], n, 2.0); got = collections.Counter(heard(x, i * st + 1.3, i * st + 1.9) for i in range(n))      # a song from the pool starts a little later
            check("%s: shuffle: a stage %s plays any of the 4 stage songs" % (kind, "with songs" if k == A else "without songs"), set(got) == {400, 600, 1000, 1400} and min(got.values()) >= 5 and max(got.values()) <= 30, dict(got))
        x, st = play(d, S[A]["guid"], 1, 6.0); got = [heard(x, t / 2 + 0.05, t / 2 + 0.45) for t in range(11)]
        check("%s: shuffle: the song loops from its loop start" % kind, len(set(got[4:])) == 1 and got[4] in (400, 600, 1000, 1400), got)
        x, st = play(d, S["mainmenu"]["guid"], 4); got = {heard(x, i * st + 0.6, i * st + 0.95) for i in range(4)}
        want = {"FMOD/PrivateIntegrationData/BankLookup", S["mainmenu"]["override"]} | {x for s in T.SLOTS if "pool" in s and s["key"] in T.READY for x in T.core_files(s)}
        check("%s: shuffle: the menu keeps its own song, the pak holds every stage" % kind, got == {1600} and {f[len("Rivals2/Content/"):-7 if f.endswith(".uasset") else -5] for f in files} == want, got)
    # two stages the game gives ONE music event: the first has the event itself replaced ("override"), the second its stage definition
    # pointed at an event of its own ("repoint"). Each must be changeable without the other
    names = lambda files: {f[len("Rivals2/Content/"):-7 if f.endswith(".uasset") else -5] for f in files}
    for R in [s for s in T.SLOTS if "repoint" in s]:
        O = [s for s in T.SLOTS if s.get("override") == R["shares"]][0]; RE = "Rivals2/Content/" + R["event"] + ".uexp"; OE = "Rivals2/Content/" + O["override"] + ".uexp"

        d, files = build("r1", {O["key"]: trk(400)}, False); x, st = play(d, O["guid"], 1, 2.0)
        check("%s alone: its song plays, %s keeps the game's music" % (O["stage"], R["stage"]), event_id(files[OE]) == O["guid"] and heard(x, 0.6, 1.9) == 400 and event_id(files[RE]) == R["stock"] == O["stock"]
              and names(files) == {"FMOD/PrivateIntegrationData/BankLookup", O["override"], R["repoint"], R["event"]}, sorted(names(files)))
        d, files = build("r2", {R["key"]: trk(600)}, False); x, st = play(d, R["guid"], 1, 2.0)
        check("%s alone: its song plays, the game's event is left alone" % R["stage"], event_id(files[RE]) == R["guid"] and heard(x, 0.6, 1.9) == 600
              and names(files) == {"FMOD/PrivateIntegrationData/BankLookup", R["repoint"], R["event"]}, sorted(names(files)))
        d, files = build("r3", {O["key"]: trk(400), R["key"]: trk(600)}, False); x, st = play(d, O["guid"], 1, 2.0); y, st = play(d, R["guid"], 1, 2.0)
        check("%s + %s: each plays its own song" % (O["stage"], R["stage"]), event_id(files[OE]) == O["guid"] and event_id(files[RE]) == R["guid"] and heard(x, 0.6, 1.9) == 400 and heard(y, 0.6, 1.9) == 600)
        a = files["Rivals2/Content/" + R["repoint"] + ".uasset"]; e = files["Rivals2/Content/" + R["event"] + ".uasset"]; new = "/Game/" + R["event"]; old = "/Game/" + R["shares"]
        check("%s: its stage definition names the new event and not the game's" % R["stage"], new.encode() + b"\0" in a and old.encode() not in a and new.encode() + b"\0" in e and old.encode() not in e)
    print("ALL OK" if not bad else "%d PROBLEM(S): %s" % (len(bad), bad))
finally: shutil.rmtree(TMP, ignore_errors=True)
