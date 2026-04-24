# M07 HITL — sandbox

Решение финального задания ОШ-1 Модуль 07: two skills + Google Sheet + видеохостинг.

## Структура

```
inputs/
  videos/       # 10 .mp4 из Google Drive
  transcripts/  # 8 .txt (остальные 2 транскрибируются скиллом)
  thumbnails/   # template.png + SPEC.md на предмет (biology, physics, math, russian)
out/
  thumbnails/   # сгенерированные варианты превью
.claude/skills/
  video-hosting-draft/SKILL.md
  video-hosting-publish/SKILL.md
```

## Конвейер

```
/video-hosting-draft   →   Google Sheet   →   редактор   →   /video-hosting-publish
     (генерация)                                                 (публикация)
```

- `/video-hosting-draft` читает видео + транскрипт → распознаёт предмет → 3 заголовка + 3 описания + 3 PNG обложки → заливает строку в Sheet.
- Редактор в Sheet выбирает финальный вариант и ставит `approved = TRUE`.
- `/video-hosting-publish` читает одобренные строки → POST на `/video_hosting/api/videos` → пишет `vh_video_id` обратно в Sheet.

Идемпотентность по обе стороны: повторный запуск не дублирует строки и не публикует повторно.

## Запуск

```bash
source .venv/bin/activate
claude /video-hosting-draft
# → редактор в Sheet
claude /video-hosting-publish
```

## Креденшалы

`.env` (см. файл): `VH_TOKEN`, `SHEET_ID`, `VH_API_BASE`. Токен выдаёт UI видеохостинга на `http://localhost:5173/video-hosting`.

Никаких API-ключей: Whisper локальный (`openai-whisper` через pip), интеллект — сам Claude Code.
