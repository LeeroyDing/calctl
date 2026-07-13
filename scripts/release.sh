#!/bin/bash
# Cut a calctl release and pin the Homebrew formula to it.
#
#   scripts/release.sh 0.1.0
#
# Steps:
#   1. sanity-check the tree (tests pass, version matches, tag is new)
#   2. create and push the git tag vX.Y.Z
#   3. compute the sha256 of GitHub's source tarball for that tag
#   4. rewrite the stable url/sha256 block in Formula/calctl.rb
#   5. commit the formula update
#
# After this, users can:  brew install leeroyding/calctl/calctl
# (a versioned bottle-less formula that builds from the tagged tarball).

set -euo pipefail

REPO="LeeroyDing/calctl"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

die() { echo "release.sh: $*" >&2; exit 1; }

VERSION="${1:-}"
[ -n "$VERSION" ] || die "usage: scripts/release.sh X.Y.Z"
echo "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "version must be X.Y.Z"
TAG="v$VERSION"

# 1. sanity checks -----------------------------------------------------------
[ -z "$(git status --porcelain)" ] || die "working tree is dirty; commit first"

FILE_VERSION="$(grep -oE 'VERSION = "[0-9.]+"' calctl | grep -oE '[0-9]+\.[0-9]+\.[0-9]+')"
[ "$FILE_VERSION" = "$VERSION" ] || \
    die "calctl VERSION is $FILE_VERSION but you asked for $VERSION; update the CLI first"

git rev-parse "$TAG" >/dev/null 2>&1 && die "tag $TAG already exists"

echo "==> Running tests"
python3 -m unittest discover -s tests >/dev/null || die "tests failed"

# 2. tag ---------------------------------------------------------------------
echo "==> Tagging $TAG"
git tag -a "$TAG" -m "calctl $VERSION"
git push origin "$TAG"

# 3. tarball sha256 ----------------------------------------------------------
URL="https://github.com/$REPO/archive/refs/tags/$TAG.tar.gz"
echo "==> Fetching $URL to compute sha256"
# GitHub generates archives on demand; give it a moment after the push.
sha=""
for attempt in 1 2 3 4 5; do
    if sha="$(curl -fsSL "$URL" | shasum -a 256 | awk '{print $1}')" && [ -n "$sha" ]; then
        break
    fi
    echo "   archive not ready yet, retrying ($attempt)…"
    sleep 3
done
[ -n "$sha" ] || die "could not download release tarball"
echo "==> sha256 = $sha"

# 4. rewrite the formula's stable block --------------------------------------
python3 - "$VERSION" "$URL" "$sha" <<'PY'
import re, sys
version, url, sha = sys.argv[1:4]
path = "Formula/calctl.rb"
text = open(path).read()
block = (
    "  # --- stable release (managed by scripts/release.sh) ---\n"
    f'  url "{url}"\n'
    f'  sha256 "{sha}"\n'
    f'  version "{version}"\n'
    "  # --- end stable release ---"
)
text, n = re.subn(
    r"  # --- stable release .*? # --- end stable release ---",
    block, text, count=1, flags=re.S,
)
assert n == 1, "could not find stable-release markers in the formula"
open(path, "w").write(text)
print("==> Updated Formula/calctl.rb")
PY

# 5. commit ------------------------------------------------------------------
git add Formula/calctl.rb
git commit -m "Release $VERSION: pin Homebrew formula to $TAG"
echo "==> Done. Push the branch to publish the formula update:"
echo "      git push"
echo "   Users can then:  brew install $REPO/calctl  (or --HEAD for latest)"
