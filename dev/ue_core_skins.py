"""Kit side of cook_core.py (pythonscript commandlet): for every stage in slots.json
   event asset /Game/StageMusic/mus_stage_<key> (GUID of the template bank's event), StageSkin bgm_data.music -> it, + blueprint variable
   ModMusicKeepLoaded (hard reference, so the event asset is loaded with the skin). cook_core.py backs the skins up first and restores them."""
import unreal, traceback, uuid, json, os
H = os.environ["SMT_TOOL_DIR"]      # the tool folder, set by cook_core.py
L = []
def p(*a):
    L.append(" ".join(str(x) for x in a)); open(H + "dev/out/ue_core_skins.txt", "w").write("\n".join(L))
EAL = unreal.EditorAssetLibrary; BEL = unreal.BlueprintEditorLibrary
try:
    slots = [s for s in json.load(open(H + "slots.json")) if "skin" in s]; FIX = json.load(open(H + "dev/renderer_fix.json")); made = []
    for s in slots:
        try:
            dst = "/Game/StageMusic/mus_stage_" + s["key"]
            if not EAL.does_asset_exist(dst): EAL.duplicate_asset("/Game/FMOD/Events/Music/Stage_Music/mus_stage_dojo", dst)
            ev = unreal.load_asset(dst); h = uuid.UUID(s["guid"]).hex.upper()
            g = unreal.GuidLibrary.parse_string_to_guid(h); g = g[0] if isinstance(g, tuple) else g
            ev.set_editor_property("asset_guid", g); ok1 = EAL.save_loaded_asset(ev, False)
            bp = unreal.load_asset("/Game/Maps/GameplayLevels/" + s["skin"])
            cdo = unreal.get_default_object(bp.generated_class()); old = cdo.get_editor_property("bgm_data").get_editor_property("music")
            add = BEL.add_member_variable(bp, "ModMusicKeepLoaded", BEL.get_object_reference_type(unreal.FMODEvent.static_class())); BEL.compile_blueprint(bp)
            cdo = unreal.get_default_object(bp.generated_class())
            b = cdo.get_editor_property("bgm_data"); b.set_editor_property("music", ev); cdo.set_editor_property("bgm_data", b)
            cdo.set_editor_property("ModMusicKeepLoaded", ev)
            # kit skin older than the live game (Metal Refinery: the live skin names MetalRefinery_*_Platform_Renderer, the kit has the same
            # blueprints as MGA_*): point the skin at the live names. The same-named duplicates exist only for this cook (cook_core.py deletes them).
            fixes = FIX.get(s["key"], {})
            for src, d2 in fixes.items():
                if not EAL.does_asset_exist("/Game/Maps/GameplayLevels/" + d2):
                    EAL.duplicate_asset("/Game/Maps/GameplayLevels/" + src, "/Game/Maps/GameplayLevels/" + d2); made.append(d2)
            if fixes:
                v = cdo.get_editor_property("platform_renderer_classes")
                fix = {"/Game/Maps/GameplayLevels/" + a: EAL.load_blueprint_class("/Game/Maps/GameplayLevels/" + c) for a, c in fixes.items()}
                def sw(x):
                    for a, c in fix.items():
                        if x is not None and x.get_path_name().split(".")[0] == a: return c
                    return x
                nv = {k: sw(x) for k, x in v.items()} if hasattr(v, "items") else [sw(x) for x in v]
                cdo.set_editor_property("platform_renderer_classes", nv)
                v = cdo.get_editor_property("platform_renderer_classes"); p("   renderers after", [str(x) for x in (v.values() if hasattr(v, "values") else v)])
            ok2 = EAL.save_loaded_asset(bp, False)
            good = ok1 and ok2 and add and ev.get_editor_property("asset_guid").to_string() == h
            p("OK" if good else "FAILED", s["key"], "was", old.get_name() if old else None,
              "now", cdo.get_editor_property("bgm_data").get_editor_property("music").get_name(), "keep", cdo.get_editor_property("ModMusicKeepLoaded").get_name(), ok1, ok2, add)
        except Exception:
            p("FAILED", s["key"], traceback.format_exc())
    json.dump(made, open(H + "dev/out/temp_assets.json", "w"))
    p("DONE")
except Exception:
    p(traceback.format_exc())
