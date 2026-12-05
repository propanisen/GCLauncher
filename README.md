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
4. Create an account on your server's console (`account create <name>`), press **Launch**, and
   log in with that name and any password.

The main window shows:

- **News** — the latest releases of the server and of the launcher; click one to read it on
  GitHub. It shows the last list it got when GitHub cannot be reached.
- **Status** — the selected server (online, ping, game version, players), the game folder, the
  patch and the Proton build. ＋ and ✎ next to the server list add or edit a server directly.
- **☰ next to Launch** — quick actions: update the patch, restore the original game files after
  a crash, download or update dwproton, and open the game folder, game log, Wine prefix or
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
