"""Offline check of a bank with the real FMOD runtime (the kit's fmodstudioL.dll): loads Master + the given bank files,
plays one event by GUID into a WAV file (non-realtime) and logs the timeline position.
   python fmod_render.py <out.wav> <seconds> <event guid> <startMs|0> <bank> [<bank> ...]"""
import ctypes as C, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devpaths
BIN = devpaths.fmod_bin()
os.add_dll_directory(BIN)
core = C.CDLL(BIN + "fmodL.dll"); st = C.CDLL(BIN + "fmodstudioL.dll")
def ck(r, what):
    if r != 0: raise SystemExit("FMOD error %d in %s" % (r, what))
def render(out, seconds, guid, start_ms, banks, quiet=False):
    s = C.c_void_p(); ver = None
    for v in [0x00020300 + i for i in range(0, 40)] + [0x00020200 + i for i in range(0, 40)]:
        if st.FMOD_Studio_System_Create(C.byref(s), C.c_uint(v)) == 0: ver = v; break
    assert ver, "no matching header version"
    cs = C.c_void_p(); ck(st.FMOD_Studio_System_GetCoreSystem(s, C.byref(cs)), "core")
    ck(core.FMOD_System_SetOutput(cs, 5), "output")              # WAVWRITER_NRT
    ck(core.FMOD_System_SetSoftwareFormat(cs, 48000, 3, 0), "format")   # stereo
    ck(st.FMOD_Studio_System_Initialize(s, 64, 0x8, 0, C.c_char_p(out.encode())), "init")   # SYNCHRONOUS_UPDATE
    hs = []
    for b in banks:
        h = C.c_void_p(); ck(st.FMOD_Studio_System_LoadBankFile(s, b.encode(), 0, C.byref(h)), "load " + b); hs.append(h)
    g = (C.c_ubyte * 16)(); ck(st.FMOD_Studio_ParseID(guid.encode(), g), "parse id")
    d = C.c_void_p(); ck(st.FMOD_Studio_System_GetEventByID(s, g, C.byref(d)), "event")
    ln = C.c_int(); ck(st.FMOD_Studio_EventDescription_GetLength(d, C.byref(ln)), "length")
    ck(st.FMOD_Studio_EventDescription_LoadSampleData(d), "sample data"); ck(st.FMOD_Studio_System_FlushSampleLoading(s), "flush")
    i = C.c_void_p(); ck(st.FMOD_Studio_EventDescription_CreateInstance(d, C.byref(i)), "instance")
    if start_ms: ck(st.FMOD_Studio_EventInstance_SetTimelinePosition(i, int(start_ms)), "setpos")
    ck(st.FMOD_Studio_EventInstance_Start(i), "start")
    pos = []; p = C.c_int()
    for n in range(int(seconds * 48000 / 512)):
        ck(st.FMOD_Studio_System_Update(s), "update"); st.FMOD_Studio_EventInstance_GetTimelinePosition(i, C.byref(p)); pos.append(p.value)
    ck(st.FMOD_Studio_System_Release(s), "release")
    if not quiet: print("fmod %x event length %d ms; rendered %d blocks" % (ver, ln.value, len(pos)))
    return ln.value, pos
def starts(out, guid, banks, times, seconds=1.0, sets=()):
    """one FMOD session in which the event is started `times` times in a row, each start playing for `seconds` and then stopped,
    all into one WAV file. sets = [(start number, seconds into that start, parameter name, value)] sets event parameters on the way.
    -> the exact length of one start in seconds. Used to see which song a stage picks and what the menu parameter does"""
    s = C.c_void_p()
    assert any(st.FMOD_Studio_System_Create(C.byref(s), C.c_uint(v)) == 0 for v in [0x00020300 + i for i in range(0, 40)] + [0x00020200 + i for i in range(0, 40)]), "no matching header version"
    cs = C.c_void_p(); ck(st.FMOD_Studio_System_GetCoreSystem(s, C.byref(cs)), "core")
    ck(core.FMOD_System_SetOutput(cs, 5), "output"); ck(core.FMOD_System_SetSoftwareFormat(cs, 48000, 3, 0), "format")
    ck(st.FMOD_Studio_System_Initialize(s, 64, 0x8, 0, C.c_char_p(out.encode())), "init")
    for b in banks:
        h = C.c_void_p(); ck(st.FMOD_Studio_System_LoadBankFile(s, b.encode(), 0, C.byref(h)), "load " + b)
    g = (C.c_ubyte * 16)(); ck(st.FMOD_Studio_ParseID(guid.encode(), g), "parse id")
    d = C.c_void_p(); ck(st.FMOD_Studio_System_GetEventByID(s, g, C.byref(d)), "event")
    ck(st.FMOD_Studio_EventDescription_LoadSampleData(d), "sample data"); ck(st.FMOD_Studio_System_FlushSampleLoading(s), "flush")
    blocks = int(seconds * 48000 / 512)
    for k in range(times):
        i = C.c_void_p(); ck(st.FMOD_Studio_EventDescription_CreateInstance(d, C.byref(i)), "instance"); ck(st.FMOD_Studio_EventInstance_Start(i), "start")
        todo = sorted(x[1:] for x in sets if x[0] == k)
        for n in range(blocks):
            while todo and todo[0][0] <= n * 512 / 48000:
                _, name, v = todo.pop(0); ck(st.FMOD_Studio_EventInstance_SetParameterByName(i, name.encode(), C.c_float(v), 0), "set " + name)
            ck(st.FMOD_Studio_System_Update(s), "update")
        st.FMOD_Studio_EventInstance_Stop(i, 1); st.FMOD_Studio_EventInstance_Release(i); ck(st.FMOD_Studio_System_Update(s), "update")
    ck(st.FMOD_Studio_System_Release(s), "release")
    return (blocks + 1) * 512 / 48000
if __name__ == "__main__":
    ln, pos = render(sys.argv[1], float(sys.argv[2]), sys.argv[3], int(sys.argv[4]), sys.argv[5:])
    jumps = [(n, pos[n - 1], pos[n]) for n in range(1, len(pos)) if pos[n] < pos[n - 1]]
    print("timeline jumps back (block, from ms, to ms):", jumps[:5])
