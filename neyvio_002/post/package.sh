#!/usr/bin/env bash
# Сборка комплекта поставки NEYVIO 002 из готового build/NEYVIO_002_FINAL.mp4.
# usage: post/package.sh FRAMES_ROOT   (FRAMES_ROOT нужен только для обложки — кадр 0 без потерь)
set -euo pipefail
cd "$(dirname "$0")/.."
FR=${1:?frames root}
D=build/deliver; rm -rf "$D"; mkdir -p "$D"
cp build/NEYVIO_002_FINAL.mp4 "$D/"
# обложка = кадр 0 из того же композитора, без сжатия
python3 post/compose.py "$FR" build/cover_tmp build/mix.wav --stills 0 >/dev/null
cp build/cover_tmp/c0000.png "$D/NEYVIO_002_COVER.png"
(cd "$D" && sha256sum NEYVIO_002_FINAL.mp4 > NEYVIO_002_FINAL.mp4.sha256 && zip -q -0 NEYVIO_002_FINAL_original.zip NEYVIO_002_FINAL.mp4 NEYVIO_002_FINAL.mp4.sha256)
# проверка: файл внутри ZIP идентичен оригиналу
T=$(mktemp -d); unzip -q "$D/NEYVIO_002_FINAL_original.zip" -d "$T"
(cd "$T" && sha256sum -c NEYVIO_002_FINAL.mp4.sha256); rm -rf "$T"
zip -q -r "$D/NEYVIO_002_elevenlabs_audio.zip" audio_src
zip -q -r "$D/NEYVIO_002_sources.zip" README.md REPORT.md storyboard.md sources.md words.json scenes post fonts assets \
    build/mix.wav -x '*/__pycache__/*' '*.pyc'
[ -f REPORT.md ] && cp REPORT.md "$D/NEYVIO_002_REPORT.md"
ls -la "$D"
