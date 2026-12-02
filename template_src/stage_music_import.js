// Headless FMOD Studio script: fmodstudiocl -script template_src/stage_music_import.js template_src/project/rivals2.fspro
// Reads project/manifest.json = [{bank, event, wav (relative to Assets/), seconds, loopStart (s, or null), volumeDb, bus (optional)}]
// For each entry: one 2D looping music event on bus:/Music/Gameplay/Stage (the game's own stage-music bus, same GUID),
// (or on the entry's own "bus" GUID: the main menu music goes to bus:/Music/Menu like the game's), in its own NON-master bank, so the bank can sit next to the game's banks in Content/FMOD/Desktop.
function L(m) { studio.system.print("[stagemusic] " + m); }
var STAGE_BUS = "{a96a7ac7-dce8-444f-8fd9-1cbbc852e044}";
var dir = studio.project.filePath.substring(0, studio.project.filePath.lastIndexOf("/"));
var f = studio.system.getFile(dir + "/manifest.json"); f.open(studio.system.openMode.ReadOnly);
var man = JSON.parse(f.readText(9999999)); f.close();
var bus = studio.project.lookup(STAGE_BUS);
if (!bus) throw new Error("stage bus missing");
L("stage bus = " + bus.name + " -> " + bus.output.name + " -> " + bus.output.output.name);

function folder(name) {
    var root = studio.project.workspace.masterEventFolder, it = root.items;
    for (var i = 0; i < it.length; ++i) if (it[i].isOfExactType("EventFolder") && it[i].name === name) return it[i];
    var n = studio.project.create("EventFolder"); n.name = name; n.folder = root; return n;
}
function bankNamed(name) {
    var b = studio.project.model.Bank.findInstances().filter(function (x) { return x.name === name; })[0];
    if (!b) { b = studio.project.create("Bank"); b.name = name; b.folder = studio.project.workspace.masterBankFolder; }
    b.isMasterBank = false; return b;
}
// this private copy has none of the workshop characters' audio: drop their events/banks so the build has no missing files
var mine = {}; man.forEach(function (m) { mine[m.event] = true; mine[m.bank] = true; });
// an entry with "was" = the event's earlier name: rename it (GUID kept)
man.forEach(function (m) { if (m.was) studio.project.model.Event.findInstances().forEach(function (e) { if (e.name === m.was) { e.name = m.event; L("renamed " + m.was + " -> " + m.event); } }); });
var wavs = {}; man.forEach(function (m) { wavs[m.wav] = true; });
studio.project.model.Event.findInstances().forEach(function (e) { if (!mine[e.name]) studio.project.deleteObject(e); });
studio.project.model.Bank.findInstances().forEach(function (b) { if (!mine[b.name] && b.name !== "Master") { L("dropping bank " + b.name); studio.project.deleteObject(b); } });
var fld = folder("StageMusic");
man.forEach(function (m) {
    // rebuild the event from scratch each time, but keep its GUID stable (the UE event asset stores it)
    var old = studio.project.model.Event.findInstances().filter(function (e) { return e.name === m.event; })[0];
    var asset = null;
    studio.project.model.AudioFile.findInstances().forEach(function (a) { if (a.assetPath === m.wav) asset = a; });
    if (!asset) asset = studio.project.importAudioFile(dir + "/Assets/" + m.wav);
    if (!asset) throw new Error("import failed " + m.wav);
    asset.isStreaming = false;
    var ev = old;
    if (!ev) {
        ev = studio.project.create("Event"); ev.name = m.event; ev.folder = fld;
        var tr = ev.addGroupTrack("Music");
        var snd = tr.addSound(ev.timeline, "SingleSound", 0, m.seconds);
        snd.audioFile = asset; snd.length = m.seconds;
        if (m.loopStart !== null && m.loopStart !== undefined) {
            var mt = ev.addMarkerTrack();
            var rg = mt.addRegion(m.loopStart, m.seconds - m.loopStart, "Loop", 1);
            L("loop region " + rg.position + " + " + rg.length + " looping=" + rg.looping);
        }
    }
    if (old) {
        // same event (GUID kept, so the UE asset and the pak stay valid) but possibly a different track: refresh length + loop region
        var snd2 = ev.groupTracks[0].modules[0]; snd2.audioFile = asset; snd2.start = 0; snd2.length = m.seconds;
        var mk = ev.timeline.markers;   // the LoopRegion hangs off the timeline (markerTracks[0].markers is empty)
        if (mk.length && m.loopStart !== null && m.loopStart !== undefined) { mk[0].position = m.loopStart; mk[0].length = m.seconds - m.loopStart; }
        if (!mk.length && m.loopStart !== null && m.loopStart !== undefined) throw new Error("no loop region found on " + m.event);
        L("refreshed " + m.event + " sound len=" + snd2.length + " loop=" + (mk.length ? mk[0].position + "+" + mk[0].length : "none"));
    }
    var out = m.bus ? studio.project.lookup(m.bus) : bus;
    if (!out) throw new Error("bus missing " + m.bus);
    ev.mixerInput.output = out;
    ev.mixer.masterBus.volume = m.volumeDb || 0;
    var bank = bankNamed(m.bank), has = false;
    ev.relationships.banks.destinations.forEach(function (b) { if (b === bank) has = true; });
    if (!has) ev.relationships.banks.add(bank);
    L("event " + ev.getPath() + " id=" + ev.id + " bank=" + bank.name + " len=" + asset.length + " out=" + ev.mixerInput.output.name + " 3d=" + ev.is3D());
});
// audio files no event uses any more (after the events were pointed at their new files)
studio.project.model.AudioFile.findInstances().forEach(function (a) { if (!wavs[a.assetPath]) studio.project.deleteObject(a); });
studio.project.save(); L("saved");
