#!/usr/bin/env python3
"""Create a simple local dogfood .deb from four native WebCodex binaries.

This is not the upstream unified installer. It installs no services, does not
migrate an existing Environment, and has no maintainer scripts or upgrade
transaction. The three runtime executables are placed beside the Desktop
binary in WebCodex's expected webcodex-runtime/ layout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BINARIES = ("webcodex", "webcodex-server", "webcodex-runner")
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$")
SOURCE_RE = re.compile(r"^[0-9a-f]{40}$")
ARCHES = {
    "amd64": ("x86_64", "x86_64-unknown-linux-gnu"),
    "arm64": ("aarch64", "aarch64-unknown-linux-gnu"),
}


class PackageError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_build_info(path: Path) -> dict:
    try:
        result = subprocess.run(
            [str(path), "--build-info-json"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=15,
            text=True,
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PackageError(f"Could not inspect build identity for {path.name}") from exc
    if result.returncode != 0:
        raise PackageError(f"{path.name} --build-info-json failed: {result.stderr[-500:]}")
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise PackageError(f"{path.name} returned invalid build-info JSON") from exc
    if not isinstance(value, dict):
        raise PackageError(f"{path.name} build-info must be a JSON object")
    return value


def verify_binary(path: Path, name: str, args: argparse.Namespace, arch: str, target: str) -> dict:
    if path.is_symlink() or not path.is_file() or not os.access(path, os.X_OK) or path.stat().st_size == 0:
        raise PackageError(f"{name} must be a non-empty executable regular file")
    info = run_build_info(path)
    expected = {
        "binary": name,
        "version": args.version,
        "git_commit": args.source_sha,
        # The Desktop build deliberately carries a framework-only lockfile update.
        "git_dirty": name == "webcodex-desktop",
        "target": target,
        "architecture": arch,
    }
    mismatches = [key for key, value in expected.items() if info.get(key) != value]
    if mismatches:
        raise PackageError(f"{name} build identity mismatch in: {', '.join(mismatches)}")
    if info.get("environment_data_format") != 1:
        raise PackageError(f"{name} reports an unsupported Environment data format")
    built_at = info.get("built_at")
    if not isinstance(built_at, str) or not built_at.isdigit() or built_at != args.built_at:
        raise PackageError(f"{name} has no matching built_at identity")
    return info


def write_text(path: Path, value: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")
    path.chmod(mode)


def build(args: argparse.Namespace) -> tuple[Path, dict]:
    if not VERSION_RE.fullmatch(args.version):
        raise PackageError("Invalid package version")
    if not SOURCE_RE.fullmatch(args.source_sha):
        raise PackageError("source-sha must be a full 40-character Git commit SHA")
    if args.deb_arch not in ARCHES:
        raise PackageError("Only amd64 and arm64 Debian packages are supported")

    host_arch, target = ARCHES[args.deb_arch]
    if platform.machine() != host_arch:
        raise PackageError(f"Native build architecture mismatch: expected {host_arch}, got {platform.machine()}")

    source_root = args.source_root.resolve(strict=True)
    runtime_dir = args.runtime_bin_dir.resolve(strict=True)
    desktop_bin = args.desktop_bin.resolve(strict=True)
    if not source_root.is_dir() or not runtime_dir.is_dir():
        raise PackageError("Source and runtime paths must be directories")

    binaries = {name: runtime_dir / name for name in BINARIES}
    binaries["webcodex-desktop"] = desktop_bin
    build_info = {
        name: verify_binary(path, name, args, host_arch, target)
        for name, path in binaries.items()
    }

    icon_source = source_root / "apps/desktop/src-tauri/icons/128x128.png"
    if not icon_source.is_file():
        raise PackageError(f"Desktop icon is missing: {icon_source}")

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    package_name = f"webcodex-desktop-{args.version}-{args.distribution}-{args.deb_arch}.deb"
    output = output_dir / package_name
    output.unlink(missing_ok=True)
    output.with_name(output.name + ".sha256").unlink(missing_ok=True)
    output.with_name(output.name + ".json").unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(prefix="webcodex-deb-root-") as temp:
        root = Path(temp) / "root"
        lib_dir = root / "usr/lib/webcodex-desktop"
        packaged_runtime = lib_dir / "webcodex-runtime"
        packaged_runtime.mkdir(parents=True)

        shutil.copy2(desktop_bin, lib_dir / "webcodex-desktop")
        for name in BINARIES:
            shutil.copy2(binaries[name], packaged_runtime / name)
            (packaged_runtime / name).chmod(0o755)
        (lib_dir / "webcodex-desktop").chmod(0o755)

        (root / "usr/bin").mkdir(parents=True, exist_ok=True)
        os.symlink("../lib/webcodex-desktop/webcodex-desktop", root / "usr/bin/webcodex-desktop")
        for name in BINARIES:
            os.symlink(f"../lib/webcodex-desktop/webcodex-runtime/{name}", root / f"usr/bin/{name}")

        icon_target = root / "usr/share/icons/hicolor/128x128/apps/webcodex-desktop.png"
        icon_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(icon_source, icon_target)
        write_text(
            root / "usr/share/applications/webcodex-desktop.desktop",
            """[Desktop Entry]
