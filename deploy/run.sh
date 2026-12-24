#!/usr/bin/env bash
# Menjalankan perintah `sal` memakai Python di dalam Wine.
#   deploy/run.sh demo                 -> sal run --profile demo
#   deploy/run.sh demo check           -> sal check --profile demo
set -euo pipefail
cd "$(dirname "$0")/.."
profile="${1:?pakai: run.sh PROFIL [PERINTAH...]}"
shift
export DISPLAY="${DISPLAY:-:99}" WINEDEBUG="${WINEDEBUG:--all}" PYTHONUTF8=1
export WINEPREFIX="${SAL_WINEPREFIX:-$HOME/.wine-sal}"
python="${SAL_WINE_PYTHON:-$WINEPREFIX/drive_c/users/$(id -un)/AppData/Local/Programs/Python/Python312/python.exe}"
command="${1:-run}"
[ $# -gt 0 ] && shift
exec wine "$python" -m sal.cli "$command" --profile "$profile" "$@"
