#!/usr/bin/env python3
"""
AkademiTrack build script: one script for macOS, Windows and Linux. Python 3.9+, stdlib only.

    python3 build.py                      # build for the current OS
    python3 build.py mac                  # .app + .zip (ad-hoc signed, no Apple account needed)
    python3 build.py mac --arch x64 --dmg  # for Intel Macs
    python3 build.py mac --sign "Developer ID Application: Name (TEAMID)" --notarize my-profile
    python3 build.py windows [--installer] # single AkademiTrack.exe (+ Inno Setup installer on Windows)
    python3 build.py linux [--appimage]    # single-file binary in a .tar.gz (+ AppImage)
    python3 build.py all                  # everything this OS can build

Output goes to dist/<version>/. Intermediate files go to artifacts/ (both git-ignored).

Why this is faster than the old scripts:
  - one `dotnet publish` per target (the old ones published twice) and no wiping of obj/,
    so repeat builds are incremental
  - no Velopack step, no interactive prompts, no symbols in release output
  - macOS signing runs in parallel, and notarization (optional) is a single submission
"""

from __future__ import annotations

import argparse
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT / "AkademiTrack.csproj"
ARTIFACTS = ROOT / "artifacts"
APP_NAME = "AkademiTrack"
BUNDLE_ID = "com.CyberBrothers.akademitrack"
MAC_ICON = ROOT / "Assets" / "AT-1024.icns"
LINUX_ICON = ROOT / "Assets" / "AT-1024.png"
ENTITLEMENTS = ROOT / "entitlements.plist"
WIDGET_PROJECT = ROOT / "AkademiTrack" / "AkademiTrack.xcodeproj"
WIDGET_ENTITLEMENTS = ROOT / "AkademiTrack" / "AkademiTrackWidgetExtension.entitlements"

IS_MAC = sys.platform == "darwin"
IS_WINDOWS = os.name == "nt"


# --------------------------------------------------------------------------- helpers

def log(msg: str) -> None:
    print(f"\n==> {msg}", flush=True)


def run(cmd: list[str | os.PathLike], **kwargs) -> None:
    printable = " ".join(str(c) for c in cmd)
    print(f"$ {printable}", flush=True)
    result = subprocess.run([str(c) for c in cmd], **kwargs)
    if result.returncode != 0:
        sys.exit(f"Command failed ({result.returncode}): {printable}")


def project_version() -> str:
    match = re.search(r"<Version>([^<]+)</Version>", PROJECT.read_text(encoding="utf-8-sig"))
    return match.group(1).strip() if match else "0.0.0"


def host_arch() -> str:
    machine = platform.machine().lower()
    return "arm64" if machine in ("arm64", "aarch64") else "x64"


def fresh_dir(path: Path) -> Path:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    return path


def publish(rid: str, version: str, args, single_file: bool) -> Path:
    """dotnet publish into artifacts/publish/<rid>. obj/ is kept, so repeat builds are incremental."""
    out = fresh_dir(ARTIFACTS / "publish" / rid)
    cmd = [
        "dotnet", "publish", PROJECT, "-nologo",
        "-c", "Release", "-r", rid, "--self-contained", "true", "-o", out,
        f"-p:Version={version}",
        "-p:DebugType=none", "-p:DebugSymbols=false",
        "-p:SatelliteResourceLanguages=en",
    ]
    if single_file:
        cmd += [
            "-p:PublishSingleFile=true",
            "-p:IncludeNativeLibrariesForSelfExtract=true",
            "-p:IncludeAllContentForSelfExtract=true",
            "-p:EnableCompressionInSingleFile=true",
        ]
    if args.r2r:
        cmd.append("-p:PublishReadyToRun=true")
    log(f"Publishing {rid}")
    run(cmd)
    return out


# --------------------------------------------------------------------------- macOS

