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
  on this PC) and the patch in a few clicks.
- **Server profiles** — store several servers (`host:port`) in a plain `config.ini`; see each
  one's live status, ping and game version.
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
- **Themes** — your own background image and an accent colour for the buttons.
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

On the first start a **setup assistant** walks you through everything:

1. **Game** — it searches your home folder, mounted drives and Wine prefixes for
   `GenshinImpact.exe` (network shares are skipped) and shows what it found with the game
   version. Pick one or choose the folder yourself.
2. **Server** — either *I have a server*: enter its address and port (Grasscutter's default is
   `8088`) and test the connection; or *Set up a server on this PC*: **Download everything**
   fetches the server, resources, MongoDB and, if needed, Java (see [Local server](#local-server)).
3. **Patch** — the checksum-verified release (recommended) or your own `ext.dll`
   ([docs/build-patch.md](docs/build-patch.md)).
4. **Finish** saves it all. Press **Launch**; in the login window, **Register now** creates an
   account on your server, then log in with it. The launcher never asks for your login.

Run the assistant again any time from *Settings → General*. Everything it sets can also be
changed one by one under ⚙.

The main window shows:

- **News** — the latest releases of the server, the Android app and the launcher (for a project
  without releases, its latest commits); click one to read it on GitHub. It shows the last list
  it got when GitHub cannot be reached.
- **Status** — the selected server (online, ping, game version, players), the game folder, the
  patch and the Proton build, plus the active profile and the local server when you use them.
  ＋ and ✎ next to the server list add or edit a server directly.
- **Side bar** — open the game folder, the game log, and the server's account page in your
  browser (create an account, change the password).
- **☰ next to Launch** — quick actions: update the patch, restore the original game files after
  a crash, download or update dwproton, clear the in-game browser cache, switch the profile,
  open the account page, start or stop the local server, and open the game folder, logs, Wine
  prefix or config folder.

Every setting is behind the ⚙ button: *General* (background, accent colour), *Game*,
*Profiles*, *Servers*, *Local server*, *Compatibility* (Proton), *Patch* and *About*.

### Profiles

A profile stores the game folder, Wine prefix, Proton, patch source, selected server and the
account-page setting. Create one under *Settings → Profiles → Save current as new…*, switch with
**☰ → Profile**. Whatever you change goes into the active profile. Background, accent colour and
the local server are the same for every profile.

## Local server

For playing without a separate server machine, *Settings → Local server* sets one up on this PC:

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

Then **☰ → Start local server**: it starts MongoDB, then the server. The launcher adds a server entry *This PC* (`127.0.0.1:8088`),
selects it, and Launch turns on once the server answers (the first start takes a minute). Closing
the launcher stops the server cleanly (it saves), then MongoDB. *Start the local server when the launcher opens* does it
automatically. **☰ → Open local server log** shows the server's `logs/latest.log`.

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
  and a local certificate are written into the prefix's registry when you press **Launch** and
  removed when the game closes (or on the next launcher start after a crash).
- The certificate is made on your machine
  (`~/.local/share/gclauncher/browser-ca`) and is only valid for HoYoverse's domains.
- The very first launch creates the Wine prefix, so the redirect works from the second launch on.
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

The default background, an illustration by andsproject
(Pixabay image 8435340), comes from [Pixabay](https://pixabay.com/) and is used under the
[Pixabay Content License](https://pixabay.com/service/license-summary/), not under the GPL. The
icons are original and ship under the project's license. No game assets are included.

## License

[GPL-3.0-or-later](LICENSE).
