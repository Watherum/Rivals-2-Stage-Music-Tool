"""Packs the Stage Music Tool into one exe for other users:  dist/Rivals 2 Stage Music Tool.exe
   python build_exe.py               exe with ffmpeg inside (nothing else to install)
   python build_exe.py --no-ffmpeg   small exe; the user needs ffmpeg.exe next to it or installed
Inside the exe: the program, slots.json, template/ (empty music bank) and core/ (cooked game files). NOT inside: settings.json,
so a fresh install has no music chosen and no game folder set. The exe keeps its settings in %APPDATA%/Rivals 2 Stage Music Tool."""
import os, sys, shutil, subprocess, json
H = os.path.dirname(os.path.abspath(__file__)); NAME = "Rivals 2 Stage Music Tool"
WORK = os.path.join(H, "build_exe_work"); DIST = os.path.join(H, "dist")
os.chdir(H)

# only these go in; anything with audio or personal paths stays out
DATA = ["slots.json", "template", "core"]
AUDIO = (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus", ".fsb")
size = 0
for d in DATA:
    for r, _, fs in (os.walk(d) if os.path.isdir(d) else [(".", [], [d])]):
        for f in fs:
            assert not f.lower().endswith(AUDIO) and f != "settings.json", "must not be shipped: " + os.path.join(r, f)
            size += os.path.getsize(os.path.join(r, f))
assert size < 5e6, "template/ + core/ are %.1f MB: the template bank should hold no music" % (size / 1e6)
assert len(json.load(open("core/ready.json"))) == len(json.load(open("slots.json"))), "core/ does not cover every stage; run dev/cook_core.py first"

try: import PyInstaller
except ImportError: subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])

shutil.rmtree(WORK, ignore_errors=True); os.makedirs(WORK)
args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed", "--noupx", "--name", NAME,
        "--distpath", DIST, "--workpath", os.path.join(WORK, "work"), "--specpath", WORK,
        "--hidden-import", "bankpatch", "--hidden-import", "pakwriter", "--paths", H]
for d in DATA: args += ["--add-data", os.path.join(H, d) + os.pathsep + ("." if os.path.isfile(d) else d)]
if "--no-ffmpeg" not in sys.argv:
    ff = shutil.which("ffmpeg"); assert ff, "ffmpeg is not on PATH (or use --no-ffmpeg)"
    ff = os.path.realpath(ff)                                   # the PATH entry can be a link
    enc = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    assert "libvorbis" in enc, "this ffmpeg has no libvorbis: the compress option would not work"
    shutil.copyfile(ff, os.path.join(WORK, "ffmpeg.exe")); args += ["--add-binary", os.path.join(WORK, "ffmpeg.exe") + os.pathsep + "."]
    lic = subprocess.run([ff, "-L"], capture_output=True, text=True).stdout
    os.makedirs(DIST, exist_ok=True)
    open(os.path.join(DIST, "ffmpeg notice.txt"), "w").write("This program contains FFmpeg (https://ffmpeg.org), used unchanged to read and compress audio.\n"
        "Build: " + subprocess.run([ff, "-version"], capture_output=True, text=True).stdout.splitlines()[0] + "\n\n" + lic)
subprocess.check_call(args + [os.path.join(H, "stage_music_tool.py")])
exe = os.path.join(DIST, NAME + ".exe")
print("\nDONE  %s  (%.0f MB)" % (exe, os.path.getsize(exe) / 1e6))
