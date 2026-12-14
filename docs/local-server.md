# Local server: a server on this PC

[← Back to the README](../README.md)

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
launcher stops the server cleanly (it saves), then MongoDB. The launcher never starts a server on
its own; you always start it yourself. **☰ → Open local server log** shows the server's
`logs/latest.log`.

## Several servers on this PC

**＋ → New server on this PC** makes another one, for example a second world to try something.
Nothing is downloaded again: all servers on this PC share the server release, the resource pack,
MongoDB and Java. A further server is a small folder in `~/.local/share/gclauncher/servers/`
(about 100 KB) whose `config.json` points at the shared files, and it keeps its accounts and
world in a database of its own in the same MongoDB. One of them runs at a time; starting
another stops the running one first. Removing a further server deletes its folder; its database
stays.

## Android game data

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
