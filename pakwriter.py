"""Minimal Unreal .pak writer (format version 11, no compression, no encryption): enough for small mod paks, no Unreal tools needed.
   write_pak(out_path, {"Rivals2/Content/....uasset": bytes, ...})   (paths are relative to the mount point ../../../)"""
import struct, hashlib, os
MAGIC = 0x5A6F12E1; VERSION = 11; MOUNT = "../../../"
def _fstr(s): b = s.encode("ascii") + b"\0"; return struct.pack("<i", len(b)) + b
def _fnv64(path, seed):
    h = (0xcbf29ce484222325 + seed) & 0xffffffffffffffff
    for b in path.lower().encode("utf-16-le"): h = ((h ^ b) * 0x100000001b3) & 0xffffffffffffffff
    return h
def write_pak(out, files, seed=0x52325354):
    names = sorted(files); body = bytearray(); enc = bytearray(); enc_off = {}
    for n in names:
        d = files[n]; off = len(body)
        body += struct.pack("<QQQI", 0, len(d), len(d), 0) + hashlib.sha1(d).digest() + struct.pack("<BI", 0, 0) + d
        enc_off[n] = len(enc)
        assert off < 2**32 and len(d) < 2**32
        enc += struct.pack("<III", (1 << 29) | (1 << 30) | (1 << 31), off, len(d))      # sizes and offset fit 32 bits, no compression
    phi = struct.pack("<I", len(names)) + b"".join(struct.pack("<QI", _fnv64(n, seed), enc_off[n]) for n in names) + struct.pack("<I", 0)
    dirs = {"/": {}}
    for n in names:
        parts = n.split("/")
        for i in range(1, len(parts)): dirs.setdefault("/".join(parts[:i]) + "/", {})
        dirs["/".join(parts[:-1]) + "/"][parts[-1]] = enc_off[n]
    fdi = struct.pack("<I", len(dirs))
    for d in sorted(dirs):
        fdi += _fstr(d) + struct.pack("<I", len(dirs[d])) + b"".join(_fstr(f) + struct.pack("<I", o) for f, o in sorted(dirs[d].items()))
    head = _fstr(MOUNT) + struct.pack("<IQ", len(names), seed)
    index_len = len(head) + (4 + 8 + 8 + 20) * 2 + 4 + len(enc) + 4
    index_off = len(body); phi_off = index_off + index_len; fdi_off = phi_off + len(phi)
    index = head + struct.pack("<IQQ", 1, phi_off, len(phi)) + hashlib.sha1(phi).digest() + struct.pack("<IQQ", 1, fdi_off, len(fdi)) + hashlib.sha1(fdi).digest() \
        + struct.pack("<I", len(enc)) + bytes(enc) + struct.pack("<I", 0)
    assert len(index) == index_len
    footer = b"\0" * 16 + b"\0" + struct.pack("<IIQQ", MAGIC, VERSION, index_off, len(index)) + hashlib.sha1(index).digest() + b"\0" * 160
    tmp = out + ".tmp"
    with open(tmp, "wb") as f: f.write(body); f.write(index); f.write(phi); f.write(fdi); f.write(footer)
    os.replace(tmp, out)
    return len(names)
