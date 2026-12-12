#!/usr/bin/env bash
# Shared by both entry points. Keep CLI diagnostics out of publishable summaries.
set -euo pipefail
py="$here/../../.venv/bin/python"
if [[ ! -x "$py" ]]; then py=python3; fi
if ! command -v docker >/dev/null && [[ -x /Applications/Docker.app/Contents/Resources/bin/docker ]]; then
    export PATH="$HOME/.docker/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"
fi

blocked() {
    printf '[BLOCKED] %s\n' "$1" >&2
    exit 2
}

bounded() { "$py" "$here/probe.py" exec "$@"; }
d() { bounded "${limit:-25}" docker --context "$ctx" "$@"; }

preflight() {
    [[ $(uname -sm) == 'Darwin arm64' ]] || blocked 'Expected native macOS ARM64'
    local cpus ram
    cpus=$(sysctl -n hw.ncpu) || blocked 'CPU query'
    ram=$(sysctl -n hw.memsize) || blocked 'Memory query'
    printf '[PASS] macOS %s arm64, CPUs %s, memory %s bytes\n' \
        "$(sw_vers -productVersion)" "$cpus" "$ram"
    [[ $(sysctl -n kern.hv_support) == 1 ]] || blocked 'Hardware virtualization'
    df -Pk "$here" | awk 'END { print "Available disk KiB:", $4 }'
    type -P docker >/dev/null || blocked 'Docker CLI missing'
    command -v "$py" >/dev/null || blocked 'Python missing'
    [[ -z "${DOCKER_HOST:-}${BUILDKIT_HOST:-}${BUILDX_BUILDER:-}${DOCKER_CONFIG:-}" ]] ||
        blocked 'Explicit Docker or builder override. Check local configuration.'
    ctx=$(bounded 10 docker context show) || blocked 'Docker context'
    case "$ctx" in
        desktop-linux|default) ;;
        *) blocked 'Unverified context. No engine contacted.' ;;
    esac
    local endpoint engine builder
    endpoint=$(bounded 10 docker context inspect "$ctx" --format '{{.Endpoints.docker.Host}}') ||
        blocked 'Context endpoint'
    case "$endpoint" in
        "unix://$HOME/.docker/run/docker.sock"|unix:///var/run/docker.sock) ;;
        *) blocked 'Expected a local Desktop socket' ;;
    esac
    engine=$(d info --format '{{.OperatingSystem}} {{.OSType}} {{.Architecture}}') ||
        blocked 'Docker Engine unavailable'
    case "$engine" in
        'Docker Desktop linux aarch64'|'Docker Desktop linux arm64') ;;
        *) blocked 'Expected local Desktop Linux ARM64 engine' ;;
    esac
    echo "[PASS] Context $ctx / $engine"
    d version --format 'CLI {{.Client.Version}} API {{.Client.APIVersion}} {{.Client.Os}}/{{.Client.Arch}} / Engine {{.Server.Version}} API {{.Server.APIVersion}} {{.Server.Os}}/{{.Server.Arch}}' ||
        blocked 'Docker version'
    d info --format 'CPUs {{.NCPU}} memory {{.MemTotal}} storage {{.Driver}} cgroup {{.CgroupVersion}}' ||
        blocked 'Engine resources'
    d compose version || blocked 'Compose unavailable'
    d buildx version || blocked 'Buildx unavailable'
    builder=$(d buildx inspect "$ctx") || blocked 'Builder unavailable'
    [[ "$builder" =~ Driver:[[:space:]]+docker[[:space:]] ]] || blocked 'Expected local docker driver'
    [[ "$builder" == *linux/arm64* ]] || blocked 'Builder does not advertise linux/arm64'
    printf '%s\n' "$builder" | awk '/^(Driver|Status|Platforms|BuildKit version):/ {print}'
    echo '[PASS] Compose and Buildx available'
    echo '[SKIP] AMD64 execution optional, ARM64 only'
}