Type=Application
Name=WebCodex Desktop
Comment=WebCodex native desktop application
Exec=webcodex-desktop
Icon=webcodex-desktop
Terminal=false
Categories=Development;Utility;
StartupWMClass=webcodex-desktop
""",
        )

        write_text(
            root / "DEBIAN/control",
            f"""Package: webcodex-desktop-dogfood
Version: {args.version}
Section: devel
Priority: optional
Architecture: {args.deb_arch}
Maintainer: WebCodex Desktop local build <noreply@github.com>
Depends: libwebkit2gtk-4.1-0, libgtk-3-0t64, libayatana-appindicator3-1, libxdo3
Description: WebCodex Desktop local dogfood build
 Native Desktop application and matching CLI, Server, and Runner binaries.
 This package is built from upstream source for local testing. It is not an
 official WebCodex release and does not manage persistent system services.
""",
        )

        result = subprocess.run(
            ["dpkg-deb", "--build", "--root-owner-group", str(root), str(output)],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if result.returncode != 0:
            raise PackageError(f"dpkg-deb failed: {result.stderr[-1000:]}")

    inspect = subprocess.run(
        ["dpkg-deb", "-f", str(output), "Package", "Version", "Architecture"],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    expected_fields = {
        "Package": "webcodex-desktop-dogfood",
        "Version": args.version,
        "Architecture": args.deb_arch,
    }
    actual_fields = {}
    for line in inspect.stdout.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            actual_fields[key.strip()] = value.strip()
    if inspect.returncode != 0 or any(actual_fields.get(key) != value for key, value in expected_fields.items()):
        raise PackageError("Generated .deb did not pass metadata verification")

    digest = sha256(output)
    (output.with_name(output.name + ".sha256")).write_text(f"{digest}  {output.name}\n", encoding="ascii")
    metadata = {
        "package": output.name,
        "sha256": digest,
        "version": args.version,
        "upstream_repository": "https://github.com/yyjeqhc/webcodex",
        "source_sha": args.source_sha,
        "source_built_at": args.built_at,
        "platform": args.distribution,
        "build_os": platform.freedesktop_os_release(),
        "build_baseline": "ubuntu-24.04",
        "supported_distributions": ["Ubuntu 24.04", "Debian 13 (Trixie)"],
        "architecture": args.deb_arch,
        "build_info": build_info,
        "desktop_framework": {
            "tauri": args.desktop_tauri_version,
            "tauri_build": args.desktop_tauri_build_version,
            "tao": args.desktop_tao_version,
            "wry": args.desktop_wry_version,
        },
        "package_scope": "local-dogfood-no-service-migration",
    }
    metadata_path = output.with_name(output.name + ".json")
    metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return output, metadata


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--runtime-bin-dir", type=Path, required=True)
    parser.add_argument("--desktop-bin", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--built-at", required=True)
    parser.add_argument("--deb-arch", choices=tuple(ARCHES), required=True)
    parser.add_argument("--distribution", choices=("linux",), required=True)
    parser.add_argument("--desktop-tauri-version", required=True)
    parser.add_argument("--desktop-tauri-build-version", required=True)
    parser.add_argument("--desktop-tao-version", required=True)
    parser.add_argument("--desktop-wry-version", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    try:
        package, metadata = build(parse_args())
    except (PackageError, OSError, ValueError) as exc:
        print(f"local .deb packaging failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"package": str(package), "sha256": metadata["sha256"], "source_sha": metadata["source_sha"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
