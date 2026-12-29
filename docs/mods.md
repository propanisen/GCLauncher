# Mods

[← Back to the README](../README.md)

Mods are optional. The setup assistant asks whether you want them; *Settings → Game → Mods*
turns them on or off at any time (off hides the button and starts the game without XXMI;
installed mods stay). With mods on,
the puzzle button on the left opens the mods window.

Mods for the anime game are made for 3DMigoto, so they need a mod loader. **Download XXMI** (in
the assistant, the settings and the mods window) sets one up without any clicks in XXMI itself:

- the portable [XXMI Launcher](https://github.com/SpectrumQT/XXMI-Launcher) from its newest
  GitHub release, checked against the SHA-256 GitHub lists for the file;
- its packages, installed the way XXMI installs them: XXMI's libraries
  ([XXMI-Libs-Package](https://github.com/SpectrumQT/XXMI-Libs-Package)), the FPS unlocker
  ([GI-FPS-Unlocker-Package](https://github.com/SpectrumQT/GI-FPS-Unlocker-Package)) and the
  part for this game, [GIMI](https://github.com/SilentNightSound/GIMI-Package), with `d3dx.ini` and the
  `Mods` folder. Each zip is checked against the ECDSA signature in its release notes with the
  public key XXMI uses for it, and each library against its signed `Manifest.json`. XXMI's
  settings are updated so it treats them as installed.

All of it goes into the launcher's data folder (`XXMI`), and the folder is filled in. With mods
on, **Start Game** first checks GitHub for newer packages (an old copy is used if that fails) and
then starts the game through XXMI without its window (`--nogui --xxmi GIMI`): the launcher puts
the patch in as always, enters the game folder in XXMI's settings, and XXMI starts the game,
loads GIMI into it and quits. XXMI also turns the game's *Dynamic Character Resolution* off,
which mods need. On Windows XXMI
needs admin rights, so Windows asks for them at every start with mods. If that start fails, the
launcher says so and shows the log of each step (`session.log` in its log folder).

**More than 60 FPS:** *Settings → Game → Mods → More than 60 FPS* sets a limit from 90 to 360. With
mods on, XXMI then starts the game through its FPS unlocker. Turn V-Sync off in the game's graphics
settings. The unlocker needs .NET 8: the launcher downloads it once from Microsoft, checks it
against the SHA-512 Microsoft lists, and keeps it in its own data folder (`dotnet8`); nothing is
installed in Windows or in the Wine prefix. As long as the setting was never used, the launcher
leaves the FPS setting in XXMI itself as it is. With mods on, the **Game** row at the bottom of
the main window shows the current limit; a click on it changes it.
If the game is back at 60 FPS, check V-Sync: changing the graphics preset can turn it on again. The
setting is tested on Linux, not yet on Windows.

**Character mods** need *Dynamic Character Resolution* off in the game's graphics settings. XXMI turns
it off by itself at every start.

You can also choose a folder where XXMI or GIMI is already installed, in the assistant, the
settings or under **Mod loader** at the top right of the mods window (it opens by itself while no
loader is set up). The launcher looks for `d3dx.ini` in that folder and
up to three levels below (XXMI keeps this game's copy in its `GIMI` subfolder) and makes the
`Mods` folder there if it is missing.

- **Discover** — mods from GameBanana, laid out like the site:
  - **Sections** on the left (Skins, Other/Misc, UI, Objects, …) with the number of mods in each;
    *All mods* shows every section.
  - **New**, **Updated**, **Most liked**, **Most downloaded** and **Most viewed** at the top, and a
    search. With *All mods* the search uses GameBanana's full search; with a section or character
    chosen, it finds the mods there whose name contains the text.
  - With **Skins** chosen, a character list next to the search: pick a character (type part of
    the name to jump to it) to see only that character's skins; weapons and NPCs follow at the
    end of the list. *All characters* shows every skin again.
  - Each tile shows the picture, the section, the name, the author, how long ago it was updated,
    likes and views. Clicking a tile opens its details on the right: a bigger picture, the section
    and character, when it was added and updated, **Install** and **Open on GameBanana**.

  **Install** (or a double-click) downloads the mod's archive and unpacks it into its
  own folder under `Mods`; with several files it asks which one. A file with a program (`.exe`)
  inside, or one GameBanana's virus check did not pass, is only installed after you confirm.
  A download can be cancelled, and it goes on when you close the mods window; the **Mods** row
  in the main window shows it (with **Cancel**). How fast it is depends on GameBanana's file
  servers.
  Mods that GameBanana marks as mature (its *warn* and *hide* ratings) stay hidden until you tick
  **Show mature mods** (they then carry an *18+* mark); GameBanana does not require an account to
  list them, so the filter is the launcher's own.
- **Installed** — every folder in `Mods` as a tile with its picture and a switch. Switched off, a
  mod is dimmed and marked *Off*: its folder is renamed to `DISABLED_<name>`, which 3DMigoto
  skips. A double-click switches it too; a right-click opens the folder, the mod's GameBanana
  page or removes it. The field at the top filters by name. **Install from archive…** takes a
  `.zip`, `.7z` or `.rar` from any source; **Install from folder…** copies a mod you unpacked
  yourself. `.zip` works everywhere; `.7z` and `.rar` need 7-Zip, `unrar` or `bsdtar` (Windows
  10 and later ship `tar`, which reads all three).

With mods on, the main window's status card has a **Mods** row: the installed GIMI and XXMI
versions, or what is being installed. An XXMI the launcher installed is kept up to date: when the
launcher starts, it looks for newer versions on GitHub and installs them in the background, without
a restart. Starting the game does not check again; it only waits for an install still under way.

The launcher only asks GameBanana when you open the window, choose a section or sort, turn a page or search. It keeps the
answers for ten minutes and the preview pictures on disk, and spaces its requests, so it does not
run into GameBanana's limits. A mod's GameBanana details go into a `modinfo.json` in its folder,
the same file Cultivation writes.
