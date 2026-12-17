#!/usr/bin/env bash
set -Eeuo pipefail

# Build one cross-distro Linux .deb on Ubuntu 24.04 for Ubuntu 24.04 and Debian 13.
# This is a dogfood package, not the upstream verified unified installer.

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
UPSTREAM_URL="${UPSTREAM_URL:-https://github.com/yyjeqhc/webcodex.git}"
UPSTREAM_REF="${UPSTREAM_REF:-v0.5.2}"
DIST_DIR="${DIST_DIR:-$ROOT_DIR/dist}"
KEEP_WORKDIR="${KEEP_WORKDIR:-0}"

# Tauri 2.12 picks up the upstream Tao Wayland window-decoration fixes.
# Only the Desktop lockfile is updated; the CLI/Server/Runner lockfile stays pristine.
DESKTOP_TAURI_VERSION="${DESKTOP_TAURI_VERSION:-2.12.7}"
DESKTOP_TAURI_BUILD_VERSION="${DESKTOP_TAURI_BUILD_VERSION:-2.7.6}"
DESKTOP_TAO_VERSION="${DESKTOP_TAO_VERSION:-0.37.3}"
DESKTOP_WRY_VERSION="${DESKTOP_WRY_VERSION:-0.57.0}"

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '\n==> %s\n' "$*"; }

read -r OS_ID OS_VERSION_ID < <(. /etc/os-release && printf '%s %s\n' "$ID" "$VERSION_ID")
[[ "$OS_ID:$OS_VERSION_ID" == "ubuntu:24.04" ]] || fail "Build on Ubuntu 24.04 to keep the glibc baseline compatible with both Ubuntu 24.04 and Debian 13; found $OS_ID $OS_VERSION_ID."
# One package per architecture; validate the exact same artifact on both distros in CI.
DISTRO_TAG=linux

case "$(uname -m)" in
  x86_64) HOST_ARCH=x86_64; DEB_ARCH=amd64; RUST_TARGET=x86_64-unknown-linux-gnu ;;
  aarch64) HOST_ARCH=aarch64; DEB_ARCH=arm64; RUST_TARGET=aarch64-unknown-linux-gnu ;;
  *) fail "Unsupported host architecture: $(uname -m)" ;;
esac

command -v git >/dev/null || fail 'git is required.'
command -v rustup >/dev/null || fail 'rustup is required. Install Rust with https://rustup.rs.'
rustup toolchain install stable --profile minimal >/dev/null
export RUSTUP_TOOLCHAIN=stable
command -v cargo >/dev/null || fail 'Cargo is required.'
command -v rustc >/dev/null || fail 'rustc is required.'
command -v node >/dev/null || fail 'Node.js 22 is required.'
command -v npm >/dev/null || fail 'npm is required.'
command -v dpkg-deb >/dev/null || fail 'dpkg-deb is required (install dpkg-dev).'

NODE_MAJOR="$(node -p 'Number(process.versions.node.split(".")[0])')"
[[ "$NODE_MAJOR" == 22 ]] || fail "Node.js 22 is required; found $(node --version)."

for framework_version in \
  "$DESKTOP_TAURI_VERSION" \
  "$DESKTOP_TAURI_BUILD_VERSION" \
  "$DESKTOP_TAO_VERSION" \
  "$DESKTOP_WRY_VERSION"
do
  [[ "$framework_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "Invalid Desktop framework version: $framework_version"
done

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/webcodex-desktop-build.XXXXXX")"
cleanup() {
  if [[ "$KEEP_WORKDIR" == 1 ]]; then
    printf '\nBuild workspace retained at: %s\n' "$WORK_DIR"
  else
    rm -rf -- "$WORK_DIR"
  fi
}
trap cleanup EXIT

SOURCE_DIR="$WORK_DIR/webcodex"
log "Cloning upstream WebCodex ($UPSTREAM_REF)"
git clone --filter=blob:none --no-checkout "$UPSTREAM_URL" "$SOURCE_DIR"
git -C "$SOURCE_DIR" fetch --depth=1 origin "$UPSTREAM_REF"
git -C "$SOURCE_DIR" checkout --detach FETCH_HEAD

SOURCE_SHA="$(git -C "$SOURCE_DIR" rev-parse HEAD)"
BUILT_AT="$(git -C "$SOURCE_DIR" show -s --format=%ct HEAD)"
# Pin the exact shared identity expected by the package verifier. Without
# this override upstream intentionally embeds only a 12-character short SHA.
export WEBCODEX_GIT_COMMIT="$SOURCE_SHA"
export WEBCODEX_GIT_DIRTY=false
export WEBCODEX_BUILT_AT="$BUILT_AT"
VERSION="$(node -e 'const c=require(process.argv[1]); process.stdout.write(c.version)' "$SOURCE_DIR/apps/desktop/src-tauri/tauri.conf.json")"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+([+-][0-9A-Za-z.-]+)?$ ]] || fail "Unexpected Desktop version: $VERSION"

