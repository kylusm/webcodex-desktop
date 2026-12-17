# WebCodex Desktop — Ubuntu and Debian `.deb` dogfood builder

An independent packaging repository for building local Linux `.deb` packages from the upstream [WebCodex](https://github.com/yyjeqhc/webcodex) source tree.

Supported build targets:

- Ubuntu 24.04: `ubuntu24.04` packages.
- Debian 13 (Trixie), CI pinned to the Debian 13.8 image: `debian13` packages.

This repository does **not** fork or modify upstream WebCodex. The build script checks out an upstream ref, builds the CLI, Server, Runner, and Tauri Desktop from that same clean commit, verifies each executable's embedded build identity, and creates a small Debian package.

> **Dogfood package, not an official release.** This `.deb` is intended for local preview and testing. It does not run the upstream verified unified-installer transaction, migrate an existing Environment, install or manage systemd services, or claim native install/upgrade/reboot acceptance. Keep backups of any existing WebCodex environment before experimenting with a different build.

## Build host requirements

Supported native architectures:

- `amd64` (`x86_64`)
- `arm64` (`aarch64`)

Install native dependencies on either supported build host:

```bash
sudo apt update
sudo apt install -y \
  build-essential pkg-config libssl-dev libgtk-3-dev \
  libwebkit2gtk-4.1-dev libayatana-appindicator3-dev \
  librsvg2-dev libxdo-dev patchelf dpkg-dev git curl python3
```

Install Node.js 22 (when it is not already installed):

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
```

Install Rust with rustup if needed:

```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
source "$HOME/.cargo/env"
```

The script selects the stable Rust toolchain and requires Node.js 22.

## Build

```bash
git clone https://github.com/kylusm/webcodex-desktop.git
cd webcodex-desktop
bash ./scripts/build-deb.sh
```

The builder detects the build host and emits a distro-specific package. Debian 13 builds are tagged `debian13`; Ubuntu 24.04 builds are tagged `ubuntu24.04`. Build each package on its intended distribution. In particular, do not install the Debian 13 package on Ubuntu or older Debian releases.

By default the builder checks out the upstream release tag `v0.5.2` from `yyjeqhc/webcodex`. This keeps the package version and source commit reproducible. To build another upstream branch or tag:

```bash
UPSTREAM_REF=v0.5.2 bash ./scripts/build-deb.sh
```

The builder creates a temporary clean upstream checkout and deletes it on exit. Set `KEEP_WORKDIR=1` to retain that checkout and its build output for debugging.

The package, checksum, and build metadata are written to `dist/`:

```text
dist/webcodex-desktop-<version>-<distribution>-<arch>.deb
dist/webcodex-desktop-<version>-<distribution>-<arch>.deb.sha256
dist/webcodex-desktop-<version>-<distribution>-<arch>.deb.json
```

The package includes the native Desktop executable plus the matching CLI, Server, and Runner from the exact same source commit. It installs a launcher in the application menu and provides the CLI/runtime commands on `PATH`.

## Install and remove

Use the package built for your distribution:

```bash
cd dist
sha256sum -c ./*.sha256
sudo apt install ./webcodex-desktop-*.deb
```

Launch **WebCodex Desktop** from the application menu, or run:

```bash
webcodex-desktop
```

Remove the dogfood package:

```bash
sudo apt remove webcodex-desktop-dogfood
```

The package does not remove user data under your home directory.

## GitHub Actions

`.github/workflows/build-deb.yml` builds native `amd64` and `arm64` packages for both targets:

- Ubuntu 24.04 on Ubuntu hosted runners;
- Debian 13.8 in the official `debian:13.8` container image;
- daily against the pinned upstream `v0.5.2` release tag;
- on manual dispatch, with an optional branch/tag/ref;
- when the builder repository itself changes on `main`.

Each successful run uploads the `.deb`, SHA256 sidecar, and JSON build metadata as a GitHub Actions artifact (14-day retention). It does not create a GitHub Release or present a development package as an official upstream release.

## Relationship to upstream packaging

Upstream already maintains `scripts/package_unified_installer.py` for verified release installers. That path requires a source manifest and release provenance, and belongs to the official release/update transaction. This repository intentionally uses a separate minimal dogfood package layout so local experimentation does not bypass or impersonate that trust model.

Useful upstream references:

- [Desktop development guide](https://github.com/yyjeqhc/webcodex/blob/main/docs/DESKTOP_DEVELOPMENT.zh-CN.md)
- [Unified installation guide](https://github.com/yyjeqhc/webcodex/blob/main/docs/unified-installation.zh-CN.md)
- [Deployment validation matrix](https://github.com/yyjeqhc/webcodex/blob/main/docs/unified-deployment-validation.md)
