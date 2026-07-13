#!/bin/bash
# calctl no-clone installer.
#
#   curl -fsSL https://raw.githubusercontent.com/LeeroyDing/calctl/main/bootstrap.sh | bash
#
# Downloads a repo tarball (no git clone needed), then runs the normal
# ./install.sh --bootstrap from a temporary directory.
#
# Environment:
#   CALCTL_REF     branch or tag to install (default: main)
#   PREFIX         install prefix, passed through to install.sh (default ~/.local)

set -euo pipefail

REPO="LeeroyDing/calctl"
REF="${CALCTL_REF:-main}"
TARBALL_URL="https://github.com/$REPO/archive/$REF.tar.gz"

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }
die() { echo "bootstrap.sh: $*" >&2; exit 1; }

command -v curl >/dev/null 2>&1 || die "curl is required"
command -v tar >/dev/null 2>&1 || die "tar is required"
if [ "$(uname -s)" != "Darwin" ]; then
    die "calctl requires macOS (EventKit)"
fi

tmp="$(mktemp -d -t calctl-bootstrap)"
cleanup() { rm -rf "$tmp"; }
trap cleanup EXIT

say "Downloading $REPO@$REF…"
curl -fsSL "$TARBALL_URL" | tar -xz -C "$tmp" --strip-components=1 \
    || die "download failed — is the repo public and the ref '$REF' valid?"

say "Running installer…"
cd "$tmp"
./install.sh --bootstrap

say "calctl installed. Next: run  calctl onboard"
