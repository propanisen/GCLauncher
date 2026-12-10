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

1. **Server** — press **Add server** (or ＋ next to the server list), enter your server's host/IP and
   dispatch port (Grasscutter's default is `8088`).
2. **Game** — press **Set game folder** (it opens *Settings → Game*) and pick the folder that
   contains `GenshinImpact.exe`.
3. **Patch** — leave *Settings → Patch* on *Verified release* to download a checksum-verified
   build, or build `ext.dll` yourself ([docs/build-patch.md](docs/build-patch.md)) and choose
   *Local file*.
4. Press **Launch**. In the login window, **Register now** creates an account on your server
   (or create one on the server console with `account create <name>`), then log in with it.

The main window shows:

- **News** — the latest releases of the server, the Android app and the launcher (for a project
  without releases, its latest commits); click one to read it on GitHub. It shows the last list it got when GitHub cannot be reached.
- **Status** — the selected server (online, ping, game version, players), the game folder, the
  patch and the Proton build. ＋ and ✎ next to the server list add or edit a server directly.
- **☰ next to Launch** — quick actions: update the patch, restore the original game files after
  a crash, download or update dwproton, clear the in-game browser cache, and open the game folder, game log, Wine prefix or
  config folder.

Every setting is behind the ⚙ button.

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
