"""Writes a stage-music FMOD bank pair WITHOUT FMOD Studio: takes the template pair in template/ (built once from template_src/ with FMOD Studio:
one fixed event per stage, GUIDs unchanged) and, for every event, swaps in new audio (48 kHz stereo, written by this file as an
FSB5 block: PCM16, or Vorbis encoded by ffmpeg when compress=True) and patches the track length, loop region and event volume inside the .bank metadata.

Layout facts (found 2026-11-29 by comparing the template with its manifest; times are in 1/48000 s):
  .bank   EVTB = event guid, .., timeline guid @32, .., master-bus guid @64
          TLNB = timeline guid, .., sound length @42, .., loop start @68, .., loop length @78
          TRNB = .., loop-region guid @16, loop end @32 and @36
          MBSB = master-bus guid; the 'BUS ' chunk after it has the volume in dB as a float @14
          WAIB = instrument guid + wave guid; INST = timeline guid first
  .assets.bank  WAVS/'WAV ' = wave guid + .. + FSB sample index (u16 @22); SNDH = 03000800, FSB offset, FSB size; 'SND ' = FSB5
"""
import struct, uuid, subprocess, os, binascii, array
TICK = 48000
NOWIN = dict(creationflags=0x08000000) if os.name == "nt" else {}
FFMPEG = "ffmpeg"      # the tool sets this to the ffmpeg it found (packed into the exe, or on PATH)
def chunks(d, tag):
    o = 0
    while True:
        o = d.find(tag, o)
        if o < 0: return
        sz = struct.unpack_from('<I', d, o + 4)[0]
        yield o + 8, sz
        o += 4
def read_pcm(path):
    """any audio file -> (48 kHz stereo s16le bytes, frames) through ffmpeg"""
    r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", path, "-ac", "2", "-ar", str(TICK), "-f", "s16le", "-"], capture_output=True, stdin=subprocess.DEVNULL, **NOWIN)
    if r.returncode: raise RuntimeError(r.stderr.decode(errors="replace"))
    return r.stdout, len(r.stdout) // 4
