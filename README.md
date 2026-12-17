# WebCodex Desktop — Linux .deb builder (Ubuntu and Debian)

An independent packaging repository for building Linux .deb packages from the upstream [WebCodex](https://github.com/yyjeqhc/webcodex) source tree.

## Supported systems

One package is built per CPU architecture and is intended for both:

- Ubuntu 24.04 LTS
- Debian 13 (Trixie)

The package is **built once on Ubuntu 24.04** to keep the glibc baseline compatible with both supported systems. CI installs and checks that exact same .deb in clean Ubuntu 24.04 and Debian 13.8 containers; it does not compile a separate Debian variant.

Supported architectures:

- amd64 (x86_64)
- arm64 (aarch64)

This is a compatibility target for the two listed releases, not a promise that the package works on older Ubuntu/Debian versions or unrelated distributions.

## Source and Desktop framework

This repository does **not** fork or patch upstream WebCodex application source code. The build script checks out an exact upstream ref, builds the CLI, Server, and Runner using the upstream dependency lockfile, then updates only the Desktop Tauri lockfile to include the upstream Linux window-decoration fixes.

The Desktop framework overlay is pinned to Tauri 2.12.7, tauri-build 2.7.6, Tao 0.37.3, and Wry 0.57.0. The application source still comes from the selected upstream commit. The Desktop binary reports git_dirty: true because its dependency lockfile is intentionally refreshed; the CLI, Server, and Runner remain clean upstream builds and report git_dirty: false.

> **Independent dogfood packaging.** A GitHub Release published by this repository is a Linux package build maintained separately from upstream. It is not an official WebCodex upstream release and does not run the upstream verified unified-installer transaction, migrate an existing Environment, or install/manage systemd services. Back up any existing WebCodex environment before experimenting with a different build.

## Build host requirements

Build locally on Ubuntu 24.04 (native host architecture must match the target):

~~~bash
sudo apt update
sudo apt install -y \
  build-essential pkg-config libssl-dev libgtk-3-dev \
  libwebkit2gtk-4.1-dev libayatana-appindicator3-dev \
  librsvg2-dev libxdo-dev patchelf dpkg-dev git curl python3
~~~

Install Node.js 22 if needed:

~~~bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
~~~

Install Rust with rustup if needed:

~~~bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
source "$HOME/.cargo/env"
~~~

The script selects the stable Rust toolchain and requires Node.js 22.

## Build

~~~bash
git clone https://github.com/kylusm/webcodex-desktop.git
cd webcodex-desktop
bash ./scripts/build-deb.sh
~~~

The builder emits one distro-neutral package name per architecture:

~~~text
dist/webcodex-desktop-<version>-linux-<arch>.deb
dist/webcodex-desktop-<version>-linux-<arch>.deb.sha256
dist/webcodex-desktop-<version>-linux-<arch>.deb.json
~~~

By default the builder checks out the upstream release tag v0.5.2. To build another upstream branch or tag:

~~~bash
UPSTREAM_REF=v0.5.2 bash ./scripts/build-deb.sh
~~~

The builder creates a temporary upstream checkout and deletes it on exit. It refreshes only apps/desktop/src-tauri/Cargo.lock for the pinned Desktop framework versions before compiling Desktop; it does not patch application source files. Set KEEP_WORKDIR=1 to retain the checkout and build output for debugging. Framework versions can be overridden with DESKTOP_TAURI_VERSION, DESKTOP_TAURI_BUILD_VERSION, DESKTOP_TAO_VERSION, and DESKTOP_WRY_VERSION, but the lockfile verification requires those exact versions.

## Install

The same package is used on either supported distribution:

~~~bash
cd dist
sha256sum -c ./*.sha256
sudo apt install ./webcodex-desktop-*.deb
~~~

Launch **WebCodex Desktop** from the application menu, or run:

~~~bash
webcodex-desktop
~~~

Remove the local dogfood package:

~~~bash
sudo apt remove webcodex-desktop-dogfood
~~~

The package does not remove user data under your home directory.

## GitHub Actions and Releases

.github/workflows/build-deb.yml builds native amd64 and arm64 packages on Ubuntu 24.04 runners. For each architecture it:

1. Builds exactly one .deb on Ubuntu 24.04.
2. Installs and checks that same file in a clean Ubuntu 24.04 container.
3. Installs and checks that same file in a clean Debian 13.8 container.
4. Verifies the binary build identities, runtime libraries, package metadata, and SHA256 checksum.

Normal branch pushes, scheduled builds, and manual runs upload CI artifacts. Pushing a version tag matching v* runs the same matrix and, only after every build and both distro installation checks pass, automatically creates a GitHub Release with the amd64 and arm64 packages, checksum files, and JSON build metadata.

For a release tag such as v0.5.2, the build checks out the matching upstream tag v0.5.2. Do not create the tag until the Wayland/X11 regression build has passed real desktop testing.

## Wayland and X11 regression checks

CI verifies package installation and dynamic-library resolution, but cannot validate native title-bar hit testing because that depends on the desktop compositor/window manager. Before creating a release tag, test the package in real sessions on both Wayland and X11:

- Start WebCodex from a fresh launch and immediately test minimize, maximize, restore, resize, and close.
- Hide the window to the tray, reopen it, and repeat the button checks several times. The Wayland regression affects windows after a hidden-to-visible transition.
- Confirm the window receives focus when reopened, can be moved/resized normally, and does not lose keyboard or pointer input.
- Repeat the same checks under X11 to catch regressions in GTK/window-manager integration.
- Repeat cold launch, tray reopen, focus switching, minimize/restore, and close after a system reboot.

Record the session type with echo "$XDG_SESSION_TYPE". CI success is not a substitute for these compositor-level checks.

## Relationship to upstream packaging

Upstream maintains scripts/package_unified_installer.py for verified release installers. That path requires a source manifest and release provenance and belongs to the official release/update transaction. This repository intentionally keeps its Linux .deb layout separate from that installer so local packaging does not bypass or impersonate the upstream trust model.

Useful upstream references:

- [Desktop development guide](https://github.com/yyjeqhc/webcodex/blob/main/docs/DESKTOP_DEVELOPMENT.zh-CN.md)
- [Unified installation guide](https://github.com/yyjeqhc/webcodex/blob/main/docs/unified-installation.zh-CN.md)
- [Deployment validation matrix](https://github.com/yyjeqhc/webcodex/blob/main/docs/unified-deployment-validation.md)
