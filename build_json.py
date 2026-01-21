# -*- coding: utf-8 -*-
"""
build_json.py
将 Excel（分类/标题/简介/类型/视频URL）编译为 data/videos.json

- 读取所有 sheet（可通过 --sheet 指定单个 sheet）
- 输出 items: [{id, category, title, desc, type, url_b64}]
- url 不保存明文，保存为 base64：url_b64
"""

import argparse
import base64
import json
from pathlib import Path
from datetime import datetime

import openpyxl


REQUIRED_HEADERS = ["分类", "标题", "简介", "类型", "视频URL"]

# 允许常见的表头别名（避免用户手动改 Excel 时因大小写/空格导致识别失败）
HEADER_ALIASES = {
    "视频url": "视频URL",
    "视频Url": "视频URL",
    "视频URL ": "视频URL",
    "视频 URL": "视频URL",
    "分类 ": "分类",
    "标 题": "标题",
    "简 介": "简介",
    "类 型": "类型",
}


def b64(s: str) -> str:
    return base64.b64encode((s or "").encode("utf-8")).decode("utf-8")


def norm(v):
    if v is None:
        return ""
    # 同时处理全角空格
    return str(v).replace("\u3000", " ").strip()


def norm_header(v: str) -> str:
    s = norm(v)
    # 去掉多余空格（含中间空格），并做别名映射
    s2 = "".join(s.split())
    return HEADER_ALIASES.get(s2, s2)


def read_sheet(ws):
    # map header -> col index
    header_row = None
    header_map = {}
    for r in range(1, min(10, ws.max_row) + 1):
        row_vals = [norm_header(ws.cell(row=r, column=c).value) for c in range(1, ws.max_column + 1)]
        if any(v in REQUIRED_HEADERS for v in row_vals):
            header_row = r
            for idx, v in enumerate(row_vals, start=1):
                if v in REQUIRED_HEADERS:
                    header_map[v] = idx
            break

    missing = [h for h in REQUIRED_HEADERS if h not in header_map]
    if missing:
        raise ValueError(f"Sheet '{ws.title}' 缺少表头: {missing}；当前识别到: {list(header_map.keys())}")

    items = []
    for r in range(header_row + 1, ws.max_row + 1):
        cat = norm(ws.cell(row=r, column=header_map["分类"]).value)
        title = norm(ws.cell(row=r, column=header_map["标题"]).value)
        desc = norm(ws.cell(row=r, column=header_map["简介"]).value)
        typ = norm(ws.cell(row=r, column=header_map["类型"]).value).lower() or "video"
        url = norm(ws.cell(row=r, column=header_map["视频URL"]).value)

        if not (cat or title or url):
            continue

        items.append({
            "category": cat or "未分类",
            "title": title or "(未命名)",
            "desc": desc or "",
            "type": typ,
            "url_b64": b64(url),
        })
    return items


def make_ids(items):
    # stable id by order; also include date-time build stamp in metadata not id
    for i, it in enumerate(items, start=1):
        it["id"] = f"v{i:05d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--excel", required=True, help="Excel 路径")
    ap.add_argument("--out", default="data/videos.json", help="输出 json 路径")
    ap.add_argument("--sheet", default="", help="只读取指定 sheet（可选）")
    args = ap.parse_args()

    excel_path = Path(args.excel).expanduser().resolve()
    if not excel_path.exists():
        raise SystemExit(f"[ERROR] Excel 不存在: {excel_path}")

    wb = openpyxl.load_workbook(excel_path, data_only=True)

    sheet_names = [args.sheet] if args.sheet else wb.sheetnames
    all_items = []
    for name in sheet_names:
        ws = wb[name]
        all_items.extend(read_sheet(ws))

    if not all_items:
        raise SystemExit("[ERROR] 未读取到任何有效行（请检查表头与内容）")

    make_ids(all_items)

    out_path = Path(args.out).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source_excel": str(excel_path),
        "count": len(all_items),
        "items": all_items
    }

    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] 写入: {out_path}  (items={len(all_items)})")


if __name__ == "__main__":
    main()
