# Rivals 2 Stage Music Tool

Put your own music on the stages of Rivals 2. Pick an audio file for each stage you want, set where it loops and how loud
it is, and the tool builds and installs the music mod for you. Stages you leave alone keep the game's own music.

No FMOD Studio, Unreal Engine or modding experience is needed.

This is a fan-made tool. It is not affiliated with or endorsed by the makers of Rivals 2.

## What it does

- Custom music for 29 stages, in two tabs: **Competitive Stages** (19) and **Casual Stages** (10).
- **Loop points** per track: a loop start and an optional loop end, so a song with an intro loops the way it does in a game.
- **Volume** per track, with an **Auto** button that matches the loudness of the game's own stage music.
- **Preview** buttons to hear the start of the track and the exact loop join before you install.
- **Compressed or uncompressed** music: compressed is about 1 MB per minute, uncompressed is the exact original sound
  at about 11.5 MB per minute.
- **Build & Install** writes the files straight into the game, and **Uninstall** removes them again.

## Using the tool

1. Start `Rivals 2 Stage Music Tool.exe` (from the Releases page of this repository), or run it from source (see below).
2. Set the **Rivals 2 install folder**: use **Detect** to find it in your Steam libraries, or **Browse** to the folder
   that contains `Rivals2`.
3. For each stage you want, press **Choose...** and pick an audio file (wav, mp3, ogg, flac, m4a, opus and more).
4. Set the loop points if the track needs them:
   - Times are in seconds (`12.5`) or minutes and seconds (`1:02.5`).
   - Empty **Loop start** loops the whole track. Empty **Loop end** means the end of the file.
   - If the file carries `LOOPSTART` / `LOOPLENGTH` / `LOOPEND` tags, they are filled in for you.
5. Press **Loop join** to hear the last seconds before the loop followed by the loop start, exactly as the game will play it.
6. Close Rivals 2, then press **Build & Install**.

To go back to the game's own music everywhere, press **Uninstall**. To change one stage, change it and press
**Build & Install** again.

Your choices are saved automatically. The exe keeps them in `%APPDATA%\Rivals 2 Stage Music Tool`.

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

## How it works

- `template/` holds an empty FMOD bank pair with one music event per stage. `bankpatch.py` writes your audio into a copy
  of it (PCM, or Vorbis encoded by ffmpeg) and patches each event's length, loop region and volume.
- `core/` holds cooked game files: every stage's definition pointed at its own music event, the event assets, and the
  game's sound bank list with the new bank added.
- `pakwriter.py` writes the Unreal pak from the `core/` files of the stages you chose.
- `slots.json` lists the stages.

## For developers

Everything below is only needed to regenerate `template/` or `core/`, for example after a game update. Using the tool
needs none of it.

- **Local folders.** Copy `local_paths.example.json` to `local_paths.json` and fill in your folders (the Rivals 2 mod
  kit, the game, the Color Swap tool used to read the game pak). `local_paths.json` is not tracked by git. Environment
  variables such as `SMT_KIT` work too.
- **`dev/cook_core.py`** re-cooks `core/` with the mod kit. Close the Unreal editor and the game first. It puts the kit
  back the way it was afterwards and only marks a stage as ready when its cooked definition matches the live game.
  It does not rebuild the sound bank list (`core/.../FMOD/PrivateIntegrationData/BankLookup`): that file has to be
  re-cooked separately if a game update adds sound banks, and no script for it is included here yet.
- **`template_src/`** is the FMOD Studio project the template bank is built from, with `stage_music_import.js` as the
  headless import script (`fmodstudiocl -script ...`, then `-build`).
- **`test/verify.py <build folder> [--lossy]`** plays every built event across its loop point with the real FMOD
  runtime and compares it with the source audio. **`test/loudness.py`** measures loudness against the game's own music.
- **`fmod_render.py`** renders one event of a bank to a WAV file.

## Credits

Made by Watherum.
