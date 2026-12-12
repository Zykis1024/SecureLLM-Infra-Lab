#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source "$here/common.sh"
cd "$here/../.."
[[ -f compose.yaml && $(git rev-parse --show-toplevel) == "$PWD" ]] || blocked "Project root"
case "${1-}" in
    validate|status|down|verify|compare|benchmark|lifecycle|evaluate|storage-test) [[ $# == 1 ]] || exit 2 ;;
    up|inspect|test|integration)
        [[ $# == 2 ]] || exit 2
        case "$2" in native|hybrid|dual) ;; all) [[ "$1" == inspect ]] || exit 2 ;; *) exit 2 ;; esac ;;
    *) exit 2 ;;
esac
unset COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME COMPOSE_ENV_FILES
preflight
case "$1:${2-}" in
    compare:*|verify:*|integration:hybrid|integration:dual|test:hybrid|test:dual)
        py="$PWD/.venv-nemo/bin/python"
        [[ -x "$py" ]] || blocked 'Missing enhanced environment' ;;
esac
exec "$py" -m scripts.docker.compose "$ctx" "$@"
