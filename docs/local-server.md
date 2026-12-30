# Local server: a server on this PC

[← Back to the README](../README.md)

For playing without a separate server machine, the setup assistant, **＋ → New server on this
PC** or *Settings → Local server* set one up on this PC. Each download shows a progress bar:

1. **Grasscutter server**: the newest [Grasscutter](https://github.com/propanisen/Grasscutter)
   release for the chosen game version, checked against its SHA-256.
2. **Resource pack** for that version (about 500 MB to download, 3 GB on disk). With `git`
   installed it is cloned, so later updates are small; without git the zip is downloaded.
3. **MongoDB**: the launcher fetches MongoDB Community Server 8.0 for your system straight from
   mongodb.com (checksum-verified, about 100 MB) into `~/.local/share/gclauncher/mongodb`.
   Nothing is installed system-wide and no admin rights are needed. It only runs while the local
   server runs and only listens on this PC; the database lives in
   `~/.local/share/gclauncher/mongodb-data` and survives updates. If a MongoDB already runs on
   port 27017, the launcher uses that one and needs no download.
4. **Java**: the launcher fetches Java 21 (Eclipse Temurin JRE, about 50 MB) from adoptium.net,
   checksum-verified, into `~/.local/share/gclauncher/java`. Not needed if Java 21 or newer is
   already installed; the launcher prefers that one. The *Check* section says what is still
   missing.

Then select its tile and press **Start server**, or **Start** in the *This PC* line of the status
card (or **☰ → Start local server**): it starts MongoDB, then the server. While it starts, the
*This PC* line shows the step it is at (Java, loading game data, login and game server) and the
time so far, and the big button says *Server is starting…*. The launcher asks the server every
second during this time, so **Start Game** turns on as soon as it answers. **Stop** in the same
line stops it again; if it ends with an error, the line turns red with a link to its log. Closing the
launcher stops the server cleanly (it saves), then MongoDB. The launcher never starts a server on
its own; you always start it yourself. **☰ → Open local server log** shows the server's
`logs/latest.log`.

## A new server: game version and save

**＋ → New server on this PC** asks for a name and two things:

- **Game version** (7.3.0 or 7.2.0). The version of your game folder is preselected. A server only
  works with a game of the same version; for the other one you need a second game folder, which a
  [profile](guide.md) can switch to. Each version has its own server files and its own resource
  pack (about 3 GB), used by all servers of that version.
- **Accounts and world**: *New, empty* is preselected. Saves already on this PC can be **copied**
  (the original stays) or **continued** (the same accounts and world, also for several servers).
  A save that was used with a newer game version cannot be opened by an older server, so it is not
  offered.

One server runs at a time; starting another stops the running one first. Each server has a small
folder in `~/.local/share/gclauncher/servers/` with its `config.json` and logs; its save is a
database of its own in MongoDB. The files of further game versions are in
`~/.local/share/gclauncher/versions/`.

**Removing** a server asks: *Keep the save* leaves accounts and world for a later server, *Delete
everything* deletes them for good.

## Updates and upgrades

The launcher does both itself; this also works for releases from before the server had its own
`ServerUpdate` script. If something is newer, an **Update** button appears in the *This PC* line.
It (or **☰ → Update local server…**) lists each part, what is installed and what is newer: the
server, its `data/` folder, the resource pack, and MongoDB and Java where the launcher downloaded
them. A running local server is stopped for that and started again.

- **Update now** stays within the game version (`v7.3.0-8` → `v7.3.0-9`).
- **Upgrade to …** moves this server to a newer game version. The window lists what must be there
  first, because a device with another game version cannot connect: the new game on this PC, and
  for Android phones the app and the [Android data](#android-game-data) of that version. It is off
  until the game folder has the new version. A copy of accounts and world is kept first and can be
  chosen for a new server of the old version. Other servers stay on their version.
- `config.json`, the save, `plugins/` and keys stay as they are.
- The old jar and every replaced file go to `backups/<date>-before-<release>/` in the server
  folder. Each backup holds a jar of about 90 MB; delete old ones when you no longer need them.
- Files in `data/` that you changed stay; the new version is saved next to them as `<name>.new`.
- A resource pack you put there yourself (neither cloned nor downloaded by the launcher) is left
  alone.

## Android game data

The [Android app](https://github.com/propanisen/Grasscutter-Android) downloads about 78 GB of
game data after the first login. If you have these files in a folder (see the
[mirror guide](https://github.com/propanisen/Grasscutter-Android/blob/main/server-mirror/README.md)),
choose it in the setup assistant or under *Settings → Local server → Android data*; phones then
download from this PC. When the local server starts, the launcher sets `server.http.mirrorPath`
in its `config.json` and, because phones cannot reach `127.0.0.1`, also sets the access
addresses to this PC's address in your network (only where they are still `127.0.0.1` or were
set by the launcher before). Phones must reach this PC: open TCP `8088` and UDP `22101` in the
firewall.

The folder can also, or only, hold the
[hotfix of the Windows game](https://github.com/propanisen/Grasscutter/blob/main/docs/setup.md#windows-hotfix-data).
A folder you choose in the launcher always wins. Without one the launcher leaves a `mirrorPath`
that you put into `config.json` yourself as it is (since 0.11.6).

The launcher checks the folder before using it:
- It must hold `client_game_res` and `client_design_data` with the file lists of the mirror guide;
  a folder with only a Windows hotfix is accepted too, any other folder is refused. If you pick one of these two sub-folders, it names the folder above.
- Every listed file must be there with the right size. Missing parts (e.g. the game data, which
  only comes from Waydroid) or files are shown; such a folder can still be used, but phones can
  only download what is there.
- Only file sizes are read, so the check takes well under a second even for the full 78 GB.

## Windows hotfix

After a release the official servers hand out extra data on top of the installed game (about
750 MB for 7.3.0). This is optional: the server runs without it, and so far it fixed no known bug.
If you play alone, sharing it brings you nothing, because your own game already has the download.

To hand it out to other players of your server, as long as the official servers still run this
game version:

1. Turn off the patch and the mods, start the game, log in to the official server and wait until
   the download has finished. Close the game.
2. Stop the local server, then click *Settings → Local server → Windows hotfix → Share the
   hotfix*.
3. Save the settings and start the local server.

The launcher copies the files into the Android data folder if you chose one, else into the
`mirrorPath` of your `config.json`, else into a folder of its own. *Turn off* stops handing the
hotfix out; the copied files stay. If no download folder is set when the server starts, the hotfix
is turned off by itself, because the game would stop with error -9107. After a new official
hotfix, do the steps again. If phones play on your server too, their data must be in the same
folder.

## Level editor

"My Miliastra Wonderland" needs the official Miliastra Sandbox. When you play on a server on this PC,
the launcher tells it to load the package (about 550 MB) from the official address once. From then
on your server offers it to everyone who plays on it. This needs Grasscutter v7.3.0-17 or newer.

The official address only offers the package for the current game version. If it is gone there, put
the zip file into `data/editor/` in the server folder yourself, its name does not matter. Keep a copy
of that file.

## The first start is slower

The very first time, things take longer than later on. That is normal, not a bug:

- The server takes about 10 seconds to start, and the first time also writes its default
  `config.json`.
- The first time a player enters the world, the server loads the world's scripts (about half a
  minute) and saves a map of the world to `cache/`. Later logins reuse it.
- A new account goes through character creation and the intro first.
- The game's own loading screen can take about a minute when the game is on a hard disk. Once its
  files are cached in memory, the next login in the same session takes seconds.

## Backup and moving to another PC

*Settings → Local server → Back up database…* saves the accounts, characters and the server's
`config.json` as one zip file (stop the local server first). *Restore backup…* puts them back;
the database it replaces is kept next to it (`mongodb-data.before-restore-<time>`). To move,
back up on the old PC, set up the local server on the new one (Linux or Windows) and restore.
A MongoDB that you run yourself is backed up with its own tools (`mongodump`).
