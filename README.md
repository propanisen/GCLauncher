<div align="center">

# GCLauncher

**A launcher for Grasscutter-based private servers of the anime game with the emergency food, for Linux and Windows.**

Pick a server, press play. GCLauncher starts the game (through Proton on Linux, directly on
Windows), swaps in the client patch for the duration of a session, and restores the original
files afterwards — your game folder is never left modified.

**Works with the anime game 7.3.0 and 7.2.0.** The launcher reads your client's version, warns if
it does not match the server's, and fetches the client patch release made for that version
(v0.3.0 for 7.2.0, the newest one for 7.3.0). Like the server, it follows 7.3.0 for now and only
every second or third game version after it. **Back up your game folder**: the official launcher
updates the game, and a newer client cannot connect.

<img src="docs/screenshot.png" width="760" alt="GCLauncher main window">
<br>
<img src="docs/settings.png" width="560" alt="GCLauncher settings">

</div>

> [!NOTE]
> Running the game on Linux relies on third-party tooling and can break with any game update.

## What it does

- **Setup assistant** — finds the game, sets up the server (yours or one on this PC) and the patch
  on the first start ([guide](docs/guide.md)).
- **One-click play** — through [umu](https://github.com/Open-Wine-Components/umu-launcher) and
  [dwproton](https://dawn.wine/dawn-winery/dwproton) on Linux, directly on Windows.
- **Safe patching** — the checksum-verified patch is in the game folder only while the game runs;
  an interrupted session is repaired on the next start.
- **Mods** — browse [GameBanana](https://gamebanana.com/games/8552) by section, with its best
  mods of the week, install with one click and switch mods on and off. The launcher sets up XXMI with GIMI for you ([mods](docs/mods.md)).
- **Local server** — download, update, start and stop one or more servers on this PC, each with its own
  game version and save, with MongoDB, Java and backups ([local server](docs/local-server.md)).
- **Account pages on your server** — **Register now** and **Forgot password** in the login window
  open your server's page ([account pages](docs/account-pages.md)).
- **Also** — several saved servers with their status, profiles, news, changing backgrounds,
  15 languages and self-updates.

## Requirements

- **Linux:** a desktop with Vulkan drivers (tested on Bazzite / NVIDIA) and
  [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher) (`umu-run`). dwproton is
  downloaded if it is missing.
- **Windows:** Windows 10 or 11 (64-bit), nothing else to install.
- The files of the **anime game 7.3.0** (or 7.2.0), the folder with `GenshinImpact.exe`. The launcher does not
  download the game.
- A Grasscutter-based server for the same version, such as
  [propanisen/Grasscutter](https://github.com/propanisen/Grasscutter) or
  [AstaPS](https://github.com/MeChen618/AstaPS). The launcher can also set one up on this PC.

## Install

Get the newest version from the [releases page](https://github.com/propanisen/GCLauncher/releases):

| System | File | |
|---|---|---|
| Linux | `GCLauncher-x86_64.AppImage` | make it executable (`chmod +x`) and start it |
| Windows | `GCLauncher-Setup-x64.exe` | recommended; installs for your user, no admin rights |
| Windows | `GCLauncher-windows-x64-portable.exe` | no installation; keeps its data next to itself |

The Windows files are not signed, so SmartScreen may warn the first time (*More info → Run anyway*).
All three update themselves. More about [Windows](docs/windows.md).

<details>
<summary>From source</summary>

```sh
git clone https://github.com/propanisen/GCLauncher.git
cd GCLauncher
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/gclauncher
```

</details>

## Documentation

| Page | What is in it |
|---|---|
| [Using the launcher](docs/guide.md) | setup assistant, main window, settings, profiles |
| [Mods](docs/mods.md) | XXMI and GIMI, GameBanana, your own archives |
| [Local server](docs/local-server.md) | a server on this PC, several servers, Android data, backups |
| [Windows](docs/windows.md) | installer and portable version, folders, admin rights |
| [Account pages](docs/account-pages.md) | how registration opens your server's page |
| [Building the patch](docs/build-patch.md) | making `ext.dll` yourself |

## How it works

On Linux the game, a Windows build, runs under Proton. Current versions try to load a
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
- [Cultivation](https://github.com/Grasscutters/Cultivation) — the model for the GameBanana mods
  (folder layout, `DISABLED_` switch and `modinfo.json`).
- [xsobhi/genshin-7.1-linux-fix](https://github.com/xsobhi/genshin-7.1-linux-fix) — the
  analysis behind the anti-cheat/timeout workaround.

The logo (a lawn mower: a grass cutter), the default night-meadow background and the icons are
original and ship under the project's license. No game assets are included: the game icon on
the server tiles is read at run time from your own `GenshinImpact.exe`, and the changing
backgrounds are loaded from [Konachan](https://konachan.net) at run time and belong to their
artists; neither is part of the launcher. Mods and their preview pictures come from GameBanana
at run time and belong to their authors.

## License

[GPL-3.0-or-later](LICENSE).

---

Unofficial fan project, not affiliated with HoYoverse. Never use the login of your official account
on a private server.
