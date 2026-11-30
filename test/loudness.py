"""Loudness of the game's own stage music against a mod music bank, both played by the real FMOD runtime through the GAME's
Master bank (so event volume, bus volumes and the master chain all count). 90 s of every event from its start, integrated LUFS.
   python loudness.py [<mod bank dir>]   (default: the game's installed StageMod_Music)"""
import ctypes as C, sys, os, subprocess, re, json
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/")
sys.path.insert(0, H)
import devpaths
G = devpaths.game_banks(); BIN = devpaths.fmod_bin()
os.add_dll_directory(BIN); core = C.CDLL(BIN + "fmodL.dll"); st = C.CDLL(BIN + "fmodstudioL.dll")
D = (sys.argv[1].rstrip("/") + "/") if len(sys.argv) > 1 else G
BANKS = [G + "Master.bank", G + "Master.assets.bank", G + "Master.strings.bank", G + "Music.bank", G + "Music.assets.bank", D + "StageMod_Music.bank", D + "StageMod_Music.assets.bank"]
SEC = 90; out = H + "/test/_l.wav"
def ck(r, w):
    if r: raise RuntimeError("FMOD error %d in %s" % (r, w))
def system(path):
    s = C.c_void_p()
    for v in [0x00020300 + i for i in range(40)] + [0x00020200 + i for i in range(40)]:
        if st.FMOD_Studio_System_Create(C.byref(s), C.c_uint(v)) == 0: break
    cs = C.c_void_p(); ck(st.FMOD_Studio_System_GetCoreSystem(s, C.byref(cs)), "core")
    ck(core.FMOD_System_SetOutput(cs, 5), "output"); ck(core.FMOD_System_SetSoftwareFormat(cs, 48000, 3, 0), "format")
    ck(st.FMOD_Studio_System_Initialize(s, 64, 0x8, 0, C.c_char_p(path.encode())), "init")
    hs = []
    for b in BANKS:
        h = C.c_void_p(); ck(st.FMOD_Studio_System_LoadBankFile(s, b.encode(), 0, C.byref(h)), "load " + b); hs.append(h)
    return s, hs
def events(s, h):
    n = C.c_int(); ck(st.FMOD_Studio_Bank_GetEventCount(h, C.byref(n)), "count"); a = (C.c_void_p * n.value)()
    ck(st.FMOD_Studio_Bank_GetEventList(h, a, n.value, C.byref(n)), "list"); r = []
    for d in a:
        buf = C.create_string_buffer(512); k = C.c_int(); g = (C.c_ubyte * 16)(); st.FMOD_Studio_EventDescription_GetID(C.c_void_p(d), g)
        p = buf.value.decode() if st.FMOD_Studio_EventDescription_GetPath(C.c_void_p(d), buf, 512, C.byref(k)) == 0 else ""
        r.append((p, bytes(g)))
    return r
def lufs(path):
    e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    t = e[e.rfind("Summary:"):]
    return float(re.search(r"I:\s*(-?[\d.]+) LUFS", t).group(1)), float(re.search(r"Peak:\s*(-?[\d.]+|-inf) dBFS", t).group(1))
s, hs = system(H + "/test/_l0.wav"); stock = events(s, hs[3]); mod = events(s, hs[5]); st.FMOD_Studio_System_Release(s)
names = {v["guid"].strip("{}").lower(): v["stage"] for v in json.load(open(H + "/slots.json"))}
import uuid
res = []
for kind, lst in (("stock", stock), ("mod", mod)):
    for p, g in sorted(lst):
        if kind == "stock" and "/Stage_Music/" not in p and "stage" not in p.lower(): continue
        s, hs = system(out)
        try:
            d = C.c_void_p(); ck(st.FMOD_Studio_System_GetEventByID(s, (C.c_ubyte * 16)(*g), C.byref(d)), "event")
            ln = C.c_int(); st.FMOD_Studio_EventDescription_GetLength(d, C.byref(ln))
            ck(st.FMOD_Studio_EventDescription_LoadSampleData(d), "sd"); ck(st.FMOD_Studio_System_FlushSampleLoading(s), "flush")
            i = C.c_void_p(); ck(st.FMOD_Studio_EventDescription_CreateInstance(d, C.byref(i)), "inst"); ck(st.FMOD_Studio_EventInstance_Start(i), "start")
            for n in range(SEC * 48000 // 512): ck(st.FMOD_Studio_System_Update(s), "update")
        finally: st.FMOD_Studio_System_Release(s)
        l, pk = lufs(out); nm = p.split("/")[-1] or names.get(str(uuid.UUID(bytes_le=g)), str(uuid.UUID(bytes_le=g)))
        res.append((kind, nm, ln.value / 1000, l, pk)); print("%-6s %-34s len %6.1fs  %6.1f LUFS  peak %5.1f dBFS" % res[-1], flush=True)
json.dump(res, open(H + "/test/loudness.json", "w"), indent=1)
for k in ("stock", "mod"):
    v = sorted(r[3] for r in res if r[0] == k and r[3] > -60)
    if v: print("%-6s %d events: quietest %.1f, median %.1f, loudest %.1f LUFS" % (k, len(v), v[0], v[len(v) // 2], v[-1]))
