"""Checks a bank built by the tool with the real FMOD runtime (no game needed): for every song of every stage in settings.json,
renders the song's event across its loop point and compares with what the source audio should give (tail of the track, then the audio
from the loop start), sample by sample.
   python verify.py <build dir> [--lossy] [--only-ready] [--preset <name>]
--lossy = compressed bank: signal-to-error ratio before and after the loop jump instead of an exact compare."""
import json, sys, os, subprocess, numpy as np, wave
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/"); sys.path.insert(0, H)
import stage_music_tool as T
M = H + "/template_src/FMODCustomBanks/Desktop/Master.bank"
d = sys.argv[1]; lossy = "--lossy" in sys.argv; S = T.load_settings(); bad = 0
if "--preset" in sys.argv: S["tracks"] = T.load_preset(sys.argv[sys.argv.index("--preset") + 1])      # the bank was built from this preset, not from settings.json
for s, i, t in [(s, i, t) for s in T.chosen(S) for i, t in enumerate(S["tracks"][s["key"]])]:      # every song of every stage, through its own song event
    if "--only-ready" in sys.argv and s["key"] not in T.READY: continue
    name = T.song_title(s, i, len(S["tracks"][s["key"]])); pcm, n, ls = T.track_frames(T.decode(t["file"]), t)
    src = np.frombuffer(pcm, "<i2").reshape(-1, 2).astype(np.float64); gain = 10 ** (t["volume_db"] / 20)
    start = max(0, n - 3 * 48000); out = H + "/test/_v.wav"
    r = subprocess.run([sys.executable, H + "/fmod_render.py", out, "6", s["songs"][i], str(round(start / 48)), M, d + "/StageMod_Music.bank", d + "/StageMod_Music.assets.bank"], capture_output=True, text=True)
    if r.returncode: print(name, "FMOD FAILED", (r.stdout + r.stderr)[-200:]); bad += 1; continue
    w = wave.open(out); got = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).astype(np.float64); w.close()
    exp = np.concatenate([src[start:], src[ls:ls + 4 * 48000]]) * gain; seam = n - start
    # the renderer starts a few blocks late and the start position is rounded: find the shift by cross-correlation
    N = 1 << 18; x = got[:, 0]; y = exp[:, 0]
    cc = np.fft.irfft(np.fft.rfft(x[:N], N) * np.conj(np.fft.rfft(y[:N], N))); sh = int(np.argmax(cc)); sh = sh - N if sh > N // 2 else sh
    if lossy:
        def snr(lo, hi): a = got[lo + sh:hi + sh, 0]; b = exp[lo:hi, 0]; return 10 * np.log10((b @ b + 1) / ((a - b) @ (a - b) + 1))
        s1, s2 = snr(seam - 48000, seam - 200), snr(seam + 200, seam + 48000); ok = min(s1, s2) > 8; res = "signal/error dB before the jump %.1f, after %.1f" % (s1, s2)
    else:
        # FMOD ramps the first 64 samples after a loop jump (its normal declick), and the kit's master limiter touches near-full-scale peaks: both excluded
        e = np.abs(got[sh:sh + seam + 96000] - exp[:seam + 96000]); e[np.abs(exp[:seam + 96000]) > 20000] = 0; e[seam:seam + 64] = 0
        err = e[4800:].max(); ok = err <= 2; res = "max error %.1f of 32768" % err
    bad += not ok
    print("%-26s %-40s len %6.2fs loop %6.2fs  %s  %s" % (name, os.path.basename(t["file"])[:40], n / 48000, ls / 48000, res, "OK" if ok else "MISMATCH"))
print("ALL OK" if not bad else "%d PROBLEM(S)" % bad)
