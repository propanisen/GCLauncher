# Building the client patch (`ext.dll`)

GCLauncher needs the client patch from
[propanisen/hk4e-patch-universal](https://github.com/propanisen/hk4e-patch-universal).
The patch is a single Windows DLL (`ext.dll`). It is **not** server-specific: the same
file works for any server, and GCLauncher tells it which server to use at launch time.

You only need to build it once. Point GCLauncher at the result under
**Settings → Patch file**, with **Patch source** set to `file`.

## Why it isn't bundled

The patch is GPL-licensed source, built from a separate repository. Shipping a prebuilt
binary here would mean distributing it without its build chain, so GCLauncher expects you
to supply the DLL. Building it is a single command in a throwaway container.

## Build with a container (recommended)

Needs `podman` (preinstalled on Bazzite/Fedora Atomic) or `docker`. The `/opt/rust`
paths make the build **reproducible** — the resulting `ext.dll` is byte-identical to the
one the patch repo's CI produces, so you can compare checksums.

```sh
git clone https://github.com/propanisen/hk4e-patch-universal.git
cd hk4e-patch-universal

podman run --rm -v "$PWD:/src:Z" -w /src \
  -e RUSTUP_HOME=/opt/rust/rustup -e CARGO_HOME=/opt/rust/cargo debian:13 bash -c \
  'apt-get update -qq && apt-get install -y -qq mingw-w64 curl git >/dev/null &&
   curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain none &&
   git config --global --add safe.directory /src && PATH=/opt/rust/cargo/bin:$PATH ./build.sh'
```

The DLL lands in `dist/ext.dll`, next to `dist/SHA256SUMS`.

## Build with a local toolchain

With Rust and `mingw-w64` installed:

```sh
rustup target add x86_64-pc-windows-gnu
./build.sh          # writes dist/ext.dll
```

## Point GCLauncher at it

1. Open **Settings**.
2. Set **Patch source** to `file`.
3. Set **Patch file** to the `dist/ext.dll` you just built.

GCLauncher shows the DLL's SHA-256 so you can confirm it matches the patch repo's
`SHA256SUMS`.

## Keys for custom servers

The patch embeds the default Grasscutter RSA keys, which fit almost every server
(AstaPS included). If your server uses custom keys, drop the matching files next to
`GenshinImpact.exe` instead of rebuilding — see the patch repo's README
(`hk4e-patch-server_public_key.bin`, `hk4e-patch-sdk_public_key.xml`).
