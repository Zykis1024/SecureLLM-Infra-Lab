#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source "$here/common.sh"
[[ $# -ge 1 && $# -le 2 ]] || exit 2
case "$1" in validate|inspect|test|compare|inventory) ;; *) exit 2 ;; esac
target="${2-all}"
case "$target" in native|hybrid|evaluation|all) ;; *) exit 2 ;; esac
cd "$here/../.."
if [[ "$1" == validate ]]; then
    [[ $# -eq 1 ]] || exit 2
    exec "$py" -m scripts.docker.hardening default validate all
fi
preflight
if [[ "$target" != native && "$1" != inventory ]]; then
    py="$PWD/.venv-nemo/bin/python"
    [[ -x "$py" ]] || blocked 'Missing enhanced environment'
fi
exec "$py" -m scripts.docker.hardening "$ctx" "$1" "$target"
