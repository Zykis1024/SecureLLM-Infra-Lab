#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source "$here/common.sh"
[[ $# -le 1 ]] || exit 2
target="${1:-all}"
case "$target" in native|hybrid|evaluation|all) ;; *) exit 2 ;; esac
preflight
cd "$here/../.."
if [[ "$target" != native && -x .venv-nemo/bin/python ]]; then
    py="$PWD/.venv-nemo/bin/python"
fi
exec "$py" -m scripts.docker.native "$ctx" benchmark "$target"
