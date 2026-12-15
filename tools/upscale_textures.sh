#!/bin/zsh
# upscale_textures.sh [SRC] [DST]: Real-ESRGAN x4plus (ncnn-vulkan, GPU) over every PNG of SRC (default
# extracted/gltf/textures, the textures used by the levels) into DST (default extracted/textures_x4); skips done files.
# Binary: scratch/dl/esrgan/realesrgan-ncnn-vulkan (github.com/xinntao/Real-ESRGAN release v0.2.5.0, macOS).
# Tiles of 128 px keep GPU memory low; one image at a time. Prints a total at the end.
cd "${0:A:h}/.."
src=${1:-extracted/gltf/textures}; dst=${2:-extracted/textures_x4}; bin=scratch/dl/esrgan/realesrgan-ncnn-vulkan
mkdir -p "$dst"; n=0; fail=0
for f in "$src"/*.png; do
  o="$dst/${f:t}"; [ -f "$o" ] && continue
  if "$bin" -i "$f" -o "$o" -n realesrgan-x4plus -t 128 -m scratch/dl/esrgan/models > /dev/null 2>&1; then n=$((n+1)); else fail=$((fail+1)); echo "FAIL ${f:t}"; fi
done
echo "upscaled $n, failed $fail, total in $dst: $(ls $dst | wc -l | tr -d ' ')"
