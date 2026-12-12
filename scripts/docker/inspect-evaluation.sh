#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source "$here/common.sh"
[[ $# -eq 0 ]] || exit 2
target=evaluation
preflight
cd "$here/../.."
if [[ "$target" != native && -x .venv-nemo/bin/python ]]; then
    py="$PWD/.venv-nemo/bin/python"
fi
exec "$py" -m scripts.docker.native "$ctx" inspect "$target"
