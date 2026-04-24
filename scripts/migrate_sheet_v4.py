"""Sheet UX v4 — per-component approval. Each variant row has 3 checkboxes:
one next to each component (превью / заголовок / описание). Редактор может
смешать: превью из №1, заголовок из №2, описание из №3.

Schema:
  A #
  B Видео
  C Предмет
  D Вариант
  E Превью                F "Превью?"       (checkbox)
  G Заголовок             H "Заголовок?"    (checkbox)
  I Описание              J "Описание?"     (checkbox)
  K Свой заголовок                          (applies if H is TRUE)
  L Своё описание                           (applies if J is TRUE)
  M vh_video_id
  N published_at
  O thumb_local                              (hidden)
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
    "Превью", "✓ это", "Заголовок", "✓ это", "Описание", "✓ это",
    "Свой заголовок", "Своё описание",
    "vh_video_id", "published_at",
    "thumb_local",
]
N_COLS = len(HEADER)  # 15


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


def read_v3():
    """Read v3 layout (13 cols) preserving preview formulas."""
    data = gws([
        "sheets", "spreadsheets", "values", "get",
        "--params", json.dumps({
            "spreadsheetId": SHEET_ID,
            "range": f"{TAB_NAME}!A1:M",
            "valueRenderOption": "FORMULA",
        }),
    ])
    rows = data.get("values") or []
    return rows[1:] if rows else []


def main():
    src = read_v3()
    print(f"read {len(src)} data rows")
    gid = get_tab_gid(TAB_NAME)

    gws([
        "sheets", "spreadsheets", "values", "clear",
        "--params", json.dumps({"spreadsheetId": SHEET_ID, "range": f"{TAB_NAME}!A1:Z"}),
    ], payload={})

    # v3: rn, vid, subj, variant, preview, approved, title, desc, t_ov, d_ov, vh, pub, thumb_local
    values = [HEADER]
    for r in src:
        p = list(r) + [""] * (13 - len(r))
        (rn, vid, subj, variant, preview, _approved_v3, title, desc,
         title_ov, desc_ov, vh_id, pub_at, thumb_local) = p[:13]
        values.append([
            str(rn), vid, subj, str(variant),
            preview, "FALSE",                     # превью + ✓
            title, "FALSE",                       # заголовок + ✓
            desc, "FALSE",                        # описание + ✓
            title_ov, desc_ov,
            vh_id, pub_at,
            thumb_local,
        ])

    # "A1:O{len}" — 15 cols
    end_col_letter = chr(ord("A") + N_COLS - 1)
    gws([
        "sheets", "spreadsheets", "values", "update",
        "--params", json.dumps({
            "spreadsheetId": SHEET_ID,
            "range": f"{TAB_NAME}!A1:{end_col_letter}{len(values)}",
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
        5: 50,    # F ✓
        6: 240,   # G Заголовок
        7: 50,    # H ✓
        8: 340,   # I Описание
        9: 50,    # J ✓
        10: 200,  # K Свой заголовок
        11: 280,  # L Своё описание
        12: 140,  # M vh_id
        13: 180,  # N published_at
    }

    requests = []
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
    # Hide col O (thumb_local), index 14
    requests.append({
        "updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": 14, "endIndex": 15},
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
                      "startColumnIndex": 0, "endColumnIndex": 14},
            "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP", "verticalAlignment": "MIDDLE"}},
            "fields": "userEnteredFormat(wrapStrategy,verticalAlignment)",
        }
    })
    # Header styled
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
                          "startColumnIndex": 0, "endColumnIndex": 14},
                "cell": {"userEnteredFormat": {"backgroundColor": bg}},
                "fields": "userEnteredFormat.backgroundColor",
            }
        })
    # Dividers between blocks
    for vi in range(video_count):
        row = 1 + vi * 3 + 2
        requests.append({
            "updateBorders": {
                "range": {"sheetId": gid, "startRowIndex": row, "endRowIndex": row + 1,
                          "startColumnIndex": 0, "endColumnIndex": 14},
                "bottom": {"style": "SOLID_MEDIUM", "color": {"red": 0.55, "green": 0.6, "blue": 0.68}},
            }
        })
    # Three checkboxes: cols F (5), H (7), J (9)
    for col in (5, 7, 9):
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
    # Вариант col big bold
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
                      "startColumnIndex": 6, "endColumnIndex": 7},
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
