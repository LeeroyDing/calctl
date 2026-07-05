#!/bin/bash
# Remove calctl files installed by install.sh. Config in ~/.config/calctl
# is kept unless --purge is given.

set -euo pipefail

PREFIX="${PREFIX:-$HOME/.local}"
PURGE=0
[ "${1:-}" = "--purge" ] && PURGE=1

rm -f "$PREFIX/bin/calctl"
rm -rf "$PREFIX/lib/calctl"
rm -rf "$HOME/.local/libexec/calctl"
rm -f "$HOME/.zsh/completions/_calctl"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/bash-completion/completions/calctl"

if [ "$PURGE" -eq 1 ]; then
    rm -rf "${CALCTL_CONFIG_DIR:-$HOME/.config/calctl}"
    echo "calctl removed, including configuration."
else
    echo "calctl removed. Config kept in ${CALCTL_CONFIG_DIR:-$HOME/.config/calctl} (use --purge to delete)."
fi
