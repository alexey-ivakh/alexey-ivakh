# Аудиоматериалы ElevenLabs — NEYVIO 002

Источник: ElevenLabs Flow `CWAm7Cs2f8dknoqpzHWS` (создан в предыдущей сессии, 30.11.2026 18:40–18:42 UTC).
В этой сессии **новых генераций не было, дополнительно израсходовано 0 кредитов**. Flow не изменялся.
Использование баланса аккаунта (account_get_usage) на момент работы: 15 877 / 121 198, перерасход 0 USD.
Коммерческое использование — в рамках подписки ElevenLabs (Creator) владельца.

| Файл | Узел Flow | generation_id | Модель | Длит., с | Формат |
|---|---|---|---|---|---|
| voice_krush.mp3 | OXAu2Cb0Z4LglDPaRMKf (TTS, voice_id 2059uVvwsNWiFUsWZtry) | DnZ2yI9pVYtIQ4XbJBC4 | eleven_v4 | 34,19 | MP3 44,1 кГц моно |
| music_bed.mp3 | wvSjaGVghtpgsGziQ1tt («Music bed 37s») | JEjxdyjrDMsJxPjfnN8y | eleven_music_v2_5 | 37,03 | MP3 48 кГц стерео |
| sfx_splash.mp3 | HuFvLXyiS6V1WzJhUYix | n16ssRS4oJCmrhmwkS82 | eleven_text_to_sound_v3 | 2,04 | MP3 44,1 кГц стерео |
| sfx_bubbles.mp3 | Dr94NM0Q9y2GHITV58SM | Pv8EZp5M18HAWa8OFp1I | eleven_text_to_sound_v3 | 10,03 | MP3 44,1 кГц стерео |
| sfx_ambience.mp3 | KSZNLUgo6qyYiefK0ibH | OTkg87xisusjvr6bz7tg | eleven_text_to_sound_v3 | 25,05 | MP3 44,1 кГц стерео |
| sfx_riser.mp3 | PqauqaeF0pSDwwGqLHbt | jf0l42CzoRFWMXG5p6sA | eleven_text_to_sound_v3 | 10,03 | MP3 44,1 кГц стерео |
| sfx_metal_creak.mp3 | FQamYDFPK2JPT0uoIAfL | t842ByyoVmHWiUd0d3Tn | eleven_text_to_sound_v3 | 12,04 | MP3 44,1 кГц стерео |
| sfx_glass_crack.mp3 | v1tHe9kuFeY0PcrOAY9W | 6RpBwIIWmgZCqQ8xxQ6Z | eleven_text_to_sound_v3 | 5,04 | MP3 44,1 кГц стерео |
| sfx_whoosh.mp3 | r64NL7lQqJ21QmlkbJ7d | CEDn7WZWuA9R1B9DHFnr | eleven_text_to_sound_v3 | 3,03 | MP3 44,1 кГц стерео |

Контрольные суммы — `SHA256SUMS.txt`. Текст озвучки сверен с утверждённым: пословная транскрипция (faster-whisper
medium, локально) совпала дословно; «NEYVIO» распознаётся как «Navio» — это особенность распознавания бренда,
на слух требует подтверждения владельцем.

## Рабочий способ получения файлов (для автоматизации)

Проверено в облачной среде Claude Code (сеть через агент-прокси; домен elevenlabsusercontent.com доступен):

1. `creative_get_flow(flow_id)` — список узлов Flow (только чтение, кредиты не тратятся).
2. `creative_get_flow_node(flow_id, node_id)` — для каждого узла взять `generations[0].generation_id`.
3. `creative_get_generations(flow_id, [до 4 id])` — вернёт подписанные `full_res_url`
   (`https://elevenlabsusercontent.com/...content.mp3?Expires=…&Signature=…`, срок действия указан в `Expires`).
4. `curl -sS -o file.mp3 "<full_res_url>"` — прямое скачивание (HTTP 200). Ключ API не нужен и не раскрывается:
   доступ даёт подпись в URL, полученная через подключённый коннектор ElevenLabs.
5. Проверка: `ffprobe` (длительность), `sha256sum`.

Ни один из шагов не запускает генерацию. Узел speech-to-text (`UJOoC9HMRSpfxfXdXsYy`) отдаёт только статус
(без текста), поэтому для пословных таймингов использована локальная транскрипция.

Почему не работало в обычном чате Claude: там исполнение кода блокировало домен `elevenlabsusercontent.com`.
В Claude Code (облачная сессия) домен разрешён сетевой политикой окружения.
