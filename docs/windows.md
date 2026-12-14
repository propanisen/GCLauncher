# Windows

[← Back to the README](../README.md)

## Installer or portable

Two downloads on the [releases page](https://github.com/propanisen/GCLauncher/releases), the
same version as the AppImage:

- **`GCLauncher-Setup-x64.exe`** (recommended) installs the launcher for your Windows user into
  `%LOCALAPPDATA%\Programs\GCLauncher`, without admin rights, with a Start menu entry, an
  optional desktop icon and an uninstaller under *Settings → Apps*. Uninstalling keeps your
  settings and servers (`%APPDATA%\GCLauncher`, `%LOCALAPPDATA%\GCLauncher`); delete those
  folders as well to remove everything.
- **`GCLauncher-windows-x64-portable.exe`** needs no installation: put it in a folder (for example
  on a USB stick) and start it. It keeps everything, settings, servers, MongoDB and Java
  included, in a `GCLauncher-Data` folder next to itself and writes nothing to `%APPDATA%`.

Neither file is signed, so Windows SmartScreen may warn the first time (*More info → Run
anyway*). Both check for updates on startup and update themselves: the installed version
downloads and runs the new installer, the portable one replaces its exe.

## Differences from Linux

The Windows version works like the Linux one, with these differences:

- **No Proton.** The game is started directly; the *Compatibility* page, the Proton line and the
  Wine prefix are not shown.
- **Folders.** Settings are in `%APPDATA%\GCLauncher`, everything else (server, MongoDB, Java,
  patch, backgrounds) in `%LOCALAPPDATA%\GCLauncher`, logs in `%LOCALAPPDATA%\GCLauncher\logs`. The portable exe
  uses its `GCLauncher-Data` folder instead.
  Where these pages name a Linux folder such as `~/.local/share/gclauncher`, Windows uses
  `%LOCALAPPDATA%\GCLauncher`.
- **Admin rights.** The launcher never runs as administrator. Downloads go to your own folders,
  and the account-page redirect only changes settings of your own user. The exceptions are a
  start with [mods](mods.md), because XXMI always asks for them, and the patch: the game loads it only from its own `GenshinImpact_Data\Plugins` folder, so it has to
  be put there for every game start. When the game is in a folder the launcher may not write to
  (for example `C:\Program Files`), it says so whenever such a game folder is chosen (setup
  assistant or *Settings → Game*) and offers two ways:
  - **Copy game…** (recommended) copies the game to a folder you pick, such as `D:\Games`,
    with a progress bar and a check for free space first, and uses the copy from then on. No
    admin rights are needed after that.
  - **Keep this folder**: Windows asks for admin rights at every game start. Only a small helper
    gets them; it puts the patch in, starts the game and puts the original back when the game ends.
- **Account pages.** There is no Wine prefix, so the proxy is set in your own Internet settings
  while the game runs, and your previous setting is put back afterwards (also after a crash, at
  the next launcher start). On the first start Windows asks whether to trust the launcher's
  certificate; it is valid for HoYoverse's domains only and stays installed for later starts.

## What has been tested

Tested on a real Windows PC: installing the launcher, playing on a server reached by IP address, and
starting the game with mods. The server on this PC (local server) has not yet been tested on
Windows. Please open an issue if something does not work there.
