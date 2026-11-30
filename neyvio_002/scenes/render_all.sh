#!/bin/bash
# Финальный рендер всех планов: ./render_all.sh OUTDIR [SHOTS...]
BL=${BLENDER_PY:-python}
OUT=$1; shift
SHOTS=${@:-S1 S2 S3 S4 S5 S6 S7 S8 S9}
cd "$(dirname "$0")"
for s in $SHOTS; do
  echo "=== $s $(date +%T)"
  $BL render.py $s "$OUT/$s" --pct 100 --taa 6 2>&1 | grep --line-buffered -E "frame |Traceback|Error:"
done
echo "=== DONE $(date +%T)"
