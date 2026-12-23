#!/bin/sh
# Run inside a fresh temporary directory with the three reviewed logs.
set -eu
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
for tag in gateway model audit; do
    node "$here/replay.mjs" "$tag" "$tag.log" "$tag"
    for svg in "$tag"/frame*.svg; do
        resvg "$svg" "${svg%.svg}.png"
    done
    ffmpeg -v error -framerate 6 -i "$tag/frame%03d.png" \
        -filter_complex 'split[x][y];[x]palettegen=max_colors=192[p];[y][p]paletteuse=dither=none:diff_mode=rectangle' \
        -loop 0 "$tag.gif"
    ffmpeg -v error -framerate 6 -i "$tag/frame%03d.png" \
        -vf fps=24,format=yuv420p -c:v libx264 -crf 15 -movflags +faststart "$tag.mp4"
done
