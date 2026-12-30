# -*- coding: utf-8 -*-
"""将下载的主图/详情图拼成便于视觉判读的网格图（辅助补齐 media_list[].ocr_text）。"""
import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw


def main(evidence_dir, category="主图/轮播图,详情长图", per_sheet=9):
    d = Path(evidence_dir)
    idx = json.loads((d / "images" / "index.json").read_text(encoding="utf-8"))
    cats = set(category.split(","))
    rows = [x for x in idx if "error" not in x and x.get("category") in cats]
    out = d / "ocr_sheets"
    out.mkdir(exist_ok=True)
    cols, cw, ch = 3, 400, 520
    for cat in sorted(cats):
        sub = [x for x in rows if x.get("category") == cat]
        prefix = "main" if "主图" in cat else ("desc" if "详情" in cat else "other")
        for s in range(math.ceil(len(sub) / per_sheet)):
            chunk = sub[s * per_sheet:(s + 1) * per_sheet]
            R = math.ceil(len(chunk) / cols)
            sheet = Image.new("RGB", (cols * cw, R * ch), "white")
            draw = ImageDraw.Draw(sheet)
            for i, x in enumerate(chunk):
                im = Image.open(d / "images" / x["file"]).convert("RGB")
                im.thumbnail((cw - 10, ch - 36))
                ox = (i % cols) * cw + (cw - im.width) // 2
                oy = (i // cols) * ch + 28
                sheet.paste(im, (ox, oy))
                draw.text(((i % cols) * cw + 8, (i // cols) * ch + 6), x["file"], fill="black")
            fn = out / f"{prefix}_{s + 1}.jpg"
            sheet.save(fn, quality=88)
            print("生成:", fn, sheet.size)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("evidence_dir")
    ap.add_argument("--category", default="主图/轮播图,详情长图")
    ap.add_argument("--per-sheet", type=int, default=9)
    a = ap.parse_args()
    main(a.evidence_dir, a.category, a.per_sheet)
