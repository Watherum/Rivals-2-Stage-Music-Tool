"""Folders on YOUR machine that the developer scripts need (dev/, test/, research/, fmod_render.py). The tool itself needs none of this.
Copy local_paths.example.json to local_paths.json (not tracked by git) and fill in what you use, or set an environment
variable SMT_<NAME> (e.g. SMT_KIT). Without an entry, "game" is looked up in the Steam libraries."""
import json, os
H = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/") + "/"
ABOUT = {"kit": "the Rivals 2 mod kit folder (contains Engine and Project)",
         "game": "the Rivals 2 install folder (contains Rivals2)",
         "music_workshop": "the private workshop folder of the original stage music pack",
         "color_swap": "the Color Swap tool folder (contains portraits.py)",
         "fmod_studio": "the FMOD Studio folder (contains fmodstudiocl.exe); only dev/make_template.py needs it"}
def get(name, required=True):
    """folder with forward slashes and a trailing slash; None when not set and not required"""
    v = os.environ.get("SMT_" + name.upper())
    if not v:
        try: v = json.load(open(H + "local_paths.json")).get(name)
        except FileNotFoundError: v = None
    if not v and name == "game":
        import stage_music_tool; v = stage_music_tool.find_install()
    if not v:
        if required: raise SystemExit('Path "%s" is not set: %s.\nAdd it to local_paths.json (see local_paths.example.json) or set SMT_%s.' % (name, ABOUT[name], name.upper()))
        return None
    return v.replace("\\", "/").rstrip("/") + "/"
def fmod_bin():
    """folder of fmodL.dll / fmodstudioL.dll (the kit's FMOD plugin)"""
    return get("kit") + "Project/Plugins/FMODStudio/Binaries/Win64/"
def game_banks(): return get("game") + "Rivals2/Content/FMOD/Desktop/"
