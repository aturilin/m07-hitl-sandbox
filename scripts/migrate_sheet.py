"""Rebuild the pipeline Sheet with editor-friendly UX:
- Image previews via =IMAGE(drive_url).
- Approved = real checkbox.
- Выбор = dropdown 1/2/3.
- Frozen header + first 3 cols.
- Hidden columns with local paths for publish script.
- Wrap + row heights tuned for readable editing.

One-shot migration: reads current rows via sheet.read_all(), preserves data,
writes the new layout.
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

from lib import sheet as old_sheet  # noqa: E402

load_dotenv(ROOT / ".env")

SHEET_ID = os.environ["SHEET_ID"]
TAB_NAME = "videos"
DRIVE_IDS_PATH = Path("/tmp/thumbnail_drive_ids.json")

HEADERS = [
    "#",                    # A  (row counter)
    "Видео",                # B
    "Предмет",              # C
    "Превью 1",             # D
    "Превью 2",             # E
    "Превью 3",             # F
    "Заголовок 1",          # G
    "Заголовок 2",          # H
    "Заголовок 3",          # I
    "Описание 1",           # J
    "Описание 2",           # K
    "Описание 3",           # L
    "Выбор 1/2/3",          # M
    "Свой заголовок",       # N
    "Своё описание",        # O
    "Одобрено",             # P
    "vh_video_id",          # Q
    "published_at",         # R
    "thumb_local_1",        # S (hidden)
    "thumb_local_2",        # T (hidden)
    "thumb_local_3",        # U (hidden)
]

# Google Drive "thumbnail" URL renders a public image. Using sz=w800 is
# the sweet spot for Sheets row-height rendering.
DRIVE_URL = "https://drive.google.com/thumbnail?id={file_id}&sz=w800"


def run(args: list[str], payload: dict | None = None) -> dict:
    cmd = ["gws"] + args
    if payload is not None:
        cmd += ["--json", json.dumps(payload, ensure_ascii=False)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"gws failed: {res.stderr}\n{res.stdout}")
    return json.loads(res.stdout) if res.stdout.strip() else {}


def get_sheet_id_by_name(spreadsheet_id: str, tab: str) -> int:
    meta = run([
        "sheets", "spreadsheets", "get",
        "--params", json.dumps({"spreadsheetId": spreadsheet_id, "fields": "sheets.properties"}),
    ])
    for s in meta.get("sheets", []):
        if s["properties"]["title"] == tab:
            return s["properties"]["sheetId"]
    raise RuntimeError(f"tab not found: {tab}")


def main() -> int:
    rows = old_sheet.read_all()
    print(f"loaded {len(rows)} rows from old layout")

    drive_ids: dict[str, str] = json.loads(DRIVE_IDS_PATH.read_text())

    sheet_gid = get_sheet_id_by_name(SHEET_ID, TAB_NAME)

    # 1. Clear current content
    run([
        "sheets", "spreadsheets", "values", "clear",
        "--params", json.dumps({"spreadsheetId": SHEET_ID, "range": f"{TAB_NAME}!A1:U"}),
    ], payload={})

    # 2. Build new values — header + 1 row per old row
    values: list[list[str]] = [HEADERS]
    for i, r in enumerate(rows, 1):
        stem = Path(r["video_filename"]).stem

        def preview(n: int) -> str:
            key = f"{stem}_{n}.png"
            fid = drive_ids.get(key)
            if not fid:
                return ""
            url = DRIVE_URL.format(file_id=fid)
            return f'=IMAGE("{url}")'

        row = [
            str(i),                         # A  #
            r["video_filename"],            # B
            r["subject"],                   # C
            preview(1),                     # D
            preview(2),                     # E
            preview(3),                     # F
            r["title_1"],                   # G
            r["title_2"],                   # H
            r["title_3"],                   # I
            r["desc_1"],                    # J
            r["desc_2"],                    # K
            r["desc_3"],                    # L
            "",                             # M Выбор (editor fills)
            "",                             # N Свой заголовок
            "",                             # O Своё описание
            "FALSE",                        # P Одобрено
            "",                             # Q vh_video_id
            "",                             # R published_at
            r["thumb_1"],                   # S thumb_local_1
            r["thumb_2"],                   # T thumb_local_2
            r["thumb_3"],                   # U thumb_local_3
        ]
        values.append(row)

    run([
        "sheets", "spreadsheets", "values", "update",
        "--params", json.dumps({
            "spreadsheetId": SHEET_ID,
            "range": f"{TAB_NAME}!A1:U{len(values)}",
            "valueInputOption": "USER_ENTERED",
        }),
    ], payload={"values": values})
    print(f"wrote {len(values)} rows")

    # 3. Apply formatting + validation via batchUpdate
    col_widths = {
        0: 40,    # A  #
        1: 130,   # B  Видео
        2: 90,    # C  Предмет
        3: 220,   # D  Превью 1
        4: 220,   # E  Превью 2
        5: 220,   # F  Превью 3
        6: 180,   # G  Заголовок 1
        7: 180,   # H
        8: 180,   # I
        9: 260,   # J  Описание 1
        10: 260,  # K
        11: 260,  # L
        12: 90,   # M  Выбор
        13: 200,  # N  Свой заголовок
        14: 260,  # O  Своё описание
        15: 100,  # P  Одобрено
        16: 140,  # Q  vh_video_id
        17: 180,  # R  published_at
    }

    requests = []
    # Freeze row 1 and cols A-C
    requests.append({
        "updateSheetProperties": {
            "properties": {
                "sheetId": sheet_gid,
                "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 3},
            },
            "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
        }
    })
    # Column widths
    for col, px in col_widths.items():
        requests.append({
            "updateDimensionProperties": {
                "range": {"sheetId": sheet_gid, "dimension": "COLUMNS", "startIndex": col, "endIndex": col + 1},
                "properties": {"pixelSize": px},
                "fields": "pixelSize",
            }
        })
    # Hide S/T/U (cols 18-21)
    requests.append({
        "updateDimensionProperties": {
            "range": {"sheetId": sheet_gid, "dimension": "COLUMNS", "startIndex": 18, "endIndex": 21},
            "properties": {"hiddenByUser": True},
            "fields": "hiddenByUser",
        }
    })
    # Row heights for data rows (index 1..N)
    requests.append({
        "updateDimensionProperties": {
            "range": {"sheetId": sheet_gid, "dimension": "ROWS", "startIndex": 1, "endIndex": len(values)},
            "properties": {"pixelSize": 130},
            "fields": "pixelSize",
        }
    })
    # Wrap + middle align for all data
    requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_gid, "startRowIndex": 1, "endRowIndex": len(values),
                      "startColumnIndex": 0, "endColumnIndex": 18},
            "cell": {"userEnteredFormat": {
                "wrapStrategy": "WRAP",
                "verticalAlignment": "MIDDLE",
            }},
            "fields": "userEnteredFormat(wrapStrategy,verticalAlignment)",
        }
    })
    # Header formatting
    requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_gid, "startRowIndex": 0, "endRowIndex": 1,
                      "startColumnIndex": 0, "endColumnIndex": 21},
            "cell": {"userEnteredFormat": {
                "textFormat": {"bold": True},
                "backgroundColor": {"red": 0.93, "green": 0.95, "blue": 0.97},
                "horizontalAlignment": "CENTER",
                "verticalAlignment": "MIDDLE",
                "wrapStrategy": "WRAP",
            }},
            "fields": "userEnteredFormat(textFormat,backgroundColor,horizontalAlignment,verticalAlignment,wrapStrategy)",
        }
    })
    # Checkbox validation on col P (index 15)
    requests.append({
        "setDataValidation": {
            "range": {"sheetId": sheet_gid, "startRowIndex": 1, "endRowIndex": len(values),
                      "startColumnIndex": 15, "endColumnIndex": 16},
            "rule": {
                "condition": {"type": "BOOLEAN"},
                "strict": True,
                "showCustomUi": True,
            }
        }
    })
    # Dropdown 1/2/3 on col M (index 12)
    requests.append({
        "setDataValidation": {
            "range": {"sheetId": sheet_gid, "startRowIndex": 1, "endRowIndex": len(values),
                      "startColumnIndex": 12, "endColumnIndex": 13},
            "rule": {
                "condition": {
                    "type": "ONE_OF_LIST",
                    "values": [{"userEnteredValue": "1"}, {"userEnteredValue": "2"}, {"userEnteredValue": "3"}],
                },
                "showCustomUi": True,
                "strict": True,
            }
        }
    })
    # Center-align dropdown and checkbox columns
    requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_gid, "startRowIndex": 1, "endRowIndex": len(values),
                      "startColumnIndex": 12, "endColumnIndex": 13},
            "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER", "textFormat": {"fontSize": 16, "bold": True}}},
            "fields": "userEnteredFormat(horizontalAlignment,textFormat)",
        }
    })
    requests.append({
        "repeatCell": {
            "range": {"sheetId": sheet_gid, "startRowIndex": 1, "endRowIndex": len(values),
                      "startColumnIndex": 15, "endColumnIndex": 16},
            "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat.horizontalAlignment",
        }
    })

    run([
        "sheets", "spreadsheets", "batchUpdate",
        "--params", json.dumps({"spreadsheetId": SHEET_ID}),
    ], payload={"requests": requests})
    print(f"applied {len(requests)} formatting/validation requests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
