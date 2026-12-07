"""Writes a stage-music FMOD bank pair WITHOUT FMOD Studio: takes the template pair in template/ (built once from template_src/ with FMOD Studio:
one fixed event per stage, GUIDs unchanged) and, for every song event, swaps in new audio (48 kHz stereo, written by this file as an
FSB5 block: PCM16, or Vorbis encoded by ffmpeg when compress=True) and patches the track length, loop region and event volume inside the .bank metadata.
A stage's own event holds no audio: it plays one of its song events, and the chance of each song is patched too.

Layout facts (found 2026-11-29 by comparing the template with its manifest; times are in 1/48000 s):
  .bank   EVTB = event guid, .., timeline guid @32, .., master-bus guid @64
          TLNB = timeline guid, .., sound length @42, .., loop start @68, .., loop length @78
          TRNB = .., loop-region guid @16, loop end @32 and @36
          MBSB = master-bus guid; the 'BUS ' chunk after it has the volume in dB as a float @14
          WAIB = instrument guid + wave guid; INST = timeline guid first
          EVIB = instrument guid + guid of the event it plays @16; PLST = a stage's song list, each entry instrument guid + chance in percent (float)
  .assets.bank  WAVS/'WAV ' = wave guid + .. + FSB sample index (u16 @22); SNDH = 03000800, FSB offset, FSB size; 'SND ' = FSB5
"""
import struct, uuid, subprocess, os, binascii, array, hashlib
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
def build(tpl_bank, tpl_assets, out_bank, out_assets, tracks, compress=False, progress=None, weights=None, refs=None, pool_weights=None):
    """tracks = {song event guid string: dict(pcm=bytes, frames=int, loop_start=frame or None, volume_db=float)}, or a function that
    returns that dict: it is called when the song's turn comes, so only one song's audio is in memory at a time. Every template event
    that holds a sound needs one. The other events (a stage's event, which plays one of its songs at random, and the menu event that
    plays the main menu or the character select music) hold no audio and are only touched through:
      weights = {song event guid: chance in percent that its stage picks it} (songs left out keep the template's equal chances)
      pool_weights = the same for the pool: the one long song list that holds the songs of all the stages (weights is for every other list)
      refs    = {event guid: event guid}: every instrument that plays the first event plays the second one instead
    progress(event guid string) is called before each track is compressed (compress=True only)"""
    b = bytearray(open(tpl_bank, 'rb').read()); a = open(tpl_assets, 'rb').read()
    gid = lambda s: uuid.UUID(s).bytes_le
    tl2wav = {}
    for o, s in chunks(b, b'WAIB'):
        io = b.find(b'INST', o); tl2wav[bytes(b[io + 8:io + 24])] = bytes(b[o + 16:o + 32])
    meta = a[:a.find(b'SND ')]          # never search the audio data for chunk names
    wavidx = {meta[o:o + 16]: struct.unpack_from('<H', meta, o + 22)[0] for o, s in chunks(meta, b'WAV ') if s == 30}
    tln = {bytes(b[o:o + 16]): o for o, s in chunks(b, b'TLNB')}
    trn = {bytes(b[o + 16:o + 32]): o for o, s in chunks(b, b'TRNB')}
    mbs = {bytes(b[o:o + 16]): o + s + (s & 1) for o, s in chunks(b, b'MBSB')}
    order = [None] * len(wavidx)        # FSB sample index -> (event guid string, EVTB offset)
    for o, s in chunks(b, b'EVTB'):
        tl = bytes(b[o + 32:o + 48])
        if tl in tl2wav: order[wavidx[tl2wav[tl]]] = ("{%s}" % uuid.UUID(bytes_le=bytes(b[o:o + 16])), o)       # the others: events without a sound of their own
    assert all(order)
    so = a.find(b'SND '); fo = a.find(b'FSB5', so); assert fo % 32 == 0
    ver, ns, shs, nts, ds, mode = struct.unpack_from('<6I', a, fo + 4); assert ns == len(order)
    names = a[fo + 60 + shs:fo + 60 + shs + nts].rstrip(b'\0') + b'\0'          # only the header + name table of the template FSB are used
    hdr = b''; size = 0; done = {}; part = out_assets + ".part"
    with open(part, 'wb') as df:          # the audio goes to disk song by song
        for g, o in order:
            t = tracks[g]; t = t() if callable(t) else t; n = t["frames"]; ls = t.get("loop_start") or 0; pcm = t["pcm"][:n * 4]
            assert 0 <= ls < n and len(pcm) == n * 4
            to = tln[bytes(b[o + 32:o + 48])]
            struct.pack_into('<I', b, to + 42, n); struct.pack_into('<I', b, to + 68, ls); struct.pack_into('<I', b, to + 78, n - ls)
            ro = trn[bytes(b[to + 52:to + 68])]; struct.pack_into('<II', b, ro + 32, n, n)
            mo = mbs[bytes(b[o + 64:o + 80])]; assert b[mo:mo + 4] == b'BUS '
            struct.pack_into('<f', b, mo + 8 + 14, float(t.get("volume_db", 0.0)))
            assert size % 32 == 0
            v = (9 << 1) | (1 << 5) | ((size // 32) << 7) | (n << 34)           # 48000 Hz, 2 channels, where its data starts, its length
            if compress:
                k = hashlib.blake2b(pcm, digest_size=16).digest()                # the same audio on several stages (and the silent filler) is encoded once
                if k not in done:
                    if progress: progress(g)
                    done[k] = vorbis_sample(pcm, n)
                d, cks = done[k]; hdr += struct.pack('<Q', v | 1)
                for i, (ty, c) in enumerate(cks): hdr += struct.pack('<I', (i < len(cks) - 1) | (len(c) << 1) | (ty << 25)) + c
            else: d = pcm; hdr += struct.pack('<Q', v)
            df.write(d); df.write(b'\0' * (-len(d) % 32)); size += len(d) + (-len(d) % 32)
            del t, pcm, d
    # EVIB = an instrument that plays another event: instrument guid, event guid @16.  PLST = the songs a stage picks from:
    # count * 2 + 1 as u16 @8, entry size (20) as u16 @10, then per entry the instrument guid and its chance in percent (float)
    evib = {bytes(b[o:o + 16]): o for o, s in chunks(b, b'EVIB')}
    lists = list(chunks(b, b'PLST')); longest = max((s for o, s in lists), default=0)
    for which, given in ((False, weights), (True, pool_weights)):
        if not given: continue
        w = {gid(k): float(v) for k, v in given.items()}; hit = set()
        for o, s in lists:
            if (s == longest) != which: continue
            n, esz = struct.unpack_from('<HH', b, o + 8); assert n & 1 and esz == 20 and s == 12 + (n >> 1) * 20, "unexpected song list layout"
            for e in range(o + 12, o + s, 20):
                ev = bytes(b[evib[bytes(b[e:e + 16])] + 16:][:16])
                if ev in w: struct.pack_into('<f', b, e + 16, w[ev]); hit.add(ev)
        assert hit == set(w), "a song is in no song list"
    for old, new in (refs or {}).items():
        hit = [o for o in evib.values() if bytes(b[o + 16:o + 32]) == gid(old)]; assert hit, "no instrument plays %s" % old
        for o in hit: b[o + 16:o + 32] = gid(new)
    names += b'\0' * (-(60 + len(hdr) + len(names)) % 32)
    head = a[:fo] + b'FSB5' + struct.pack('<6I', ver, ns, len(hdr), len(names), size, 15 if compress else 2) + a[fo + 28:fo + 36] + b'\0' * 24 + hdr + names   # mode 15 = Vorbis, 2 = PCM16
    head = bytearray(head); total = len(head) + size
    struct.pack_into('<I', head, so + 4, total - so - 8); struct.pack_into('<I', head, 4, total - 8)
    ho = head.find(b'SNDH'); assert struct.unpack_from('<I', head, ho + 12)[0] == fo
    struct.pack_into('<I', head, ho + 16, total - fo)
    with open(out_assets + ".tmp", 'wb') as f, open(part, 'rb') as df:
        f.write(head)
        while True:
            blk = df.read(1 << 22)
            if not blk: break
            f.write(blk)
    os.remove(part); os.replace(out_assets + ".tmp", out_assets)
    with open(out_bank + ".tmp", 'wb') as f: f.write(b)
    os.replace(out_bank + ".tmp", out_bank)
    return len(b), total
