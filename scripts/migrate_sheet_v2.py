"""Sheet UX v2 — three rows per video, one per variant.

Editor ticks the checkbox on the row they like. One block = one video,
visually grouped by alternating background shade. Publish script picks
the single approved variant per video.

Columns:
  A  #               row number
  B  Видео           filename (repeated across 3 rows)
  C  Предмет         subject
  D  Вариант         1 / 2 / 3
  E  Превью          =IMAGE
  F  Заголовок       text
  G  Описание        text
  H  Свой заголовок  override (optional)
  I  Своё описание   override (optional)
  J  Одобрено        checkbox
  K  vh_video_id
  L  published_at
  M  thumb_local     hidden
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

load_dotenv(ROOT / ".env")

SHEET_ID = os.environ["SHEET_ID"]
TAB_NAME = "videos"
DRIVE_IDS_PATH = Path("/tmp/thumbnail_drive_ids.json")

HEADER = [
    "#", "Видео", "Предмет", "Вариант",
    "Превью", "Заголовок", "Описание",
    "Свой заголовок", "Своё описание",
    "Одобрено", "vh_video_id", "published_at",
    "thumb_local",
]
DRIVE_URL = "https://drive.google.com/thumbnail?id={file_id}&sz=w800"


def gws(args: list[str], payload: dict | None = None) -> dict:
    cmd = ["gws"] + args
    if payload is not None:
        cmd += ["--json", json.dumps(payload, ensure_ascii=False)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"gws failed: {res.stderr}\n{res.stdout}")
    return json.loads(res.stdout) if res.stdout.strip() else {}


def get_tab_gid(tab: str) -> int:
    meta = gws([
        "sheets", "spreadsheets", "get",
        "--params", json.dumps({"spreadsheetId": SHEET_ID, "fields": "sheets.properties"}),
    ])
    for s in meta.get("sheets", []):
        if s["properties"]["title"] == tab:
            return s["properties"]["sheetId"]
    raise RuntimeError(f"tab not found: {tab}")


def read_old_layout() -> list[dict]:
    """Read the v1 (18-col) layout we migrated from."""
    data = gws([
        "sheets", "spreadsheets", "values", "get",
        "--params", json.dumps({
            "spreadsheetId": SHEET_ID,
            "range": f"{TAB_NAME}!A1:U",
            "valueRenderOption": "UNFORMATTED_VALUE",
        }),
    ])
    rows = data.get("values") or []
    if not rows:
        return []
    out = []
    for r in rows[1:]:
        padded = list(r) + [""] * (21 - len(r))
        out.append({
            "video_filename": padded[1],
            "subject": padded[2],
            "title_1": padded[6], "title_2": padded[7], "title_3": padded[8],
            "desc_1": padded[9], "desc_2": padded[10], "desc_3": padded[11],
            "thumb_local_1": padded[18], "thumb_local_2": padded[19], "thumb_local_3": padded[20],
        })
    return out


def main() -> int:
    old_rows = read_old_layout()
    print(f"loaded {len(old_rows)} videos")

    drive_ids: dict[str, str] = json.loads(DRIVE_IDS_PATH.read_text())
    gid = get_tab_gid(TAB_NAME)

    # Clear previous
    gws([
        "sheets", "spreadsheets", "values", "clear",
        "--params", json.dumps({"spreadsheetId": SHEET_ID, "range": f"{TAB_NAME}!A1:Z"}),
    ], payload={})

    # Build values: header + 3 rows per video
    values: list[list[str]] = [HEADER]
    row_num = 0
    for video in old_rows:
        stem = Path(video["video_filename"]).stem
        for n in (1, 2, 3):
            row_num += 1
            fid = drive_ids.get(f"{stem}_{n}.png", "")
            preview = f'=IMAGE("{DRIVE_URL.format(file_id=fid)}")' if fid else ""
            values.append([
                str(row_num),
                video["video_filename"],
                video["subject"],
                str(n),
                preview,
                video[f"title_{n}"],
                video[f"desc_{n}"],
                "",                       # Свой заголовок
                "",                       # Своё описание
                "FALSE",                  # Одобрено
                "",                       # vh_video_id
                "",                       # published_at
                video[f"thumb_local_{n}"],# hidden
            ])

    gws([
        "sheets", "spreadsheets", "values", "update",
        "--params", json.dumps({
            "spreadsheetId": SHEET_ID,
            "range": f"{TAB_NAME}!A1:M{len(values)}",
            "valueInputOption": "USER_ENTERED",
        }),
    ], payload={"values": values})
    print(f"wrote {len(values)} rows")

    # Formatting + validation + shading
    requests: list[dict] = []
    N = len(values) - 1  # data rows

    # Freeze header + first 4 cols
    requests.append({
        "updateSheetProperties": {
            "properties": {"sheetId": gid, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 4}},
            "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
        }
    })

    col_widths = {
        0: 40,    # A  #
        1: 140,   # B  Видео
        2: 90,    # C  Предмет
        3: 70,    # D  Вариант
        4: 240,   # E  Превью
        5: 260,   # F  Заголовок
        6: 360,   # G  Описание
        7: 220,   # H  Свой заголовок
        8: 320,   # I  Своё описание
        9: 100,   # J  Одобрено
        10: 140,  # K  vh_video_id
        11: 180,  # L  published_at
    }
    for col, px in col_widths.items():
        requests.append({
            "updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": col, "endIndex": col + 1},
                "properties": {"pixelSize": px},
                "fields": "pixelSize",
            }
        })
    # Hide col M (index 12, thumb_local)
    requests.append({
        "updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": 12, "endIndex": 13},
            "properties": {"hiddenByUser": True},
            "fields": "hiddenByUser",
        }
    })
    # Row heights — 135px for data rows (room for image + text)
    requests.append({
        "updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "ROWS", "startIndex": 1, "endIndex": 1 + N},
            "properties": {"pixelSize": 135},
            "fields": "pixelSize",
        }
    })
    # Wrap + middle align across data
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 0, "endColumnIndex": 12},
            "cell": {"userEnteredFormat": {
                "wrapStrategy": "WRAP",
                "verticalAlignment": "MIDDLE",
            }},
            "fields": "userEnteredFormat(wrapStrategy,verticalAlignment)",
        }
    })
    # Header style
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1,
                      "startColumnIndex": 0, "endColumnIndex": 13},
            "cell": {"userEnteredFormat": {
                "textFormat": {"bold": True},
                "backgroundColor": {"red": 0.18, "green": 0.22, "blue": 0.28},
                "horizontalAlignment": "CENTER",
                "verticalAlignment": "MIDDLE",
                "wrapStrategy": "WRAP",
                "textFormat": {"bold": True, "foregroundColor": {"red": 1, "green": 1, "blue": 1}},
            }},
            "fields": "userEnteredFormat(textFormat,backgroundColor,horizontalAlignment,verticalAlignment,wrapStrategy)",
        }
    })
    # Alternating shading per video-block (each 3 rows)
    for video_idx in range(len(old_rows)):
        bg = (
            {"red": 0.97, "green": 0.98, "blue": 1.00} if video_idx % 2 == 0
            else {"red": 1.00, "green": 1.00, "blue": 1.00}
        )
        row_start = 1 + video_idx * 3
        row_end = row_start + 3
        requests.append({
            "repeatCell": {
                "range": {"sheetId": gid, "startRowIndex": row_start, "endRowIndex": row_end,
                          "startColumnIndex": 0, "endColumnIndex": 12},
                "cell": {"userEnteredFormat": {"backgroundColor": bg}},
                "fields": "userEnteredFormat.backgroundColor",
            }
        })

    # Thick divider line between video blocks (bottom border of every 3rd row)
    for video_idx in range(len(old_rows)):
        row = 1 + video_idx * 3 + 2  # last row of block (0-based)
        requests.append({
            "updateBorders": {
                "range": {"sheetId": gid, "startRowIndex": row, "endRowIndex": row + 1,
                          "startColumnIndex": 0, "endColumnIndex": 12},
                "bottom": {"style": "SOLID_MEDIUM", "color": {"red": 0.55, "green": 0.6, "blue": 0.68}},
            }
        })

    # Checkbox on col J (index 9)
    requests.append({
        "setDataValidation": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 9, "endColumnIndex": 10},
            "rule": {"condition": {"type": "BOOLEAN"}, "strict": True, "showCustomUi": True},
        }
    })
    # Center the "Вариант" and "Одобрено" cols; make Вариант big and bold
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 3, "endColumnIndex": 4},
            "cell": {"userEnteredFormat": {
                "horizontalAlignment": "CENTER",
                "textFormat": {"bold": True, "fontSize": 22},
                "textFormat": {"bold": True, "fontSize": 22, "foregroundColor": {"red": 0.45, "green": 0.5, "blue": 0.6}},
            }},
            "fields": "userEnteredFormat(horizontalAlignment,textFormat)",
        }
    })
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 9, "endColumnIndex": 10},
            "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat.horizontalAlignment",
        }
    })
    # Title col F — a bit bolder
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 5, "endColumnIndex": 6},
            "cell": {"userEnteredFormat": {"textFormat": {"bold": True, "fontSize": 13}}},
            "fields": "userEnteredFormat.textFormat",
        }
    })

    gws([
        "sheets", "spreadsheets", "batchUpdate",
        "--params", json.dumps({"spreadsheetId": SHEET_ID}),
    ], payload={"requests": requests})
    print(f"applied {len(requests)} formatting requests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
