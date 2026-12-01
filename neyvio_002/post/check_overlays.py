"""Покадровая проверка согласованности чисел на экране (запускать перед каждой сборкой MP4).
python3 post/check_overlays.py            → exit 0, если все кадры согласованы
Проверяет: (1) давление в кадре == pressure_display(глубина в том же кадре);
(2) итоговые значения карточек совпадают с опорами facts.PRESSURE_ANCHORS;
(3) показанная глубина не убывает по ходу ролика."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compose
from facts import pressure_display, PRESSURE_ANCHORS

errors = []
last_depth = 0
anchors = dict(PRESSURE_ANCHORS)
for f in range(compose.NF):
    t = f / compose.FPS
    for o in compose.overlay_values(t):
        d, p = o['depth'], o['atm']
        if p is not None and p != pressure_display(d):
            errors.append(f'кадр {f} ({t:.2f} с): {d} м, но давление {p} атм (ожидается {pressure_display(d)})')
        if d in anchors and p is not None and p != anchors[d]:
            errors.append(f'кадр {f}: {d} м → {p} атм, а в sources.md {anchors[d]}')
        if d < last_depth:
            errors.append(f'кадр {f}: глубина уменьшилась {last_depth} → {d}')
        last_depth = max(last_depth, d)
if errors:
    print(f'НЕСОГЛАСОВАННО: {len(errors)} кадров'); print('\n'.join(errors[:12]))
    sys.exit(1)
print(f'OK: {compose.NF} кадров, числа глубины и давления согласованы')
