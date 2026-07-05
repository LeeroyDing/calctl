#!/bin/bash
# calctl installer — mirrors remctl's install.sh --bootstrap flow.
#
#   ./install.sh --bootstrap   copy files, compile the EventKit bridge,
#                              create config dirs, install completions
#   ./install.sh               same, but skip recompiling an up-to-date bridge
#   PREFIX=~/mytools ./install.sh --bootstrap   custom install prefix

set -euo pipefail

PREFIX="${PREFIX:-$HOME/.local}"
BIN_DIR="$PREFIX/bin"
LIB_DIR="$PREFIX/lib/calctl"
LIBEXEC_DIR="$HOME/.local/libexec/calctl"
CONFIG_DIR="${CALCTL_CONFIG_DIR:-$HOME/.config/calctl}"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

BOOTSTRAP=0
for arg in "$@"; do
    case "$arg" in
        --bootstrap) BOOTSTRAP=1 ;;
        -h|--help)
            sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) echo "install.sh: unknown option: $arg" >&2; exit 2 ;;
    esac
done

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }

if [ "$(uname -s)" != "Darwin" ]; then
    echo "install.sh: calctl requires macOS (EventKit)." >&2
    echo "You can still copy the files, but the bridge will not compile here." >&2
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "install.sh: python3 is required." >&2
    exit 1
fi

say "Installing calctl to $PREFIX"
mkdir -p "$BIN_DIR" "$LIB_DIR" "$LIBEXEC_DIR" "$CONFIG_DIR"

# Python modules live in lib/calctl; the entry point is a small shim so
# `calctl` on PATH always finds its modules.
for f in calctl_runtime.py calctl_dates.py calctl_serialization.py calctl_ics.py; do
    install -m 0644 "$SRC_DIR/$f" "$LIB_DIR/$f"
done
install -m 0755 "$SRC_DIR/calctl" "$LIB_DIR/calctl"

cat > "$BIN_DIR/calctl" <<EOF
#!/bin/bash
exec python3 "$LIB_DIR/calctl" "\$@"
EOF
chmod 0755 "$BIN_DIR/calctl"

# --- Bridge ---------------------------------------------------------------
BRIDGE_SRC="$SRC_DIR/calctl-bridge.swift"
BRIDGE_BIN="$LIBEXEC_DIR/calctl-bridge"

needs_build=1
if [ "$BOOTSTRAP" -eq 0 ] && [ -x "$BRIDGE_BIN" ] && [ "$BRIDGE_BIN" -nt "$BRIDGE_SRC" ]; then
    needs_build=0
    say "Bridge already up to date: $BRIDGE_BIN"
fi

if [ "$needs_build" -eq 1 ]; then
    if command -v swiftc >/dev/null 2>&1; then
        say "Compiling calctl-bridge (EventKit)…"
        swiftc -O -framework EventKit -framework AppKit \
            -o "$BRIDGE_BIN" "$BRIDGE_SRC"
        say "Bridge compiled: $BRIDGE_BIN"
    else
        echo "install.sh: swiftc not found — skipping bridge compile." >&2
        echo "Install the Xcode command line tools (xcode-select --install)" >&2
        echo "and re-run ./install.sh --bootstrap" >&2
    fi
fi

# --- Shell completion -------------------------------------------------------
ZSH_DIR="$HOME/.zsh/completions"
mkdir -p "$ZSH_DIR"
install -m 0644 "$SRC_DIR/completions/_calctl" "$ZSH_DIR/_calctl" 2>/dev/null && \
    say "zsh completion installed to $ZSH_DIR/_calctl (add it to fpath if needed)" || true

BASH_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/bash-completion/completions"
mkdir -p "$BASH_DIR"
install -m 0644 "$SRC_DIR/completions/calctl.bash" "$BASH_DIR/calctl" 2>/dev/null && \
    say "bash completion installed to $BASH_DIR/calctl" || true

say "Done."
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) echo "Note: $BIN_DIR is not on your PATH. Add:  export PATH=\"$BIN_DIR:\$PATH\"" ;;
esac
echo "Next: run  calctl onboard  to grant Calendar access and pick defaults."