def fsb5_pcm16(template_fsb, samples):
    """samples = list of (pcm bytes, frames) in the template's sample order; keeps the template's name table"""
    ver, ns, shs, nts, ds, mode = struct.unpack_from('<6I', template_fsb, 4)
    assert ns == len(samples)
    names = template_fsb[60 + shs:60 + shs + nts]
    hdr = b''; data = bytearray()
    for pcm, n in samples:
        assert len(data) % 32 == 0
        v = (9 << 1) | (1 << 5) | ((len(data) // 32) << 7) | (n << 34)     # 48000 Hz, 2 channels, no extra chunks
        hdr += struct.pack('<Q', v); data += pcm; data += b'\0' * (-len(data) % 32)
    names += b'\0' * (-(60 + len(hdr) + len(names)) % 32)
    head = b'FSB5' + struct.pack('<6I', ver, ns, len(hdr), len(names), len(data), 2) + template_fsb[28:36] + b'\0' * 24   # mode 2 = PCM16
    return head + hdr + names + bytes(data)
VORBIS_Q = "4.444444"; VORBIS_CRC = 0xf2781a42
# FMOD stores Vorbis without its setup header and finds the codebook by the header's crc32. Stock libvorbis at quality 0.4444
# (= FMOD Studio "50%"), 48 kHz stereo, gives exactly the header of the template bank (crc above), so ffmpeg's output can be used as is.
def _ogg_packets(d):
    o = 0; pk = []; cur = b''
    while o < len(d):
        if d[o:o + 4] != b'OggS': raise RuntimeError("bad Ogg data from ffmpeg")
        n = d[o + 26]; lac = d[o + 27:o + 27 + n]; o += 27 + n
        for l in lac:
            cur += d[o:o + l]; o += l
            if l < 255: pk.append(cur); cur = b''
    return pk
def _mode_flags(setup):
    """block flag of each Vorbis mode, read backwards from the end of the setup header (the mode list is its last element)"""
    bits = int.from_bytes(setup, 'little'); pos = len(setup) * 8 - 1
    get = lambda p, c: (bits >> p) & ((1 << c) - 1)
    while not get(pos, 1): pos -= 1
    flags = []; best = None
    while pos >= 41 and get(pos - 40, 32) == 0:
        pos -= 41; flags.insert(0, get(pos, 1))
        if get(pos - 6, 6) == len(flags) - 1: best = list(flags)
    return best
def vorbis_sample(pcm, frames):
    """-> (sample data = u16 length + packet, repeated; extra header chunks) for one 48 kHz stereo track"""
    r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(TICK), "-ac", "2", "-i", "-", "-c:a", "libvorbis", "-q:a", VORBIS_Q,
                        "-map_metadata", "-1", "-bitexact", "-f", "ogg", "-"], input=pcm[:frames * 4], capture_output=True, **NOWIN)
    if r.returncode or not r.stdout: raise RuntimeError("Vorbis encoding failed (this ffmpeg may lack libvorbis): " + r.stderr.decode(errors="replace")[-300:])
    pk = _ogg_packets(r.stdout); ident, setup, audio = pk[0], pk[2], pk[3:]
    crc = binascii.crc32(setup)
    if crc != VORBIS_CRC: raise RuntimeError("this ffmpeg's Vorbis encoder gives a codebook FMOD does not know (crc %08x); use the uncompressed option" % crc)
    fl = _mode_flags(setup); mb = (len(fl) - 1).bit_length(); short, long_ = 1 << (ident[28] & 15), 1 << (ident[28] >> 4)
    data = bytearray(); seek = []; tot = 0; prev = None; nxt = TICK; last = None
    for p in audio:
        bs = long_ if fl[(p[0] >> 1) & ((1 << mb) - 1)] else short
        if prev: tot += (prev + bs) // 4
        prev = bs
        # seek table, as fsbank writes it: about one entry per second = (position reached after this packet, byte offset of this packet)
        if tot > nxt and last and last[0] > 0:
            seek += last; nxt = (tot // TICK + 1) * TICK
        last = (tot, len(data))
        if len(p) > 0xffff: raise RuntimeError("Vorbis packet too large")
        data += struct.pack('<H', len(p)) + p
    if tot < frames: raise RuntimeError("Vorbis stream shorter than the track")
    a = array.array('h'); a.frombytes(pcm[:frames * 4]); peak = max(max(a), -min(a)) / 32768.0 if frames else 0.0
    vd = struct.pack('<II', crc, len(seek) * 4) + struct.pack('<%dI' % len(seek), *seek)
    return bytes(data), [(11, vd), (13, struct.pack('<f', min(peak, 1.0)))]
def fsb5_vorbis(template_fsb, samples, progress=None):
    ver, ns, shs, nts, ds, mode = struct.unpack_from('<6I', template_fsb, 4)
    assert ns == len(samples)
    names = template_fsb[60 + shs:60 + shs + nts]
    hdr = b''; data = bytearray()
    for i, (pcm, n) in enumerate(samples):
        if progress: progress(i)
        d, cks = vorbis_sample(pcm, n)
        hdr += struct.pack('<Q', 1 | (9 << 1) | (1 << 5) | ((len(data) // 32) << 7) | (n << 34))
        for i, (ty, c) in enumerate(cks): hdr += struct.pack('<I', (i < len(cks) - 1) | (len(c) << 1) | (ty << 25)) + c
        data += d; data += b'\0' * (-len(data) % 32)
    names = names.rstrip(b'\0') + b'\0'; names += b'\0' * (-(60 + len(hdr) + len(names)) % 32)
    head = b'FSB5' + struct.pack('<6I', ver, ns, len(hdr), len(names), len(data), 15) + template_fsb[28:36] + b'\0' * 24   # mode 15 = Vorbis
    return head + hdr + names + bytes(data)
def build(tpl_bank, tpl_assets, out_bank, out_assets, tracks, compress=False, progress=None):
    """tracks = {event guid string: dict(pcm=bytes, frames=int, loop_start=frame or None, volume_db=float)}; every template event needs one.
    progress(event guid string) is called before each track is compressed (compress=True only)"""
    b = bytearray(open(tpl_bank, 'rb').read()); a = open(tpl_assets, 'rb').read()
    inst2wav = {bytes(b[o:o + 16]): bytes(b[o + 16:o + 32]) for o, s in chunks(b, b'WAIB')}
    tl2wav = {}
    for o, s in chunks(b, b'WAIB'):
        io = b.find(b'INST', o); tl2wav[bytes(b[io + 8:io + 24])] = bytes(b[o + 16:o + 32])
    meta = a[:a.find(b'SND ')]          # never search the audio data for chunk names
    wavidx = {meta[o:o + 16]: struct.unpack_from('<H', meta, o + 22)[0] for o, s in chunks(meta, b'WAV ') if s == 30}
    tln = {bytes(b[o:o + 16]): o for o, s in chunks(b, b'TLNB')}
    trn = {bytes(b[o + 16:o + 32]): o for o, s in chunks(b, b'TRNB')}
    mbs = {bytes(b[o:o + 16]): o + s + (s & 1) for o, s in chunks(b, b'MBSB')}
    samples = [None] * len(wavidx); guids = [None] * len(wavidx); seen = 0
    for o, s in chunks(b, b'EVTB'):
        g = str(uuid.UUID(bytes_le=bytes(b[o:o + 16]))); t = tracks["{%s}" % g]; n = t["frames"]; ls = t.get("loop_start")
        tl = bytes(b[o + 32:o + 48]); to = tln[tl]
        struct.pack_into('<I', b, to + 42, n)
        if ls is None: ls = 0
        assert 0 <= ls < n
        struct.pack_into('<I', b, to + 68, ls); struct.pack_into('<I', b, to + 78, n - ls)
        ro = trn[bytes(b[to + 52:to + 68])]; struct.pack_into('<II', b, ro + 32, n, n)
        mo = mbs[bytes(b[o + 64:o + 80])]; assert b[mo:mo + 4] == b'BUS '
        struct.pack_into('<f', b, mo + 8 + 14, float(t.get("volume_db", 0.0)))
        samples[wavidx[tl2wav[tl]]] = (t["pcm"], n); guids[wavidx[tl2wav[tl]]] = "{%s}" % g; seen += 1
    assert seen == len(samples) and all(samples)
    so = a.find(b'SND '); fo = a.find(b'FSB5', so); assert fo % 32 == 0
    fsb = fsb5_vorbis(a[fo:], samples, (lambda i: progress(guids[i])) if progress else None) if compress else fsb5_pcm16(a[fo:], samples)        # only the header + name table of the template FSB are read
    a2 = bytearray(a[:fo] + fsb)
    struct.pack_into('<I', a2, so + 4, len(a2) - so - 8); struct.pack_into('<I', a2, 4, len(a2) - 8)
    ho = a2.find(b'SNDH'); assert struct.unpack_from('<I', a2, ho + 12)[0] == fo
    struct.pack_into('<I', a2, ho + 16, len(fsb))
    open(out_bank, 'wb').write(b); open(out_assets, 'wb').write(a2)
    return len(b), len(a2)
