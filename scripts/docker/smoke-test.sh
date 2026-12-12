#!/usr/bin/env bash
# Run against a verified local Docker Desktop. Publish no raw Docker diagnostics.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd -P)
# shellcheck source=common.sh
source "$here/common.sh"
preflight
unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_ENV_FILES
export COMPOSE_DISABLE_ENV_FILE=1
probe() { "$py" "$here/probe.py" "$@"; }
run_id="securellm-p31-$( "$py" -c 'import uuid; print(uuid.uuid4().hex)' )"
label="lab.securellm.phase31=$run_id"
out="$here/../../artifacts/phase-3.1/$run_id"
mkdir -p "$(dirname "$out")"
mkdir "$out"
echo "Run: $run_id"
work=$(mktemp -d /tmp/securellm-p31.XXXXXXXX)
work=$(cd "$work" && pwd -P)
tag="$run_id:probe"
check=''
start=''
begin() {
    if [[ -n "$check" ]]; then
        probe record "$out" "$check" "$start" 0
        echo "[PASS] $check"
    fi
    check=$1
    start=$(probe stamp)
}

# Query by an exact per-run label, then remove by ID, never by a colliding name.
cleanup_resources() {
    local kind ids id remaining flags failed=0
    for kind in container network volume image; do
        flags=-q
        if [[ "$kind" == container ]]; then flags=-aq; fi
        ids=$(d "$kind" ls "$flags" --filter "label=$label") || { failed=1; continue; }
        for id in $ids; do
            case "$kind" in
                container) d container rm -f "$id" >/dev/null || failed=1 ;;
                image) [[ $(d image inspect "$tag" --format '{{index .Config.Labels "lab.securellm.phase31"}}') == "$run_id" ]] &&
                    d image rm "$tag" >/dev/null || failed=1 ;;
                *) d "$kind" rm "$id" >/dev/null || failed=1 ;;
            esac
        done
        remaining=$(d "$kind" ls "$flags" --filter "label=$label") || failed=1
        [[ -z "$remaining" ]] || failed=1
    done
    return "$failed"
}
finish() {
    local rc=$? clean=0
    trap - EXIT
    trap '' INT TERM
    set +e
    if [[ -n "$check" ]]; then
        probe record "$out" "$check" "$start" "$rc" || clean=1
        if (( rc )); then echo "[FAIL] $check (exit $rc)" >&2; else echo "[PASS] $check"; fi
    fi
    start=$(probe stamp)
    cleanup_resources || clean=1
    "$py" -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$work" || clean=1
    probe record "$out" cleanup "$start" "$clean" || clean=1
    if (( clean )); then
        echo "[FAIL] Check resources with label $label" >&2
        if (( rc == 0 )); then rc=1; fi
    else
        echo '[PASS] cleanup'
    fi
    if (( rc == 0 )); then echo 'Result: PASS'; fi
    exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

alpine=alpine:3.22
python_image=python:3.12-slim-bookworm
hello=hello-world:latest
run() { d run --rm --platform linux/arm64 --label "$label" "$@"; }

begin images
for ref in "$hello" "$alpine" "$python_image"; do
    existing=$(d image ls -q "$ref")
    if [[ -z "$existing" ]]; then
        limit=240 d pull -q --platform linux/arm64 "$ref"
    fi
    [[ $(d image inspect --format '{{.Os}}/{{.Architecture}}' "$ref") == linux/arm64 ]]
    d image inspect --format '{{.Id}} {{.Size}} {{index .RepoDigests 0}}' "$ref" >> "$out/images.txt"
done
begin hello
greeting=$(run "$hello")
[[ "$greeting" == *"Hello from Docker!"* ]]
begin linux-arm64
[[ $(run "$alpine" uname -sm) == 'Linux aarch64' ]]
begin python
run "$python_image" python -c '
import asyncio, json, platform, sys
assert sys.version_info[:2] == (3,12)
assert (platform.system(), platform.machine(), platform.python_implementation()) == ("Linux","aarch64","CPython")
assert json.loads(json.dumps("你好", ensure_ascii=False).encode("utf-8")) == "你好"
assert asyncio.run(asyncio.sleep(0, result=42)) == 42
print(platform.python_version(), platform.machine())'

begin compose
printf 'services:\n  probe:\n    image: %s\n' "$alpine" > "$work/compose.yaml"
d compose --project-name "$run_id" -f "$work/compose.yaml" config --quiet
begin buildkit
mkdir "$work/build"
printf '%s' "$run_id" > "$work/build/marker"
# Use an existing local Alpine base so the image can actually be executed.
printf 'FROM %s\nCOPY marker /marker\nLABEL lab.securellm.phase31="%s"\n' "$alpine" "$run_id" > "$work/build/Dockerfile"
existing=$(d image ls -q "$tag")
if [[ -n "$existing" ]]; then
    echo '[FAIL] Temporary image tag already exists' >&2
    exit 1
fi
limit=120 d buildx build --builder "$ctx" --platform linux/arm64 --load -t "$tag" "$work/build"
[[ $(run "$tag" cat /marker) == "$run_id" ]]

begin lifecycle
cid=$(d create --name "$run_id-life" --label "$label" --platform linux/arm64 "$alpine" sh -c 'echo running; exec sleep 240')
state() { d container inspect --format '{{.State.Status}}' "$cid"; }
[[ $(state) == created ]]
d start "$cid" >/dev/null
[[ $(state) == running ]]
d exec "$cid" sh -c 'echo retained > /tmp/probe'
[[ $(d logs "$cid") == running ]]
d stop -t 2 "$cid" >/dev/null
[[ $(state) == exited ]]
d restart "$cid" >/dev/null
[[ $(state) == running ]]
[[ $(d exec "$cid" cat /tmp/probe) == retained ]]
d stop -t 2 "$cid" >/dev/null
d rm "$cid" >/dev/null
remaining=$(d ps -aq --filter "id=$cid")
[[ -z "$remaining" ]]
run "$alpine" test ! -e /tmp/probe

begin volume
vol="$run_id-data"
existing=$(d volume ls -q --filter "name=^${vol}$")
[[ -z "$existing" ]]
d volume create --label "$label" "$vol" >/dev/null
[[ $(d volume inspect --format '{{index .Labels "lab.securellm.phase31"}}' "$vol") == "$run_id" ]]
run -v "$vol:/data" "$alpine" sh -c 'printf "synthetic" > /data/marker'
[[ $(run -v "$vol:/data:ro" "$alpine" cat /data/marker | probe digest) == "$(printf synthetic | probe digest)" ]]

begin bind
mkdir "$work/public"
printf '%s' "$run_id" > "$work/public/probe.txt"
mount="type=bind,source=$work/public,target=/public,readonly"
run --mount "$mount" "$alpine" sh -c 'test -r /public/probe.txt && ! touch /public/other 2>/dev/null'
[[ $(cat "$work/public/probe.txt") == "$run_id" && ! -e "$work/public/other" ]]

begin http
net=$(d network create --label "$label" "$run_id-net")
server=$(d run --detach --platform linux/arm64 --label "$label" --name "$run_id-http" \
    --network "$net" --network-alias probe --mount "$mount" --cpus 1 --memory 256m \
    -p 127.0.0.1::8000 "$python_image" python -m http.server 8000 --directory /public)
mapping=$(d port "$server" 8000/tcp)
[[ "$mapping" =~ ^127\.0\.0\.1:[0-9]+$ ]]
port=${mapping##*:}
probe http "$port" "$run_id"
begin dns
[[ $(run --network "$net" "$alpine" wget -T 5 -qO- http://probe:8000/probe.txt) == "$run_id" ]]

begin limits
[[ $(d inspect --format '{{.HostConfig.NanoCpus}} {{.HostConfig.Memory}}' "$server") == '1000000000 268435456' ]]
d exec "$server" python -c '
from pathlib import Path
root=Path("/sys/fs/cgroup")
quota,period=(root/"cpu.max").read_text().split()
assert int(quota)==int(period)
assert int((root/"memory.max").read_text())==268435456'
d stats --no-stream --format '{{.CPUPerc}}|{{.MemUsage}}|{{.NetIO}}|{{.BlockIO}}|{{.PIDs}}' "$server" > "$out/stats.txt"
test -s "$out/stats.txt"
begin release
d stop -t 2 "$server" >/dev/null
probe released "$port"
d rm "$server" >/dev/null
probe released "$port"
