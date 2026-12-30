# Using the launcher

[← Back to the README](../README.md)

## First-run setup

On the very first start the launcher asks for its **language** (your system language is
preselected). Then the **setup assistant** opens as a window of its own and walks you through
everything; the main window appears once it is finished. Closing it quits the launcher, and the
assistant starts again next time. The steps are listed on
its left; **Next** stays off until a step is complete, and the line next to it says what is
still missing.

1. **Game folder** — it searches your home folder, mounted drives and Wine prefixes (on
   Windows: all drives) for `GenshinImpact.exe` (network shares are skipped) and lists what it
   found with the game version; versions other than 7.3.0 and 7.2.0 are marked. Pick one or choose the
   folder yourself. On Windows, a folder the launcher may not write to (such as
   `C:\Program Files`) gets a warning first (see [Windows](windows.md)).
2. **Server** — either *I have a server*: enter its address (IP, host name or `https://` URL) and port (Grasscutter's default is
   `8088`) and test the connection; or *Set up a server on this PC*: **Download everything**
   fetches the server, the resource pack, MongoDB and, if needed, Java, each with a progress bar
   (see [Local server](local-server.md)).
3. **Android data** (only for a server on this PC, optional) — if you also play with the
   [Android app](https://github.com/propanisen/Grasscutter-Android), choose the folder with the
   Android game data and phones download it from this PC
   (see [Android game data](local-server.md#android-game-data)).
4. **Client patch** — the checksum-verified release (recommended) or your own `ext.dll`
   ([docs/build-patch.md](build-patch.md)).
5. **Mods** (optional) — whether you want [mods](mods.md); if so, download XXMI or choose where
   XXMI or GIMI is installed (can also be done later).
6. **Finish** saves it all. Press **Start Game**; in the login window, **Register now** creates an
   account on your server, then log in with it. The launcher never asks for your login.

Run the assistant again any time from *Settings → General*. Everything it sets can also be
changed one by one under ⚙.

## The main window

- **Left** — your saved servers as tiles (with your game's icon and a green or red dot), **＋**
  to add a server by its address or make a **new server on this PC**, the number of saved
  servers, the puzzle button for [Mods](mods.md) (when mods are on), ⚙ settings and the launcher version. Right-click a tile to edit or remove it.
  Add as many servers as you like. The address can be an IP, a host name, `host:port` or a URL;
  `https://…` ticks *Use HTTPS* (port 443 unless the URL names one). HTTPS needs client patch
  v0.3.0 or newer and a certificate the game trusts, for example from Let's Encrypt behind a
  reverse proxy.
- **Headline** — the game version, the newest server release, how far the main story is tested
  in the game when the server's [story page](https://github.com/propanisen/Grasscutter/blob/main/docs/story.md)
  names it (otherwise the server's name),
  and the selected server's status. **What works** opens the server's status page; the picture
  button shows the next background.
- **News** — a large card with the newest releases of the server, the Android app and the
  launcher in turn, and tabs (*All*, *Server*, *Launcher*, *Android*) for the rest; click one to
  read it on GitHub. It shows the last list it got when GitHub cannot be reached.
- **Right** — links to the projects on GitHub (server, launcher, Android app, resource pack,
  client patch, issues) and to your server's account page.
- **Status** — the game folder, the patch, the Proton build (Linux), the active profile and, when a
  server on this PC is selected (or one still runs), the *This PC* line. For a server elsewhere (address or URL) the *Server* line shows whether it is online,
  how many players are on it and the ping. **Start Game** starts the game; for a server on this PC that is not running it says
  **Start server** first.
- The launcher has to stay open while the game runs: it restores the original game files
  afterwards. With *Settings → Game → Minimize the launcher while the game runs* it minimizes
  itself 5 seconds after the start and comes back when the game closes (off by default).
- **Level editor** — "My Miliastra Wonderland" in the game needs an official extra program, the
  Miliastra Sandbox (about 550 MB). The launcher installs it in the background when a game starts and
  shows the progress next to **Start Game**. It comes from the server you play on, if its owner
  offers it, and only the unchanged original is installed, without its crash reporters. A
  [server on this PC](local-server.md#level-editor) loads it by itself. A Sandbox that is there already is left alone. In a protected game folder (Windows) the
  launcher has to run as administrator once. *Settings → Game → Level editor* turns this off.
- **☰ next to Start Game** — quick actions: update the patch, restore the original game files
  after a crash, download or update dwproton, clear the in-game browser cache, add, edit or
  remove a server, switch the profile, open the account page, start or stop the local server,
  and open the game folder, logs, Wine prefix or config folder.
- **Background** — a new picture of the anime game from [Konachan](https://konachan.net) on
  every start; the source is linked in the corner. Safe mode (the default) uses konachan.net,
  asks only for pictures rated safe and also skips pictures tagged as revealing. *Settings →
  General → Allow NSFW pictures* switches to konachan.com without a filter. The launcher keeps
  the last 10 pictures in `~/.cache/gclauncher/backgrounds` and shows them in turn, so it still
  changes without internet; with none saved it shows its own night-meadow picture. Turn it off
  or pick your own picture under *Settings → General*.

Every setting is behind the ⚙ button: *General* (background, accent colour), *Game*,
*Profiles*, *Servers*, *Local server*, *Compatibility* (Proton, Linux only), *Patch* and *About*.

## Profiles

A profile stores the game folder, Wine prefix, Proton, patch source, selected server and the
account-page setting. Create one under *Settings → Profiles → Save current as new…*, switch with
**☰ → Profile**. Whatever you change goes into the active profile. Background, accent colour and
the local server are the same for every profile.
