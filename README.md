<div align="center">

# GCLauncher

**A Linux launcher for Grasscutter-based Genshin Impact private servers.**

Pick a server, press play. GCLauncher runs the Windows game through Proton, swaps in the
client patch for the duration of a session, and restores the original files afterwards —
your game folder is never left modified.

**Works with Genshin Impact 7.2.0** (the version the patch and the AstaPS server target). The
launcher reads your client's version and warns if it does not match the server's.

<img src="docs/screenshot.png" width="760" alt="GCLauncher main window">
<br>
<img src="docs/settings.png" width="560" alt="GCLauncher settings">

</div>

> [!IMPORTANT]
> This is an unofficial, fan-made tool for **private servers you run yourself**. It is not
> affiliated with or endorsed by HoYoverse / miHoYo. Private servers violate the game's
> Terms of Service — never use your official account credentials with one. Running the game
> on Linux relies on third-party tooling and can break with any game update.

## What it does

- **Setup assistant** — on the first start it finds the game, sets up the server (yours or one
  on this PC), the Android game data if you want it, and the patch. Next only turns on once a
  step is complete, and every download shows its progress.
- **Servers at a glance** — every saved server is a tile on the left with an online dot; the
  headline shows the game version, the newest server release and, once it is named, how far the story works.
- **Several servers on this PC** — each with its own accounts and world, all sharing one download
  of the server, resource pack, MongoDB and Java (see [Local server](#local-server)).
- **One-click play** — launches the game through [umu](https://github.com/Open-Wine-Components/umu-launcher)
  with [dwproton](https://dawn.wine/dawn-winery/dwproton), applying the Linux fixes current
  game versions need.
- **Safe patching** — copies the patch DLL into the game only while it runs, then restores
  the original `Astrolabe.dll`. An interrupted session is repaired automatically on the next start.
- **Verifiable patch** — downloads a checksum-verified release DLL, or uses your own locally
  built one. The DLL carries no server details; the launcher passes the address at runtime.
- **Account pages on your server** — the login window's **Register now** and **Forgot password**
  open your server's account page instead of HoYoverse's. On by default, nothing to set up
  (see [Account pages](#account-pages)).
- **Local server** — no server of your own? Download, start and stop a Grasscutter server on
  this PC from the launcher, including MongoDB and Java, with database backups
  (see [Local server](#local-server)).
- **Profiles** — save complete game setups (game folder, prefix, Proton, patch, server) and switch
  between them.
- **Changing backgrounds** — a new Genshin Impact picture from Konachan on every start (safe
  pictures only unless you allow NSFW), the last 10 kept for offline use; or your own picture.
  An accent colour for the buttons.
- **15 languages** — the same languages the game offers: English, Simplified and Traditional
  Chinese, Japanese, Korean, Spanish, French, Russian, Thai, Vietnamese, German, Indonesian,
  Portuguese, Turkish and Italian. The first start asks which one to use, with your system
  language preselected; change it later under *Settings → General*.
- **Self-updating** — the AppImage checks GitHub releases and can replace itself.

## Requirements

- A Linux desktop with Vulkan drivers (tested on Bazzite / NVIDIA).
- [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher) (`umu-run`), preinstalled on Bazzite.
- The **Genshin Impact 7.2.0** game files (the launcher does not download the game). The client
  version must match the server's.
- A running Grasscutter-based server for 7.2.0, e.g.
  [propanisen/Grasscutter](https://github.com/propanisen/Grasscutter) ("Grasscutter 7.2.0", built
  for playing the story) or [AstaPS](https://github.com/MeChen618/AstaPS).
- The client patch `ext.dll` — see **[docs/build-patch.md](docs/build-patch.md)**.

dwproton is downloaded automatically on first launch if it isn't already installed.

## Install

### AppImage

Download the latest `GCLauncher-x86_64.AppImage` from the
[releases page](https://github.com/propanisen/GCLauncher/releases), then:

```sh
chmod +x GCLauncher-*.AppImage
./GCLauncher-*.AppImage
```

On first run it adds a menu entry and icon. It checks for updates on startup and can update itself:
the update button downloads the new version, then turns into a restart button.

### From source

```sh
git clone https://github.com/propanisen/GCLauncher.git
cd GCLauncher
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/gclauncher
```

## First-run setup

On the very first start the launcher asks for its **language** (your system language is
preselected). Then the **setup assistant** opens as a window of its own and walks you through
everything; the main window appears once it is finished. Closing it quits the launcher, and the
assistant starts again next time. The steps are listed on
its left; **Next** stays off until a step is complete, and the line next to it says what is
still missing.

1. **Game folder** — it searches your home folder, mounted drives and Wine prefixes for
   `GenshinImpact.exe` (network shares are skipped) and lists what it found with the game
   version; versions other than 7.2.0 are marked. Pick one or choose the folder yourself.
2. **Server** — either *I have a server*: enter its address (IP, host name or `https://` URL) and port (Grasscutter's default is
   `8088`) and test the connection; or *Set up a server on this PC*: **Download everything**
   fetches the server, the resource pack, MongoDB and, if needed, Java, each with a progress bar
   (see [Local server](#local-server)).
3. **Android data** (only for a server on this PC, optional) — if you also play with the
   [Android app](https://github.com/propanisen/Grasscutter-Android), choose the folder with the
   Android game data and phones download it from this PC
   (see [Android game data](#android-game-data)).
4. **Client patch** — the checksum-verified release (recommended) or your own `ext.dll`
   ([docs/build-patch.md](docs/build-patch.md)).
5. **Finish** saves it all. Press **Start Game**; in the login window, **Register now** creates an
   account on your server, then log in with it. The launcher never asks for your login.

Run the assistant again any time from *Settings → General*. Everything it sets can also be
changed one by one under ⚙.

## The main window

- **Left** — your saved servers as tiles (with your game's icon and a green or red dot), **＋**
  to add a server by its address or make a **new server on this PC**, the number of saved
  servers, ⚙ settings and the launcher version. Right-click a tile to edit or remove it.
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
- **Status** — the game folder, the patch, the Proton build, the active profile and the local
  server. For a server elsewhere (address or URL) the *Server* line shows whether it is online,
  how many players are on it and the ping. **Start Game** starts the game; for a server on this PC that is not running it says
  **Start server** first.
- **☰ next to Start Game** — quick actions: update the patch, restore the original game files
  after a crash, download or update dwproton, clear the in-game browser cache, add, edit or
  remove a server, switch the profile, open the account page, start or stop the local server,
  and open the game folder, logs, Wine prefix or config folder.
- **Background** — a new picture tagged *genshin_impact* from [Konachan](https://konachan.net) on
  every start; the source is linked in the corner. Safe mode (the default) uses konachan.net,
  asks only for pictures rated safe and also skips pictures tagged as revealing. *Settings →
  General → Allow NSFW pictures* switches to konachan.com without a filter. The launcher keeps
  the last 10 pictures in `~/.cache/gclauncher/backgrounds` and shows them in turn, so it still
  changes without internet; with none saved it shows its own night-meadow picture. Turn it off
  or pick your own picture under *Settings → General*.

Every setting is behind the ⚙ button: *General* (background, accent colour), *Game*,
*Profiles*, *Servers*, *Local server*, *Compatibility* (Proton), *Patch* and *About*.

### Profiles

A profile stores the game folder, Wine prefix, Proton, patch source, selected server and the
account-page setting. Create one under *Settings → Profiles → Save current as new…*, switch with
**☰ → Profile**. Whatever you change goes into the active profile. Background, accent colour and
the local server are the same for every profile.

## Local server

For playing without a separate server machine, the setup assistant, **＋ → New server on this
PC** or *Settings → Local server* set one up on this PC. Each download shows a progress bar:

1. **Download server** fetches the latest
   [Grasscutter 7.2.0](https://github.com/propanisen/Grasscutter) release, checks its SHA-256 and
   unpacks it to `~/.local/share/gclauncher/server`. Doing it again updates the server and keeps
   your `config.json` and `resources/`.
2. **Download resources** puts the resource pack into `resources/` (about 500 MB to download,
   3 GB on disk). With `git` installed it clones it, so later updates are small; without git it
   downloads the zip.
3. **Download MongoDB** fetches MongoDB Community Server 8.0 for your system straight from
   mongodb.com (checksum-verified, about 100 MB) into `~/.local/share/gclauncher/mongodb`.
   Nothing is installed system-wide and no admin rights are needed. It only runs while the local
   server runs and only listens on this PC; the database lives in
   `~/.local/share/gclauncher/mongodb-data` and survives updates. If a MongoDB already runs on
   port 27017, the launcher uses that one and needs no download.
4. **Download Java** fetches Java 21 (Eclipse Temurin JRE, about 50 MB) from adoptium.net,
   checksum-verified, into `~/.local/share/gclauncher/java`. Not needed if Java 21 or newer is
   already installed; the launcher prefers that one. The *Check* section says what is still
   missing.

Then select its tile and press **Start server**, or **Start** in the *This PC* line of the status
card (or **☰ → Start local server**): it starts MongoDB, then the server. While it starts, the
*This PC* line shows the step it is at (Java, loading game data, login and game server) and the
time so far, and the big button says *Server is starting…*. The launcher asks the server every
second during this time, so **Start Game** turns on as soon as it answers. **Stop** in the same
line stops it again; if it ends with an error, the line turns red with a link to its log. Closing the
launcher stops the server cleanly (it saves), then MongoDB. *Start the selected server on this
PC when the launcher opens* does it automatically, only when the selected server is one on this PC
(never for a server elsewhere, and only that one). **☰ → Open local server log** shows the server's
`logs/latest.log`.

### Several servers on this PC

**＋ → New server on this PC** makes another one, for example a second world to try something.
Nothing is downloaded again: all servers on this PC share the server release, the resource pack,
MongoDB and Java. A further server is a small folder in `~/.local/share/gclauncher/servers/`
(about 100 KB) whose `config.json` points at the shared files, and it keeps its accounts and
world in a database of its own in the same MongoDB. One of them runs at a time; starting
another stops the running one first. Removing a further server deletes its folder; its database
stays.

### Android game data

The [Android app](https://github.com/propanisen/Grasscutter-Android) downloads about 78 GB of
game data after the first login. If you have these files in a folder (see the
[mirror guide](https://github.com/propanisen/Grasscutter/blob/main/tools/android-mirror-7.2.0/README.md)),
choose it in the setup assistant or under *Settings → Local server → Android data*; phones then
download from this PC. When the local server starts, the launcher sets `server.http.mirrorPath`
in its `config.json` and, because phones cannot reach `127.0.0.1`, also sets the access
addresses to this PC's address in your network (only where they are still `127.0.0.1` or were
set by the launcher before). Phones must reach this PC: open TCP `8088` and UDP `22101` in the
firewall.

The launcher checks the folder before using it:
- It must hold `client_game_res` and `client_design_data` with the file lists of the mirror guide;
  any other folder is refused. If you pick one of these two sub-folders, it names the folder above.
- Every listed file must be there with the right size. Missing parts (e.g. the game data, which
  only comes from Waydroid) or files are shown; such a folder can still be used, but phones can
  only download what is there.
- Only file sizes are read, so the check takes well under a second even for the full 78 GB.

### The first start is slower

The very first time, things take longer than later on. That is normal, not a bug:

- The server takes about 10 seconds to start, and the first time also writes its default
  `config.json`.
- The first time a player enters the world, the server loads the world's scripts (about half a
  minute) and saves a map of the world to `cache/`. Later logins reuse it.
- A new account goes through character creation and the intro first.
- The game's own loading screen can take about a minute when the game is on a hard disk. Once its
  files are cached in memory, the next login in the same session takes seconds.

### Backup and moving to another PC

*Settings → Local server → Back up database…* saves the accounts, characters and the server's
`config.json` as one zip file (stop the local server first). *Restore backup…* puts them back;
the database it replaces is kept next to it (`mongodb-data.before-restore-<time>`). To move,
back up on the old PC, set up the local server on the new one (Linux or Windows) and restore.
A MongoDB that you run yourself is backed up with its own tools (`mongodump`).

## How it works

The game is a Windows build, so it runs under Proton. Current versions try to load a
kernel-level anti-cheat driver on Linux and exit; dwproton plus the right environment let the
game fetch its security config normally instead. The patch
([hk4e-patch-universal](https://github.com/propanisen/hk4e-patch-universal)) loads in place of
the game's `Astrolabe.dll` and redirects the game's dispatch, login and SDK traffic to your
server, swapping in your server's RSA keys so the client trusts it. GCLauncher wires these
together, keeps the swap temporary, and never stores anything server-specific in the DLL.

## Account pages

**Register now** and **Forgot password** in the login window open a web page in the game's
built-in browser, a separate program that the patch does not reach. Left alone it would load
HoYoverse's account site. While the game runs, GCLauncher points that browser at a small proxy
inside the launcher, and the proxy answers HoYoverse's account pages with your server's own
account page (register, change password, delete account). Nothing goes to HoYoverse; other
addresses pass through unchanged.

- It needs no admin rights and touches nothing outside the game's Wine prefix: the proxy setting
  and a local certificate are written into the prefix's registry when you press **Start Game** and
  removed when the game closes (or on the next launcher start after a crash).
- The certificate is made on your machine
  (`~/.local/share/gclauncher/browser-ca`) and is only valid for HoYoverse's domains.
- On the very first launch the launcher creates the Wine prefix before the game starts
  (*Preparing Wine (first start only)…*, about 15 seconds), so the redirect works right away.
- The game's browser keeps pages in a cache and would show HoYoverse's saved page without asking
  the network. GCLauncher empties that cache (only the cache; logins and settings stay) when the
  game starts and closes. **☰ → Clear in-game browser cache** does it by hand.
- Turn it off under *Settings → Game → Account pages*. The proxy's log is
  `~/.local/state/gclauncher/browser-proxy.log`.
- Needs a server with the account page (Grasscutter 7.2.0 from v7.2.0-26 on).

## Credits

- [Grasscutter](https://github.com/Grasscutters/Grasscutter) and its forks
  [propanisen/Grasscutter](https://github.com/propanisen/Grasscutter) and
  [AstaPS](https://github.com/MeChen618/AstaPS) — the server.
- [hk4e-patch-universal](https://github.com/propanisen/hk4e-patch-universal), continued from
  work by [xeondev](https://git.xeondev.com/reversedrooms/hk4e-patch), oureveryday, KitsukiDev
  and capyb2222 — the client patch.
- [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher) and
  [dwproton](https://dawn.wine/dawn-winery/dwproton) — running the game on Linux.
- [xsobhi/genshin-7.1-linux-fix](https://github.com/xsobhi/genshin-7.1-linux-fix) — the
  analysis behind the anti-cheat/timeout workaround.

The logo (a lawn mower: a grass cutter), the default night-meadow background and the icons are
original and ship under the project's license. No game assets are included: the game icon on
the server tiles is read at run time from your own `GenshinImpact.exe`, and the changing
backgrounds are loaded from [Konachan](https://konachan.net) at run time and belong to their
artists; neither is part of the launcher.

## License

[GPL-3.0-or-later](LICENSE).
