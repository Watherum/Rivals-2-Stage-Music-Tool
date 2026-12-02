# Rivals 2 Stage Music Tool

Put your own music on the stages and the main menu of Rivals 2. Pick an audio file for each stage you want, set where it loops and how loud
it is, and the tool builds and installs the music mod for you. Stages you leave alone keep the game's own music.

No FMOD Studio, Unreal Engine or modding experience is needed.

This is a fan-made tool. It is not affiliated with or endorsed by the makers of Rivals 2.

## What it does

- Custom music for 30 stages and the main menu, in three tabs: **Competitive Stages** (19), **Casual Stages** (11) and
  **Menus** (Main Menu).
- **Loop points** per track, typed in seconds: a loop start, an optional loop end, and a loop length that fills in the
  loop end for you, so a song with an intro loops the way it does in a game.
- **Volume** per track, with an **Auto** button that matches the loudness of the game's own stage music.
- **Preview** buttons to hear the whole track from its start, or just the exact loop join, before you install. The button you pressed
  turns into **Stop preview** while it plays.
- **Compressed or uncompressed** music: compressed is about 1 MB per minute, uncompressed is the exact original sound
  at about 11.5 MB per minute.
- **Presets**: save a whole set of music choices under a name and switch between sets from a list.
- **Build & Install** writes the files straight into the game, with a progress bar that shows each step, and
  **Uninstall** removes them again.

## Using the tool

1. Start `Rivals 2 Stage Music Tool.exe` (from the Releases page of this repository), or run it from source (see below).
2. Set the **Rivals 2 install folder**: use **Detect** to find it in your Steam libraries, or **Browse** to the folder
   that contains `Rivals2`.
3. For each stage you want, press **Choose...** and pick an audio file (wav, mp3, ogg, flac, m4a, opus, Smash Ultimate nus3audio and more).
4. Set the loop points if the track needs them, in the **Loop start**, **Loop end** and **Loop length** columns:
   - Times are typed in seconds (`12.5`). Minutes and seconds (`1:02.5`) also work.
   - Empty **Loop start** loops from the beginning. Empty **Loop end** means the end of the file. Both empty: the whole track loops.
   - **Loop length** is the loop end minus the loop start. Type a length and the loop end is filled in for you; type a
     loop end and the length is filled in.
   - If the file carries `LOOPSTART` / `LOOPLENGTH` / `LOOPEND` tags, they are filled in for you.
5. Press **Loop join** to hear the last seconds before the loop followed by the loop start, exactly as the game will play it.
6. Close Rivals 2, then press **Build & Install**. The progress bar and the line above it show what the tool is doing
   (reading each file, compressing each track, writing the pak, copying into the game) until it reports **Installed**.

To go back to the game's own music everywhere, press **Uninstall**. To change one stage, change it and press
**Build & Install** again.

Your choices are saved automatically. The exe keeps them in `%APPDATA%\Rivals 2 Stage Music Tool`.

## Updates

The exe looks for a newer version each time it starts, and **Check for updates** (top right, next to the version
number) looks whenever you press it. When there is one, a window shows what is new:

- **Update now** downloads the new exe, puts it in the place of the one you are running and starts it. Your settings,
  music choices and presets are kept. The music already in the game stays as it is until you press **Build & Install**.
- **Not now** asks again the next time the tool starts.
- **Skip this version** stops the question at start for that version. The button still offers it.

The tool only reads this repository's Releases page and only downloads from it. If the exe sits in a folder Windows
protects, move it to a folder such as the Desktop first, because the update replaces the exe file itself.

## Presets

A preset is a saved set of music choices: every stage's file, loop points and volume. Use them to keep several
soundtracks around and swap between them.

- **Save as new...** saves the choices now in the window under a name you type.
- Pick a preset in the **Music preset** list to load it. If you changed something since the loaded preset was saved,
  the tool asks first whether to save those changes.
- **Save preset** writes the window's choices back into the loaded preset. **Delete preset** deletes the loaded one
  (your music files are never touched).
- Loading a preset only fills the window. Press **Build & Install** to put that music in the game.

If a preset uses music files that are no longer where they were (moved, renamed or deleted), a **Music files not
found** window lists them. For each one you can:

- **Relink...** and point at where the file is now. Its loop points and volume are kept. Other missing files that lie
  in the same folder are found and relinked for you, and the same file is fixed in your other presets too.
