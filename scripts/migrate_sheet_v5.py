"""Sheet UX v5 — 2 checkboxes per row. Preview and title are inseparable
(title is burned into PNG), so they share one checkbox. Description is
picked separately.

Schema:
  A  #
  B  Видео
  C  Предмет
  D  Вариант
  E  Превью
  F  Заголовок
  G  ✓ Берём это           (pick_title — тайтл + превью как пара)
  H  Описание
  I  ✓ Берём это           (pick_desc)
  J  Свой заголовок         (если задан — PNG пересобирается при publish)
  K  Своё описание
  L  vh_video_id
  M  published_at
  N  thumb_local             (hidden)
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

HEADER = [
    "#", "Видео", "Предмет", "Вариант",
    "Превью", "Заголовок", "✓ Берём это",
    "Описание", "✓ Берём это",
    "Свой заголовок", "Своё описание",
    "vh_video_id", "published_at",
    "thumb_local",
]
N_COLS = len(HEADER)  # 14


def gws(args, payload=None):
    cmd = ["gws"] + list(args)
    if payload is not None:
        cmd += ["--json", json.dumps(payload, ensure_ascii=False)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"gws failed: {res.stderr}\n{res.stdout}")
    return json.loads(res.stdout) if res.stdout.strip() else {}


def get_tab_gid(tab):
    meta = gws([
        "sheets", "spreadsheets", "get",
        "--params", json.dumps({"spreadsheetId": SHEET_ID, "fields": "sheets.properties"}),
    ])
    for s in meta.get("sheets", []):
        if s["properties"]["title"] == tab:
            return s["properties"]["sheetId"]
    raise RuntimeError("tab not found")


def read_v4():
    """Read current v4 layout (15 cols) preserving formulas."""
    data = gws([
        "sheets", "spreadsheets", "values", "get",
        "--params", json.dumps({
            "spreadsheetId": SHEET_ID,
            "range": f"{TAB_NAME}!A1:O",
            "valueRenderOption": "FORMULA",
        }),
    ])
    rows = data.get("values") or []
    return rows[1:] if rows else []


def main():
    src = read_v4()
    print(f"read {len(src)} data rows")
    gid = get_tab_gid(TAB_NAME)

    gws([
        "sheets", "spreadsheets", "values", "clear",
        "--params", json.dumps({"spreadsheetId": SHEET_ID, "range": f"{TAB_NAME}!A1:Z"}),
    ], payload={})

    # v4 unpack: rn,vid,subj,variant,preview,_pick_thumb,title,_pick_title,desc,_pick_desc,title_ov,desc_ov,vh_id,pub_at,thumb_local
    values = [HEADER]
    for r in src:
        p = list(r) + [""] * (15 - len(r))
        (rn, vid, subj, variant, preview, _pt, title, _pti, desc, _pd,
         title_ov, desc_ov, vh_id, pub_at, thumb_local) = p[:15]
        values.append([
            str(rn), vid, subj, str(variant),
            preview, title, "FALSE",
            desc, "FALSE",
            title_ov, desc_ov,
            vh_id, pub_at,
            thumb_local,
        ])

    end_col = chr(ord("A") + N_COLS - 1)
    gws([
        "sheets", "spreadsheets", "values", "update",
        "--params", json.dumps({
            "spreadsheetId": SHEET_ID,
            "range": f"{TAB_NAME}!A1:{end_col}{len(values)}",
            "valueInputOption": "USER_ENTERED",
        }),
    ], payload={"values": values})
    print(f"wrote {len(values)} rows in {N_COLS} cols")

    N = len(values) - 1
    video_count = N // 3

    col_widths = {
        0: 40,    # A #
        1: 140,   # B Видео
        2: 90,    # C Предмет
        3: 70,    # D Вариант
        4: 220,   # E Превью
        5: 260,   # F Заголовок
        6: 70,    # G ✓ берём
        7: 380,   # H Описание
        8: 70,    # I ✓ берём
        9: 220,   # J Свой заголовок
        10: 300,  # K Своё описание
        11: 140,  # L vh_id
        12: 180,  # M published_at
    }

    requests = []
    # Freeze header + first 4 cols (video/subject/variant + preview visible always)
    requests.append({
        "updateSheetProperties": {
            "properties": {"sheetId": gid, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 4}},
            "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
        }
    })
    for col, px in col_widths.items():
        requests.append({
            "updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": col, "endIndex": col + 1},
                "properties": {"pixelSize": px},
                "fields": "pixelSize",
            }
        })
    # Hide col N (thumb_local, index 13)
    requests.append({
        "updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": 13, "endIndex": 14},
            "properties": {"hiddenByUser": True},
            "fields": "hiddenByUser",
        }
    })
    # Row heights
    requests.append({
        "updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "ROWS", "startIndex": 1, "endIndex": 1 + N},
            "properties": {"pixelSize": 135},
            "fields": "pixelSize",
        }
    })
    # Wrap + middle align
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 0, "endColumnIndex": 13},
            "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP", "verticalAlignment": "MIDDLE"}},
            "fields": "userEnteredFormat(wrapStrategy,verticalAlignment)",
        }
    })
    # Header style
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1,
                      "startColumnIndex": 0, "endColumnIndex": N_COLS},
            "cell": {"userEnteredFormat": {
                "backgroundColor": {"red": 0.18, "green": 0.22, "blue": 0.28},
                "horizontalAlignment": "CENTER",
                "verticalAlignment": "MIDDLE",
                "wrapStrategy": "WRAP",
                "textFormat": {"bold": True, "foregroundColor": {"red": 1, "green": 1, "blue": 1}},
            }},
            "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,verticalAlignment,wrapStrategy,textFormat)",
        }
    })
    # Block shading
    for vi in range(video_count):
        bg = ({"red": 0.97, "green": 0.98, "blue": 1.0}
              if vi % 2 == 0 else {"red": 1, "green": 1, "blue": 1})
        requests.append({
            "repeatCell": {
                "range": {"sheetId": gid, "startRowIndex": 1 + vi * 3, "endRowIndex": 1 + (vi + 1) * 3,
                          "startColumnIndex": 0, "endColumnIndex": 13},
                "cell": {"userEnteredFormat": {"backgroundColor": bg}},
                "fields": "userEnteredFormat.backgroundColor",
            }
        })
    # Dividers
    for vi in range(video_count):
        row = 1 + vi * 3 + 2
        requests.append({
            "updateBorders": {
                "range": {"sheetId": gid, "startRowIndex": row, "endRowIndex": row + 1,
                          "startColumnIndex": 0, "endColumnIndex": 13},
                "bottom": {"style": "SOLID_MEDIUM", "color": {"red": 0.55, "green": 0.6, "blue": 0.68}},
            }
        })
    # Two checkboxes: cols G (6), I (8)
    for col in (6, 8):
        requests.append({
            "setDataValidation": {
                "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                          "startColumnIndex": col, "endColumnIndex": col + 1},
                "rule": {"condition": {"type": "BOOLEAN"}, "strict": True, "showCustomUi": True},
            }
        })
        requests.append({
            "repeatCell": {
                "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                          "startColumnIndex": col, "endColumnIndex": col + 1},
                "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                "fields": "userEnteredFormat.horizontalAlignment",
            }
        })
    # Big bold Вариант
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 3, "endColumnIndex": 4},
            "cell": {"userEnteredFormat": {
                "horizontalAlignment": "CENTER",
                "textFormat": {"bold": True, "fontSize": 22, "foregroundColor": {"red": 0.45, "green": 0.5, "blue": 0.6}},
            }},
            "fields": "userEnteredFormat(horizontalAlignment,textFormat)",
        }
    })
    # Title col bolder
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


if __name__ == "__main__":
    main()
