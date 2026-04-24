"""Sheet UX v3 — move "Одобрено" checkbox right after the preview, so
editor doesn't have to scroll past title/description to approve.

New column order:
  A # | B Видео | C Предмет | D Вариант | E Превью | F Одобрено |
  G Заголовок | H Описание | I Свой заголовок | J Своё описание |
  K vh_video_id | L published_at | M thumb_local (hidden)

Preserves existing row data from the v2 layout.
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
    "Превью", "Одобрено",
    "Заголовок", "Описание",
    "Свой заголовок", "Своё описание",
    "vh_video_id", "published_at",
    "thumb_local",
]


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


def read_v2():
    """Read v2 layout (13 cols): A row_num, B video, C subject, D variant,
    E preview (formula), F title, G desc, H title_override, I desc_override,
    J approved, K vh_id, L published_at, M thumb_local."""
    data = gws([
        "sheets", "spreadsheets", "values", "get",
        "--params", json.dumps({
            "spreadsheetId": SHEET_ID,
            "range": f"{TAB_NAME}!A1:M",
            "valueRenderOption": "FORMULA",   # keep =IMAGE as-is
        }),
    ])
    rows = data.get("values") or []
    return rows[1:] if rows else []


def main():
    src_rows = read_v2()
    print(f"read {len(src_rows)} data rows")
    gid = get_tab_gid(TAB_NAME)

    # Clear
    gws([
        "sheets", "spreadsheets", "values", "clear",
        "--params", json.dumps({"spreadsheetId": SHEET_ID, "range": f"{TAB_NAME}!A1:Z"}),
    ], payload={})

    # Rewrite with approved moved to col F
    values = [HEADER]
    for r in src_rows:
        padded = list(r) + [""] * (13 - len(r))
        (rn, vid, subj, variant, preview, title, desc,
         title_ov, desc_ov, approved, vh_id, pub_at, thumb_local) = padded[:13]
        # Normalize approved (FORMULA mode keeps boolean literal TRUE/FALSE as strings)
        if isinstance(approved, bool):
            approved_cell = "TRUE" if approved else "FALSE"
        elif isinstance(approved, str) and approved.strip().upper() in ("TRUE", "FALSE"):
            approved_cell = approved.strip().upper()
        else:
            approved_cell = "FALSE"
        values.append([
            str(rn), vid, subj, str(variant),
            preview, approved_cell,
            title, desc,
            title_ov, desc_ov,
            vh_id, pub_at,
            thumb_local,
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

    N = len(values) - 1  # data rows
    col_widths = {
        0: 40,    # A  #
        1: 140,   # B  Видео
        2: 90,    # C  Предмет
        3: 70,    # D  Вариант
        4: 240,   # E  Превью
        5: 100,   # F  Одобрено
        6: 260,   # G  Заголовок
        7: 360,   # H  Описание
        8: 220,   # I  Свой заголовок
        9: 320,   # J  Своё описание
        10: 140,  # K  vh_video_id
        11: 180,  # L  published_at
    }

    requests = []
    # Freeze row + first 6 cols (so approved stays visible when scrolling right)
    requests.append({
        "updateSheetProperties": {
            "properties": {"sheetId": gid, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 6}},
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
    # Hide col M
    requests.append({
        "updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": 12, "endIndex": 13},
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
    # Global wrap + middle align
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 0, "endColumnIndex": 12},
            "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP", "verticalAlignment": "MIDDLE"}},
            "fields": "userEnteredFormat(wrapStrategy,verticalAlignment)",
        }
    })
    # Header style
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1,
                      "startColumnIndex": 0, "endColumnIndex": 13},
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
    # Alternating shading per 3-row block
    video_count = N // 3
    for video_idx in range(video_count):
        bg = ({"red": 0.97, "green": 0.98, "blue": 1.0}
              if video_idx % 2 == 0 else {"red": 1, "green": 1, "blue": 1})
        requests.append({
            "repeatCell": {
                "range": {"sheetId": gid, "startRowIndex": 1 + video_idx * 3,
                          "endRowIndex": 1 + (video_idx + 1) * 3,
                          "startColumnIndex": 0, "endColumnIndex": 12},
                "cell": {"userEnteredFormat": {"backgroundColor": bg}},
                "fields": "userEnteredFormat.backgroundColor",
            }
        })
    # Divider under each block
    for video_idx in range(video_count):
        row = 1 + video_idx * 3 + 2
        requests.append({
            "updateBorders": {
                "range": {"sheetId": gid, "startRowIndex": row, "endRowIndex": row + 1,
                          "startColumnIndex": 0, "endColumnIndex": 12},
                "bottom": {"style": "SOLID_MEDIUM", "color": {"red": 0.55, "green": 0.6, "blue": 0.68}},
            }
        })
    # Checkbox on col F (index 5)
    requests.append({
        "setDataValidation": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 5, "endColumnIndex": 6},
            "rule": {"condition": {"type": "BOOLEAN"}, "strict": True, "showCustomUi": True},
        }
    })
    # Вариант col (D, index 3) — bold big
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
    # Одобрено col (F, index 5) — centered
    requests.append({
        "repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 1 + N,
                      "startColumnIndex": 5, "endColumnIndex": 6},
            "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat.horizontalAlignment",
        }
    })
    # Title col (G, index 6) — bolder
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
