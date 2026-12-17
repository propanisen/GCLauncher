# Account pages

[← Back to the README](../README.md)

**Register now** and **Forgot password** in the login window open a web page in the game's
built-in browser, a separate program that the patch does not reach. Left alone it would load
HoYoverse's account site. While the game runs, GCLauncher points that browser at a small proxy
inside the launcher, and the proxy answers HoYoverse's account pages with your server's own
account page (register, change password, delete account). Nothing goes to HoYoverse; other
addresses pass through unchanged.

- On Linux it needs no admin rights and touches nothing outside the game's Wine prefix: the proxy setting
  and a local certificate are written into the prefix's registry when you press **Start Game** and
  removed when the game closes (or on the next launcher start after a crash). On Windows see
  [Windows](windows.md).
- The certificate is made on your machine
  (`~/.local/share/gclauncher/browser-ca`) and is only valid for HoYoverse's domains.
- On Linux, on the very first launch, the launcher creates the Wine prefix before the game starts
  (*Preparing Wine (first start only)…*, about 15 seconds), so the redirect works right away.
- The game's browser keeps pages in a cache and would show HoYoverse's saved page without asking
  the network. GCLauncher empties that cache (only the cache; logins and settings stay) when the
  game starts and closes. **☰ → Clear in-game browser cache** does it by hand.
- Turn it off under *Settings → Game → Account pages*. The proxy's log is
  `~/.local/state/gclauncher/browser-proxy.log`.
- Needs a server with the account page (Grasscutter 7.2.0 from v7.2.0-26 on, and every 7.3.0 release).
