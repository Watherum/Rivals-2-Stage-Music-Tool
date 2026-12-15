# Rivals 2 Stage Music Tool

Put your own music on the stages, the main menu and the character select screen of Rivals 2. Pick one or more audio files for each stage
you want, set where each one loops and how loud it is, and the tool builds and installs the music mod for you. Stages you leave alone keep
the game's own music.

No FMOD Studio, Unreal Engine or modding experience is needed.

This is a fan-made tool. It is not affiliated with or endorsed by the makers of Rivals 2.

## What it does

- Custom music for 31 stages and two menus, in three tabs: **Competitive Stages** (19), **Casual Stages** (12) and
  **Menus** (Main Menu and Character Select).
- **Shuffle**: one switch makes every stage pick from all the stage songs you added.
- **Several songs per stage**: give a stage up to 10 songs and one of them is picked at random each time the stage starts.
  Each song has its own loop points and volume.
- **Character Select music** separate from the main menu music.
- A **Waveform** tab that shows a song's waveform, down to single samples, to find exact loop times by eye and by ear.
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
- **Build to folder...** builds the same files into any folder instead, for a game on another machine such as a Steam Deck.

## Required: the launch option

**Without this, you will not hear your music in the game.** Rivals 2 skips mod files unless it is started with the
launch option `-AllowUnknownPaks`. You only have to set it once:

1. In Steam, right-click **Rivals 2** and choose **Properties...**
2. On the **General** page, find **Launch Options** and type:

   ```
   -AllowUnknownPaks
   ```

   If there is already something in the box, keep it and add this after it, with a space in between.
3. Close the window and start the game from Steam.

Every computer that plays the music needs this, including a Steam Deck.

## Using the tool

1. Start `Rivals 2 Stage Music Tool.exe` (from the Releases page of this repository), or run it from source (see below).
2. Set the **Rivals 2 install folder**: use **Detect** to find it in your Steam libraries, or **Browse** to the folder
   that contains `Rivals2`.
3. Every stage is a section with its name on a bar. Press **+ Add song** on the bar of each stage you want and pick an audio file,
   or several (wav, mp3, ogg, flac, m4a, opus, Smash Ultimate nus3audio and more). Each song gets a row under the stage's bar.
4. Set the loop points if the track needs them, in the **Loop start**, **Loop end** and **Loop length** columns:
   - Times are typed in seconds (`12.5`). Minutes and seconds (`1:02.5`) also work.
   - Empty **Loop start** loops from the beginning. Empty **Loop end** means the end of the file. Both empty: the whole track loops.
   - **Loop length** is the loop end minus the loop start. Type a length and the loop end is filled in for you; type a
     loop end and the length is filled in.
   - If the file carries `LOOPSTART` / `LOOPLENGTH` / `LOOPEND` tags, they are filled in for you.
5. Press **Loop join** to hear the last seconds before the loop followed by the loop start, exactly as the game will play it.
6. **Choose...** on a song's row swaps its file, **Remove** takes the song away. A stage without songs keeps the game's own music.
   A click anywhere on a stage's bar (except **+ Add song**) hides that stage's songs and shows them again.
   **Collapse all** and **Expand all** at the top of a tab do it for every stage on that tab.
   A new song's loudness is measured in the background: its volume reads "measuring" for a moment, then is set for you.
7. Close Rivals 2, then press **Build & Install**. The progress bar and the line above it show what the tool is doing
   (reading each file, compressing each track, writing the pak, copying into the game) until it reports **Installed**.
8. Start Rivals 2 from Steam, with the [launch option](#required-the-launch-option) set.

To go back to the game's own music everywhere, press **Uninstall**. To change one stage, change it and press
**Build & Install** again.

Your choices are saved automatically. The exe keeps them in `%APPDATA%\Rivals 2 Stage Music Tool`.

## Building for another machine (Steam Deck)

**Build to folder...** asks for a folder and builds the music into it without touching the game on this computer; the
Rivals 2 install folder does not have to be set. The folder then holds a `Rivals2` folder laid out like the game's own,
and a `How to install.txt`:

1. Copy the `Rivals2` folder to the other machine, into the game's install folder (the one that already contains a
   `Rivals2` folder; in Steam: right-click Rivals 2 > Manage > Browse local files), and let it merge. No game file is replaced.
