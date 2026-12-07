// Headless FMOD Studio script that builds the template project's events. Run by dev/make_template.py from the project folder:
//     fmodstudiocl -script ../stage_music_import.js rivals2.fspro
// Reads project/manifest.json = {bank, songs, seconds, stageBus, slots: [{event, bus (optional)}], split: {event, bus, parameter, low, high, fadeMs}}
//   slot  = a stage or a menu. Its event holds no audio: it plays ONE of its `songs` song events, picked at random each time it starts.
//           It is routed to bus:/Music/Gameplay/Stage (the game's own stage-music bus, same GUID) or to the slot's own "bus".
//   song  = <slot event>_01 .. _NN: one sound on the timeline with a loop region over it. The tool writes the audio, length, loop and volume.
//   split = one event with a game parameter: below 0.5 it plays slot `low`, from 0.5 it plays slot `high` (main menu / character select).
// Every event is made from scratch; make_template.py then gives each one the GUID that guids.json already lists for its name, because the
// cooked game files and the tool refer to the events by GUID. Everything goes in one NON-master bank, so it can sit next to the game's banks.
function L(m) { studio.system.print("[stagemusic] " + m); }
var dir = studio.project.filePath.substring(0, studio.project.filePath.lastIndexOf("/"));
var f = studio.system.getFile(dir + "/manifest.json"); f.open(studio.system.openMode.ReadOnly);
var man = JSON.parse(f.readText(9999999)); f.close();
var N = man.songs, SEC = man.seconds;
function pad(i) { return (i < 10 ? "0" : "") + i; }
studio.project.model.Event.findInstances().forEach(function (e) { studio.project.deleteObject(e); });
studio.project.model.ParameterPreset.findInstances().forEach(function (p) { studio.project.deleteObject(p); });
studio.project.model.AudioFile.findInstances().forEach(function (a) { studio.project.deleteObject(a); });
var bank = null;
studio.project.model.Bank.findInstances().forEach(function (b) { if (b.name === man.bank) bank = b; else if (b.name !== "Master") { L("dropping bank " + b.name); studio.project.deleteObject(b); } });
if (!bank) { bank = studio.project.create("Bank"); bank.name = man.bank; bank.folder = studio.project.workspace.masterBankFolder; }
bank.isMasterBank = false;
var fld = null, root = studio.project.workspace.masterEventFolder;
root.items.forEach(function (it) { if (it.isOfExactType("EventFolder") && it.name === "StageMusic") fld = it; });
if (!fld) { fld = studio.project.create("EventFolder"); fld.name = "StageMusic"; fld.folder = root; }
var ids = {};
function make(name, busId) {
    var ev = studio.project.create("Event"); ev.name = name; ev.folder = fld; ev.addGroupTrack("Music");
    var out = studio.project.lookup(busId || man.stageBus); if (!out) throw new Error("bus missing " + busId);
    ev.mixerInput.output = out; ev.mixer.masterBus.volume = 0; ev.relationships.banks.add(bank); ids[name] = ev.id; return ev;
}
function song(name, busId) {
    var ev = make(name, busId), asset = studio.project.importAudioFile(dir + "/../clips/" + name + ".wav");
    if (!asset) throw new Error("import failed " + name);
    asset.isStreaming = false;
    var snd = ev.groupTracks[0].addSound(ev.timeline, "SingleSound", 0, SEC); snd.audioFile = asset; snd.length = SEC;
    ev.addMarkerTrack().addRegion(0, SEC, "Loop", 1);
    return ev;
}
// pool = one event whose song list holds the songs of EVERY slot marked "pool" (the stages); each of those slots has it as one more entry
//         of its own list, so the tool can make a stage pick from all the stage songs by giving that entry the whole chance.
var songsOf = {}, pool = null;
man.slots.forEach(function (m) { var l = songsOf[m.event] = []; for (var i = 1; i <= N; ++i) l.push(song(m.event + "_" + pad(i), m.bus)); });
function list(ev, events) {
    // the song list sits on a parameter that nothing ever changes, so it starts with the event and plays for as long as the event does
    var par = ev.addGameParameter({ name: "smt_song", type: studio.project.parameterType.User, min: 0, max: 1 });
    var multi = ev.groupTracks[0].addSound(par, "MultiSound", 0, 1);
    events.forEach(function (s) { var es = studio.project.create("EventSound"); es.event = s; multi.relationships.sounds.add(es); });
    return multi;
}
if (man.pool) {
    var all = []; man.slots.forEach(function (m) { if (m.pool) all = all.concat(songsOf[m.event]); });
    pool = make(man.pool); L("pool " + man.pool + " songs=" + list(pool, all).sounds.length);
}
function slot(m) {
    var songs = songsOf[m.event].concat(m.pool && pool ? [pool] : []);
    var ev = make(m.event, m.bus);
    var multi = list(ev, songs);
    L("slot " + m.event + " songs=" + multi.sounds.length + " out=" + ev.mixerInput.output.name);
    return ev;
}
var made = {}; man.slots.forEach(function (m) { made[m.event] = slot(m); });
if (man.split) {
    var s = man.split, ev = make(s.event, s.bus);
    var par = ev.addGameParameter({ name: s.parameter, type: studio.project.parameterType.User, min: 0, max: 1 });
    [[s.low, 0], [s.high, 0.5]].forEach(function (h) {
        var x = ev.groupTracks[0].addSound(par, "EventSound", h[1], 0.5); x.event = made[h[0]];
        x.isAsync = true; x.isCutoff = true;      // leaving its half of the parameter stops it (it would play on otherwise) ...
        var m = x.addModulator("ADSRModulator", "volume"); m.attackTime = 0; m.releaseTime = s.fadeMs;      // ... over a short fade
        L("split half " + h[0] + " from " + h[1] + " fade " + m.releaseTime + " ms");
    });
}
var o = studio.system.getFile(dir + "/../made.json"); o.open(studio.system.openMode.WriteOnly); o.writeText(JSON.stringify(ids, null, 1)); o.close();
studio.project.save(); L("saved " + Object.keys(ids).length + " events");