MACHO_MAGICS = (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca")


def is_macho(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) in MACHO_MAGICS
    except OSError:
        return False


def write_info_plist(path: Path, version: str) -> None:
    info = {
        "CFBundleExecutable": APP_NAME,
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleVersion": version,
        "CFBundleShortVersionString": version,
        "CFBundlePackageType": "APPL",
        "CFBundleIconFile": "AppIcon.icns",
        "LSMinimumSystemVersion": "11.0",
        "LSApplicationCategoryType": "public.app-category.education",
        "NSHighResolutionCapable": True,
        "NSPrincipalClass": "NSApplication",
        "NSHumanReadableCopyright": f"© {date.today().year} CyberGutta and contributors. MIT License.",
    }
    with open(path, "wb") as f:
        plistlib.dump(info, f)


def build_widget(contents: Path) -> None:
    """Optional WidgetKit extension. Needs a development team set in the Xcode project."""
    log("Building widget extension (xcodebuild)")
    derived = ARTIFACTS / "widget"
    run(["xcodebuild", "-quiet", "-project", WIDGET_PROJECT, "-scheme", "AkademiTrackWidgetExtension",
         "-configuration", "Release", "-derivedDataPath", derived, "build"])
    appex = next(derived.glob("Build/Products/Release/*.appex"), None)
    if not appex:
        sys.exit("Widget build produced no .appex")
    plugins = contents / "PlugIns"
    plugins.mkdir(exist_ok=True)
    shutil.copytree(appex, plugins / appex.name, symlinks=True)


def entitlements_for(identity: str, with_widget: bool) -> Path | None:
    """Hardened-runtime entitlements for Developer ID builds. Ad-hoc builds need none.

    The app-group entry names the original developers' team, so it is only kept when the
    widget is built (and you have changed it to your own team)."""
    if identity == "-":
        return None
    with open(ENTITLEMENTS, "rb") as f:
        ent = plistlib.load(f)
    if not with_widget:
        ent.pop("com.apple.security.application-groups", None)
    out = ARTIFACTS / "entitlements.plist"
    with open(out, "wb") as f:
        plistlib.dump(ent, f)
    return out


def codesign(path: Path, identity: str, entitlements: Path | None = None) -> None:
    cmd = ["codesign", "--force", "--sign", identity]
    if identity != "-":
        cmd += ["--timestamp", "--options", "runtime"]
    if entitlements:
        cmd += ["--entitlements", entitlements]
    result = subprocess.run([str(c) for c in cmd + [path]], capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"codesign failed for {path}:\n{result.stderr}")


def sign_bundle(app: Path, identity: str, entitlements: Path | None) -> None:
    """Sign inside-out: every loose file in Contents/MacOS (in parallel), nested bundles,
    then the app. .NET puts its managed .dll files next to the executable, and codesign
    treats everything in Contents/MacOS as code, so each file must be signed (non-Mach-O
    files get their signature in extended attributes, which ditto and .dmg keep)."""
    kind = "ad-hoc" if identity == "-" else identity
    log(f"Signing ({kind})")
    subprocess.run(["xattr", "-cr", str(app)], check=False)

    nested = [p for p in app.rglob("*") if p.suffix in (".app", ".appex") and p.is_dir()]
    def inside_nested(p: Path) -> bool:
        return any(n in p.parents for n in nested)

    main_exe = app / "Contents" / "MacOS" / APP_NAME
    loose = [p for p in (app / "Contents" / "MacOS").rglob("*")
             if p.is_file() and not p.is_symlink() and not inside_nested(p) and p != main_exe]
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        list(pool.map(lambda p: codesign(p, identity), loose))

    for bundle in sorted(nested, key=lambda p: len(p.parts), reverse=True):
        for exe in bundle.rglob("*"):
            if exe.is_file() and is_macho(exe):
                codesign(exe, identity)
        widget_ent = WIDGET_ENTITLEMENTS if bundle.suffix == ".appex" and identity != "-" else None
        codesign(bundle, identity, widget_ent)

    codesign(app, identity, entitlements)
    run(["codesign", "--verify", "--strict", "--deep", app])


def build_mac(version: str, args, dist: Path) -> None:
    if not IS_MAC:
        sys.exit("macOS builds need a Mac (codesign and the native helpers).")
    if args.notarize and args.sign == "-":
        sys.exit("--notarize needs --sign with a Developer ID Application identity.")

    # One architecture per .app. A universal .app can't be made by merging the two
    # publish outputs: the .NET framework DLLs (System.Private.CoreLib etc.) are compiled
    # per architecture, so build arm64 and x64 separately (--arch x64 for Intel Macs).
    arch = args.arch or host_arch()
    payload = publish(f"osx-{arch}", version, args, single_file=False)

    log("Creating app bundle")
    app = fresh_dir(ARTIFACTS / "mac") / f"{APP_NAME}.app"
    contents = app / "Contents"
    shutil.copytree(payload, contents / "MacOS", symlinks=True)
    (contents / "Resources").mkdir()
    shutil.copy2(MAC_ICON, contents / "Resources" / "AppIcon.icns")
    write_info_plist(contents / "Info.plist", version)
    os.chmod(contents / "MacOS" / APP_NAME, 0o755)
    if args.widget:
        build_widget(contents)

    sign_bundle(app, args.sign, entitlements_for(args.sign, args.widget))

    base = f"{APP_NAME}-{version}-mac-{arch}"
    zip_path = dist / f"{base}.zip"

    if args.notarize:
        log("Notarizing (one submission)")
        upload = ARTIFACTS / f"{base}-notarize.zip"
        run(["ditto", "-c", "-k", "--keepParent", app, upload])
        run(["xcrun", "notarytool", "submit", upload, "--keychain-profile", args.notarize, "--wait"])
        run(["xcrun", "stapler", "staple", app])

    log("Packaging")
    run(["ditto", "-c", "-k", "--keepParent", app, zip_path])
    if args.dmg:
        run(["hdiutil", "create", "-quiet", "-volname", APP_NAME, "-srcfolder", app,
             "-ov", "-format", "UDZO", dist / f"{base}.dmg"])


# --------------------------------------------------------------------------- Windows

def find_iscc() -> str | None:
    for candidate in (shutil.which("iscc"), shutil.which("ISCC"),
                      r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
                      r"C:\Program Files\Inno Setup 6\ISCC.exe"):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def build_windows(version: str, args, dist: Path) -> None:
    arch = args.arch or "x64"
    out = publish(f"win-{arch}", version, args, single_file=True)
    exe = dist / f"{APP_NAME}-{version}-win-{arch}.exe"
    shutil.copy2(out / f"{APP_NAME}.exe", exe)

    if args.installer:
        iscc = find_iscc()
        if not iscc:
            sys.exit("--installer needs Inno Setup 6 (iscc). Install it from jrsoftware.org, on Windows.")
        log("Building installer (Inno Setup)")
        run([iscc, "/Qp", f"/DMyAppVersion={version}", f"/DSourceDir={out}",
             f"/O{dist}", f"/FAkademiTrack-{version}-win-{arch}-Setup", ROOT / "installer.iss"])


# --------------------------------------------------------------------------- Linux

DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=AkademiTrack
Comment=Automatisk oppmøte for STU-økter
Exec=AkademiTrack
Icon=akademitrack
Categories=Education;Utility;
Terminal=false
"""


def build_linux(version: str, args, dist: Path) -> None:
    arch = args.arch or "x64"
    out = publish(f"linux-{arch}", version, args, single_file=True)
    exe = out / APP_NAME
    os.chmod(exe, 0o755)

    base = f"{APP_NAME}-{version}-linux-{arch}"
    log("Packaging tar.gz")
    with tarfile.open(dist / f"{base}.tar.gz", "w:gz") as tar:
        tar.add(exe, arcname=f"{base}/{APP_NAME}")
        tar.add(LINUX_ICON, arcname=f"{base}/akademitrack.png")
        desktop = ARTIFACTS / "akademitrack.desktop"
        desktop.write_text(DESKTOP_ENTRY, encoding="utf-8")
        tar.add(desktop, arcname=f"{base}/akademitrack.desktop")

    if args.appimage:
        tool = shutil.which("appimagetool")
        if not tool:
            sys.exit("--appimage needs appimagetool on PATH (github.com/AppImage/appimagetool).")
        log("Building AppImage")
        appdir = fresh_dir(ARTIFACTS / "AppDir")
        (appdir / "usr" / "bin").mkdir(parents=True)
        shutil.copy2(exe, appdir / "usr" / "bin" / APP_NAME)
        shutil.copy2(LINUX_ICON, appdir / "akademitrack.png")
        (appdir / "akademitrack.desktop").write_text(DESKTOP_ENTRY, encoding="utf-8")
        apprun = appdir / "AppRun"
        apprun.write_text('#!/bin/sh\nexec "$(dirname "$(readlink -f "$0")")/usr/bin/AkademiTrack" "$@"\n')
        os.chmod(apprun, 0o755)
        env = dict(os.environ, ARCH="x86_64" if arch == "x64" else "aarch64")
        run([tool, appdir, dist / f"{base}.AppImage"], env=env)


# --------------------------------------------------------------------------- main

def main() -> None:
    default_target = "mac" if IS_MAC else "windows" if IS_WINDOWS else "linux"
    parser = argparse.ArgumentParser(description="Build AkademiTrack release packages.")
    parser.add_argument("target", nargs="?", default=default_target,
                        choices=["mac", "windows", "linux", "all"])
    parser.add_argument("--version", help="version to stamp (default: <Version> in AkademiTrack.csproj)")
    parser.add_argument("--arch", choices=["arm64", "x64"],
                        help="CPU architecture (default: this machine's). Intel Macs: mac --arch x64")
    parser.add_argument("--r2r", action="store_true", help="ReadyToRun: faster app start, slower build")
    mac = parser.add_argument_group("macOS")
    mac.add_argument("--sign", default="-", metavar="IDENTITY",
                     help='codesign identity, e.g. "Developer ID Application: Name (TEAMID)". Default: ad-hoc')
    mac.add_argument("--notarize", metavar="PROFILE",
                     help="notarytool keychain profile (create with: xcrun notarytool store-credentials)")
    mac.add_argument("--dmg", action="store_true", help="also create a .dmg")
    mac.add_argument("--widget", action="store_true", help="build and embed the WidgetKit extension")
    parser.add_argument("--installer", action="store_true", help="Windows: Inno Setup installer")
    parser.add_argument("--appimage", action="store_true", help="Linux: AppImage")
    args = parser.parse_args()

    if not shutil.which("dotnet"):
        sys.exit("dotnet SDK not found (https://dot.net).")

    version = args.version or project_version()
    dist = ARTIFACTS.parent / "dist" / version
    dist.mkdir(parents=True, exist_ok=True)

    targets = ([t for t in ("mac", "windows", "linux") if t != "mac" or IS_MAC]
               if args.target == "all" else [args.target])
    builders = {"mac": build_mac, "windows": build_windows, "linux": build_linux}

    started = time.monotonic()
    for target in targets:
        t0 = time.monotonic()
        builders[target](version, args, dist)
        print(f"\n✓ {target} done in {time.monotonic() - t0:.0f}s")

    print(f"\nAll done in {time.monotonic() - started:.0f}s. Output in {dist}:")
    for item in sorted(dist.iterdir()):
        size = sum(f.stat().st_size for f in item.rglob("*") if f.is_file()) if item.is_dir() else item.stat().st_size
        print(f"  {item.name:<48} {size / 1024 / 1024:7.1f} MB")


if __name__ == "__main__":
    main()
