#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source "$here/common.sh"
preflight
cd "$here/../.."
exec "$py" -m scripts.docker.native "$ctx" inspect
