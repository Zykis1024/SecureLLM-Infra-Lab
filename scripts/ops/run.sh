#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
unset PYTHONHOME PYTHONPATH PYTHONOPTIMIZE
# Bootstrap can run before the default environment exists.
if [[ -x .venv-nemo/bin/python && ( "${1-}" == delivery-* || "${1-}" == rollback-rehearsal || "${1-}" == ci-container-* || "${1-}" == dev-check || "${1-}" == verify-current || \
    "${1-}" == verify-final || "${1-}" == verify-reproducibility || "${1-}" == integration-current ) ]]; then
    exec .venv-nemo/bin/python -B -m scripts.ops "$@"
elif [[ -x .venv/bin/python ]]; then
    exec .venv/bin/python -B -m scripts.ops "$@"
elif command -v uv >/dev/null; then
    exec uv run --offline --no-project --python 3.12 python -B -m scripts.ops "$@"
elif command -v python3.12 >/dev/null; then
    exec python3.12 -B -m scripts.ops "$@"
fi
echo 'Python unavailable. Prepare Python 3.12 and uv first.' >&2
exit 3