2. Set the [launch option](#required-the-launch-option) in Steam on that machine too.
3. To go back to the game's own music there, delete the three files listed under "What gets installed".

## Several songs on one stage

A stage, or a menu, can have up to 10 songs. Each time the stage starts, the game picks one of them at random, each with
the same chance, and that song loops for the whole match. Every song has its own loop points, volume and preview buttons.
The same file can be used on as many stages as you like.

More songs make the installed music bigger: every song is stored in full (about 1 MB per minute when compressed).

## Shuffle: every stage picks from all the songs

Tick **Shuffle** at the bottom of the window before you build, and every stage plays a random song out of all the songs
on the two stage tabs, whichever stage each song was added to. This includes the stages you gave no song. A file that
is on several stages with the same loop points and volume counts once. The menus keep their own songs.

## Main menu and character select

The **Menus** tab has two rows:

- **Main Menu** alone plays through all the menus, the way the game's own menu music does.
- **Character Select** takes over on the character select screen and plays on through the stage select screen. The main
  menu music starts again from its beginning when you go back to the main menu.
- **Character Select** without **Main Menu** keeps the game's own music on the main menu.

Both rows can have several songs, picked at random like on a stage.

## The Waveform tab

Press **Waveform** on a song's row, or open the **Waveform** tab and use **Open file...** for any audio file.

- Click or drag in the waveform to place the cursor. Its exact time is shown in seconds, with the sample number, and
  **Copy** puts the time on the clipboard. You can also type a time into the cursor box.
- The mouse wheel zooms in and out at the mouse pointer, from the whole track down to single samples. Shift + mouse wheel
  or the bar under the waveform moves along the track. The Left and Right arrow keys move the cursor one sample.
- The line next to the **View** buttons tells the current zoom: how many times the view is zoomed in (1x = the whole
  track), how much of the track is on screen, and how many samples one pixel stands for.
- Rest the mouse on any button of the tab to read what it does.
- **Set loop start here** and **Set loop end here** put the loop points at the cursor. They are drawn in green and red,
  and can also be typed. **Snap cursor to zero crossing** moves the cursor to the nearest point where the wave crosses
  zero, where a loop point is least likely to click.
- **Play from cursor** plays from the cursor. **Play loop join** plays the 4 seconds before the loop end and then 4 seconds
  from the loop start, as the game will join them.
- When the tab was opened from a song's row, **Apply loop points to ...** writes the loop start and loop end back into
  that row.

The waveform shows the audio as the tool puts it in the game (48 000 samples per second), so a time read here is the
time to type in a loop box.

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

A preset is a saved set of music choices: every stage's songs with their loop points and volume. Use them to keep several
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

## Dark mode

Tick **Dark mode** (top right) to switch between the light and the dark look. Everything stays in the same place;
only the colours change. The choice is remembered. The first time the tool starts it follows your Windows setting.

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

1. Raise `VERSION` at the top of `stage_music_tool.py` (for example `"2.1.0"`). It is the only place the version is set.
2. `python build_exe.py`.
3. On GitHub create a release whose tag is that number (`v2.1.0`), attach `dist\Rivals 2 Stage Music Tool.exe`, and
   write what changed in the description: the tool shows that text in its update window.

Every exe with a lower version then offers the update. Only a published release counts (not a draft or a
pre-release), the release needs an `.exe` attached, and the repository has to be public.

## How it works

- `template/` holds an empty FMOD bank pair. Every stage has one event that plays one of its 10 song events at random.
  One more event, the pool, can play the song events of all the stages; shuffle gives it the whole chance in every stage's list.
  `bankpatch.py` writes your audio into a copy of the pair (PCM, or Vorbis encoded by ffmpeg), patches each song's length,
  loop region and volume, and sets the chance of each song (the unused ones get 0).
- `core/` holds cooked game files: every stage's definition pointed at its own music event, the event assets, and the
  game's sound bank list with the new bank added.
- The main menu, and a stage that is newer than the Rivals 2 mod kit (Volcanic Throne Room), have no stage definition to cook. For these
  `core/` holds the game's own music event with this tool's event id written into it, which works because no other stage
  uses that event. In `slots.json` these entries have `override` instead of `skin`. The main menu event plays on the
  game's own menu music bus.
- Eternal Throne Room (a Merchant Port skin, also newer than the kit) plays the same game event as Volcanic Throne Room, so
  replacing the event would change both. Its entry has `repoint`: `core/` holds the game's own cooked stage definition with
  the music event's name swapped for one of the same length (`smt_eternalthrone`, so nothing else in the file moves), and
  an event asset of that name. When only Volcanic Throne Room has songs, the build still includes Eternal Throne Room's
  definition, with its event playing the game's own music.
- The game plays one event for all its menus and tells it which menu is open through a parameter (`par_mus_menu`: 0 on the
  main menu, 1 on character select). With character select music, the game's menu event is replaced by a "split" event
  that has the same parameter and plays the main menu songs or the character select songs by its value. Without main
  menu songs, its main menu half plays the game's own menu event.
- `waveview.py` is the Waveform tab.
- `pakwriter.py` writes the Unreal pak from the `core/` files of the stages you chose.
- `slots.json` lists the stages.

## After a game update (for developers)

These steps need the Rivals 2 mod kit, FMOD Studio is not needed, and the folders are set in `local_paths.json`
(see `local_paths.example.json`). Close the game and the Unreal editor first.

1. `python dev/cook_banklookup.py` rebuilds the sound bank list. Needed whenever an update adds sound banks (a new
   character, usually): the game only loads the banks named in the list, so an old list leaves the new sounds silent.
   The new bank files are borrowed from the game for the run, so this does not need an updated mod kit.
2. `python dev/cook_core.py` re-cooks the stage definitions and checks each one against the live game. Needed when an
   update changes a stage. It ends by running `dev/patch_live_skins.py` and `dev/patch_event_overrides.py` for the
   stages that are newer than the kit; those two read only the game's files, so they can also be run on their own,
   in that order, without the kit's editor or closing anything.
3. `python build_exe.py` rebuilds the exe.

## Rebuilding the template bank (for developers)

`python dev/make_template.py` rebuilds `template/` with FMOD Studio's command-line program (set `fmod_studio` in
`local_paths.json`). It is only needed when a stage is added to `slots.json` or the number of songs per stage changes,
not after game updates. Every event keeps the id listed in `template_src/guids.json`, because the cooked files in `core/`
refer to the events by id.

## Tests (for developers)

- `python test/test_songs.py`, `test/test_presets.py` and `test/test_update.py` drive the real window in a throw-away folder.
- `python test/test_multisong.py` builds banks from test tones and plays them with the FMOD runtime of the mod kit and the
  game's own banks: random songs, loop points, main menu and character select.
- `python test/verify.py <build folder> [--lossy] [--preset <name>]` compares every song of a built bank with its source.

## Credits

Made by Watherum.