- **Remove** it, so that stage goes back to the game's own music. **Remove all not found** does this for the rest.

**Continue** loads the preset with your answers and saves them into it. **Cancel** loads nothing, and **Delete this
preset** deletes the preset instead. The same window appears when the tool starts and the choices from last time point
at files that are gone; **Not now** leaves them for the next start.

Presets are small files in the `presets` folder next to the settings (`%APPDATA%\Rivals 2 Stage Music Tool\presets`
for the exe). They hold the locations of your music files, not the music itself.

## What gets installed

Three files, all removed again by **Uninstall**:

| File | Where |
| --- | --- |
| `StageMod_Music.bank` and `StageMod_Music.assets.bank` | `Rivals2\Content\FMOD\Desktop` |
| `StageMods_Music_P.pak` | `Rivals2\Content\Paks\Mods` |

The pak only contains the stages you gave a track, so every other stage is untouched.

## Good to know

- **Game updates** can break the mod until this tool is updated, because it ships copies of a few game files
  (the stage definitions and the sound bank list). If the game misbehaves after an update, press **Uninstall**.
- **Other mods** that replace the same stage definition files or the sound bank list will conflict with this one.
  Mods that only change how a stage looks are fine.
- **Only use music you have the right to use.** The tool ships with no music, and you should not share built banks
  that contain music you do not own.

## Running from source

You need:

- Windows
- Python 3 (with tkinter, which the standard installer includes)
- [ffmpeg](https://ffmpeg.org) on your PATH, built with libvorbis (the common Windows builds are)

Then double-click `Stage Music Tool.bat`, or run:

```
python stage_music_tool.py
```

Build without the window, from the saved settings:

```
python stage_music_tool.py --build <output folder> [--pcm | --vorbis]
```

## Building the exe

```
python build_exe.py
```

or double-click `Build EXE.bat`. The result is `dist\Rivals 2 Stage Music Tool.exe`, a single file with ffmpeg inside.
PyInstaller is installed automatically if it is missing. Use `python build_exe.py --no-ffmpeg` for a small exe that
expects `ffmpeg.exe` next to it or on the PATH.

The exe never contains your settings or any music: the build stops if it finds an audio file or a settings file in what
it packs. Because the default exe contains FFmpeg, ship the generated `ffmpeg notice.txt` together with it.

## Publishing an update

1. Raise `VERSION` at the top of `stage_music_tool.py` (for example `"1.2.0"`). It is the only place the version is set.
2. `python build_exe.py`.
3. On GitHub create a release whose tag is that number (`v1.2.0`), attach `dist\Rivals 2 Stage Music Tool.exe`, and
   write what changed in the description: the tool shows that text in its update window.

Every exe with a lower version then offers the update. Only a published release counts (not a draft or a
pre-release), the release needs an `.exe` attached, and the repository has to be public.

## How it works

- `template/` holds an empty FMOD bank pair with one music event per stage. `bankpatch.py` writes your audio into a copy
  of it (PCM, or Vorbis encoded by ffmpeg) and patches each event's length, loop region and volume.
- `core/` holds cooked game files: every stage's definition pointed at its own music event, the event assets, and the
  game's sound bank list with the new bank added.
- The main menu, and a stage that is newer than the Rivals 2 mod kit (Volcanic Throne Room), have no stage definition to cook. For these
  `core/` holds the game's own music event with this tool's event id written into it, which works because no other stage
  uses that event. In `slots.json` these entries have `override` instead of `skin`. The main menu event plays on the
  game's own menu music bus.
- `pakwriter.py` writes the Unreal pak from the `core/` files of the stages you chose.
- `slots.json` lists the stages.

## After a game update (for developers)

These steps need the Rivals 2 mod kit, FMOD Studio is not needed, and the folders are set in `local_paths.json`
(see `local_paths.example.json`). Close the game and the Unreal editor first.

1. `python dev/cook_banklookup.py` rebuilds the sound bank list. Needed whenever an update adds sound banks (a new
   character, usually): the game only loads the banks named in the list, so an old list leaves the new sounds silent.
   The new bank files are borrowed from the game for the run, so this does not need an updated mod kit.
2. `python dev/cook_core.py` re-cooks the stage definitions and checks each one against the live game. Needed when an
   update changes a stage. It ends by running `dev/patch_event_overrides.py` for the stages that are newer than the kit.
3. `python build_exe.py` rebuilds the exe.

## Credits

Made by Watherum.