log "Installing JavaScript dependencies"
npm ci --prefix "$SOURCE_DIR/frontend"
npm ci --prefix "$SOURCE_DIR/apps/desktop"

log "Building WebCodex CLI, Server, and Runner"
(
  cd "$SOURCE_DIR"
  export WEBCODEX_BUILT_AT="$BUILT_AT"
  cargo build --locked --profile dogfood --target "$RUST_TARGET" \
    -p webcodex -p webcodex-cli -p webcodex-runner
)

TAURI_MANIFEST="$SOURCE_DIR/apps/desktop/src-tauri/Cargo.toml"
TAURI_LOCK="$SOURCE_DIR/apps/desktop/src-tauri/Cargo.lock"

log "Updating only the Desktop framework lockfile for the Linux window-decoration fix"
cargo update --manifest-path "$TAURI_MANIFEST" -p tauri --precise "$DESKTOP_TAURI_VERSION"
cargo update --manifest-path "$TAURI_MANIFEST" -p tauri-build --precise "$DESKTOP_TAURI_BUILD_VERSION"
cargo update --manifest-path "$TAURI_MANIFEST" -p tao --precise "$DESKTOP_TAO_VERSION"
cargo update --manifest-path "$TAURI_MANIFEST" -p wry --precise "$DESKTOP_WRY_VERSION"

python3 - "$TAURI_LOCK" \
  "$DESKTOP_TAURI_VERSION" "$DESKTOP_TAURI_BUILD_VERSION" \
  "$DESKTOP_TAO_VERSION" "$DESKTOP_WRY_VERSION" <<'PY'
import sys
import tomllib
from pathlib import Path

lock_path = Path(sys.argv[1])
expected = dict(zip(
    ("tauri", "tauri-build", "tao", "wry"),
    sys.argv[2:],
    strict=True,
))
with lock_path.open("rb") as stream:
    lock = tomllib.load(stream)
actual = {}
for package in lock.get("package", []):
    name = package.get("name")
    if name in expected:
        actual[name] = package.get("version")
mismatches = {
    name: (actual.get(name), version)
    for name, version in expected.items()
    if actual.get(name) != version
}
if mismatches:
    details = ", ".join(
        f"{name}: locked={found!r}, expected={wanted!r}"
        for name, (found, wanted) in mismatches.items()
    )
    raise SystemExit(f"Desktop framework lockfile verification failed: {details}")
print("Verified Desktop framework lockfile:", ", ".join(
    f"{name}={version}" for name, version in expected.items()
))
PY

log "Building Desktop frontend and Tauri application"
(
  cd "$SOURCE_DIR"
  npm run build --prefix apps/desktop
  export WEBCODEX_GIT_COMMIT="$SOURCE_SHA"
  # The Desktop-only Cargo.lock refresh is intentional and recorded as dirty.
  export WEBCODEX_GIT_DIRTY=true
  export WEBCODEX_BUILT_AT="$BUILT_AT"
  cargo build --locked --profile dogfood --target "$RUST_TARGET" \
    --manifest-path apps/desktop/src-tauri/Cargo.toml \
    --features tauri/custom-protocol
)

RUNTIME_BIN_DIR="$SOURCE_DIR/target/$RUST_TARGET/dogfood"
DESKTOP_BIN="$SOURCE_DIR/apps/desktop/src-tauri/target/$RUST_TARGET/dogfood/webcodex-desktop"
[[ -x "$RUNTIME_BIN_DIR/webcodex" ]] || fail 'Missing CLI binary after build.'
[[ -x "$RUNTIME_BIN_DIR/webcodex-server" ]] || fail 'Missing Server binary after build.'
[[ -x "$RUNTIME_BIN_DIR/webcodex-runner" ]] || fail 'Missing Runner binary after build.'
[[ -x "$DESKTOP_BIN" ]] || fail 'Missing Desktop binary after build.'

log 'Packaging a local dogfood .deb'
mkdir -p "$DIST_DIR"
python3 "$ROOT_DIR/scripts/package-local-deb.py" \
  --source-root "$SOURCE_DIR" \
  --runtime-bin-dir "$RUNTIME_BIN_DIR" \
  --desktop-bin "$DESKTOP_BIN" \
  --version "$VERSION" \
  --source-sha "$SOURCE_SHA" \
  --built-at "$BUILT_AT" \
  --deb-arch "$DEB_ARCH" \
  --distribution "$DISTRO_TAG" \
  --desktop-tauri-version "$DESKTOP_TAURI_VERSION" \
  --desktop-tauri-build-version "$DESKTOP_TAURI_BUILD_VERSION" \
  --desktop-tao-version "$DESKTOP_TAO_VERSION" \
  --desktop-wry-version "$DESKTOP_WRY_VERSION" \
  --output-dir "$DIST_DIR"

log 'Build complete'
printf 'Upstream commit: %s\n' "$SOURCE_SHA"
printf 'Package directory: %s\n' "$DIST_DIR"
printf 'Install with: sudo apt install %q\n' "$DIST_DIR/webcodex-desktop-${VERSION}-${DISTRO_TAG}-${DEB_ARCH}.deb"
