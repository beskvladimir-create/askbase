#!/usr/bin/env python3
"""Pack the built application into a .dmg for download.

    scripts/sign_mac.sh                      # Developer ID signature, hardened runtime
    scripts/notarize.sh dist/Askbase.app     # Apple notarisation, ticket stapled
    python scripts/make_dmg.py               # the image, signed and notarised

The image is signed with the same certificate and sent to the notary service,
so macOS opens the application straight away instead of asking to allow it.

An unsigned application does not get packed any more. It used to, and the only
warning was a line at the end of the output. Environment variables, when
something else is wanted:

    ALLOW_UNSIGNED=1   build the image from an unsigned application
    SIGN=0             do not sign the image
    NOTARIZE=0         do not send the image for notarisation
    SIGN_IDENTITY, NOTARY_PROFILE, NOTARY_ARGS   as in the signing scripts
"""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "dist" / "Askbase.app"
IDENTITY = os.environ.get(
    "SIGN_IDENTITY",
    "Developer ID Application: Vladimir Beskorovainyi (93VF38C6GZ)",
)


def app_is_signed() -> bool:
    """Developer ID signature with the hardened runtime, not merely any signature."""
    r = subprocess.run(["codesign", "-dv", "--verbose=2", str(APP)],
                       capture_output=True, text=True)
    out = r.stderr + r.stdout
    return "Authority=Developer ID Application" in out and "flags=0x10000(runtime)" in out


def main() -> None:
    if not APP.exists():
        sys.exit(f"нет сборки: {APP}. Сначала: pyinstaller askbase.spec --noconfirm")
    if not app_is_signed() and os.environ.get("ALLOW_UNSIGNED") != "1":
        sys.exit(
            f"приложение не подписано: {APP}\n"
            "Сначала: scripts/sign_mac.sh && scripts/notarize.sh dist/Askbase.app\n"
            "Если образ нужен именно неподписанным: ALLOW_UNSIGNED=1"
        )
    version = plistlib.loads((APP / "Contents" / "Info.plist").read_bytes())["CFBundleShortVersionString"]
    out = ROOT / "dist" / f"Askbase-{version}-macos-arm64.dmg"
    out.unlink(missing_ok=True)

    staging = ROOT / "dist" / "dmg"
    subprocess.run(["rm", "-rf", str(staging)], check=True)
    staging.mkdir(parents=True)
    subprocess.run(["cp", "-R", str(APP), str(staging / "Askbase.app")], check=True)
    # The drop target, so the window explains itself without a background image.
    (staging / "Applications").symlink_to("/Applications")

    subprocess.run([
        "hdiutil", "create", "-volname", "Askbase", "-srcfolder", str(staging),
        "-ov", "-format", "UDZO", str(out),
    ], check=True, capture_output=True)
    subprocess.run(["rm", "-rf", str(staging)], check=True)

    signed = os.environ.get("SIGN") != "0"
    if signed:
        subprocess.run(["codesign", "--force", "--timestamp", "--sign", IDENTITY, str(out)],
                       check=True)
        if os.environ.get("NOTARIZE") != "0":
            subprocess.run([str(ROOT / "scripts" / "notarize.sh"), str(out)], check=True)

    size = out.stat().st_size / 1_048_576
    sha = subprocess.run(["shasum", "-a", "256", str(out)],
                         capture_output=True, text=True, check=True).stdout.split()[0]
    print(f"{out.name}  {size:.0f} МБ")
    print(f"SHA-256  {sha}")
    if not signed:
        print("образ не подписан: Gatekeeper откажет, пока пользователь не разрешит вручную")


if __name__ == "__main__":
    main()
