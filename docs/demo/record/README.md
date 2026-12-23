# Rebuild the demo reels

The three clips replay selected stdout lines with editorial labels and a fixed four seconds per scene. Playback speed does not measure latency. Only use the synthetic examples. Do not publish logs from real requests.

Start with the [gateway](../../../README.en.md), [ModelShield](https://github.com/Zykis1024/ModelShield-CPP#five-minute-demo) and [BinaryGuard](https://github.com/Zykis1024/BinaryGuard#quickstart) prerequisites, including the local BinaryGuard Docker image. Keep the three checkouts in one parent directory. From the gateway root on macOS or Linux, use Node 18+, the resvg CLI with Helvetica and Menlo or equivalents, and FFmpeg with libx264. The committed artwork was rendered with the resvg library and FFmpeg. Font metrics and encoders can vary.

```sh
set -eu
out=$(mktemp -d)
here=$PWD
.venv/bin/python -B -m docs.demo.report > "$out/gateway.log"
(
    cd ../ModelShield-CPP
    sh examples/quickstart.sh
    python3 -I examples/trust_demo.py --cli build/quickstart/modelshield-cli
) > "$out/model.log"
rc=0
(cd ../BinaryGuard && sh examples/release_gate.sh --docker) > "$out/audit.log" || rc=$?
test "$rc" = 1
grep -q '^BLOCK   release stopped by policy' "$out/audit.log"
cd "$out"
sh "$here/docs/demo/record/render.sh"
printf 'Local output in %s\n' "$out"
```

Inspect the GIF, MP4 and WebVTT files before copying them into the corresponding project. Never stage the temporary directory. The renderer fails if a selected line is missing or ambiguous.
