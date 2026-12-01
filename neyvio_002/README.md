# NEYVIO 002 — «11 КМ ПОД ВОДОЙ» (исходники)

Конвейер: Blender 5.3 (модуль `bpy` из PyPI, бесплатно) → EEVEE через Mesa llvmpipe (CPU, без GPU) → покадровые PNG
1080×1920 → Python/PIL-композитинг (переходы, цвет, типографика, субтитры) → FFmpeg (H.264 High, yuv420p, AAC 48 кГц).

```
scenes/common.py       модель смартфона (в стиле iPhone 16, без логотипов), материалы, дымка, каустика, частицы
scenes/shots.py        окружения (поверхность, толща, сумеречная зона, впадина) и 9 планов с анимацией
scenes/make_assets.py  текстура экрана и карта распространения трещин
scenes/render.py       рендер плана + экспорт траектории камеры (track_*.json) для 2D-типографики
scenes/render_all.sh   рендер всех планов
scenes/preview.py      контактный лист ключевых кадров
post/mix.py            сведение звука (только существующие файлы ElevenLabs), −14 LUFS, TP ≤ −1 dBTP
post/compose.py        сборка видео: переходы, грейдинг, обложка, глубины, субтитры, NEYVIO/Telegram
post/qc.sh             техконтроль MP4: потоки, CFR, громкость/true peak, клиппинг, кадры на стыках
post/package.sh        комплект поставки: MP4, обложка (кадр 0), ZIP оригинала + проверка SHA-256, архивы
REPORT.md              производственный отчёт, фактические проверки, расход кредитов
words.json             пословные тайминги озвучки (faster-whisper medium, локально)
audio_src/             исходные файлы ElevenLabs + MANIFEST.md (способ получения, метаданные, SHA-256)
fonts/                 Unbounded и Manrope (SIL OFL 1.1, @fontsource через npm), латиница+кириллица
storyboard.md          раскадровка, варианты сцен, синхронизация звука
sources.md             первоисточники и проверка фактов
```

## Воспроизведение
```bash
python3 -m venv bvenv && bvenv/bin/pip install bpy          # Blender как модуль
apt-get install -y libegl1 libegl-mesa0 libgl1-mesa-dri    # для EEVEE без GPU
python3 scenes/make_assets.py
BLENDER_PY=bvenv/bin/python scenes/render_all.sh /path/frames            # ≈15 с/кадр на 4 CPU
python3 post/mix.py build/mix.wav
python3 post/compose.py /path/frames build/NEYVIO_002_FINAL.mp4 build/mix.wav
post/qc.sh build/NEYVIO_002_FINAL.mp4 /tmp/qc && post/package.sh /path/frames
```
Переделка одного плана: `scenes/render_all.sh /path/frames S4`, затем снова `compose.py` (композитинг ≈ 3–5 мин).
Превью: `render.py S4 out --list 302,400 --pct 30 --taa 4`.
