#!/usr/bin/env bash
# Bash 3.2+. No pulls, builds, resource changes or context switches.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
# shellcheck source=common.sh
source "$here/common.sh"
preflight
