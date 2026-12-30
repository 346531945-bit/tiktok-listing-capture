# -*- coding: utf-8 -*-
"""从证据包 SSR JSON 提取并下载全部商品图片，生成可核对的图片索引与联系表。"""
import argparse
import json
import re
import urllib.request
from pathlib import Path

SAFE = re.compile(r'[\\/:*?"<>|\s]+')


def fetch(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read()
    dest.write_bytes(data)
    return len(data)


def pick_url(img):
    if isinstance(img, str):
        return (img, None, None) if img.startswith("http") else (None, None, None)
    if not isinstance(img, dict):
        return None, None, None
    urls = img.get("url_list") or []
    if not urls or not isinstance(urls[0], str) or not urls[0].startswith("http"):
        return None, None, None
    return urls[0], img.get("width"), img.get("height")


def load_product(evidence_dir):
    d = Path(evidence_dir)
    router = json.loads((d / "scripts" / "embedded___MODERN_ROUTER_DATA__.json").read_text(encoding="utf-8"))
    ld = router["loaderData"]
    page = ld[next(k for k in ld if "pdp" in k)]
    c3 = next(c["component_data"] for c in page["page_config"]["components_map"]
              if isinstance(c.get("component_data"), dict) and "product_info" in c["component_data"])
    return c3["product_info"], c3


def main(evidence_dir):
    d = Path(evidence_dir)
    out = d / "images"
    out.mkdir(exist_ok=True)
    pi, c3 = load_product(d)
    jobs = []
    for i, im in enumerate(pi.get("images", []), 1):
        u, w, h = pick_url(im)
        if u:
            jobs.append((f"main_{i:02d}.webp", "主图/轮播图", u, w, h, f"product_info.images[{i - 1}]"))
    for i, b in enumerate(pi.get("desc_blocks", []), 1):
        if b.get("type") == "image":
            u, w, h = pick_url(b.get("image"))
            if u:
                jobs.append((f"desc_{i:02d}.webp", "详情长图", u, w, h, f"product_info.desc_blocks[{i - 1}].image"))
    for sp in pi.get("sale_props", []):
        for v in sp.get("sale_prop_values", []):
            u, w, h = pick_url(v.get("image"))
            if u:
                nm = SAFE.sub("_", f"sku_{sp.get('prop_name', 'x')}_{v.get('prop_value', 'x')}") + ".webp"
                jobs.append((nm, "SKU 颜色图", u, w, h,
                             f"product_info.sale_props[{sp.get('prop_name')}].{v.get('prop_value')}"))
    for ri, r in enumerate(c3.get("review_info", {}).get("product_reviews", []), 1):
        urls = r.get("review_images")
        if not urls:
            du = r.get("display_image_url")
            urls = [du] if isinstance(du, str) else (du or [])
        for ii, u in enumerate(urls, 1):
            if isinstance(u, str) and u.startswith("http"):
                jobs.append((f"buyer_r{ri:02d}_{ii:02d}.webp", "买家秀", u, None, None,
                             f"review_info.product_reviews[{ri - 1}].review_images"))

    index = []
    for fn, cat, u, w, h, path in jobs:
        dest = out / fn
        try:
            size = fetch(u, dest)
            index.append({"file": fn, "category": cat, "bytes": size, "width": w, "height": h,
                          "json_path": path, "url": u})
            print("OK", fn, size)
        except Exception as exc:
            print("FAIL", fn, exc)
            index.append({"file": fn, "category": cat, "error": str(exc), "json_path": path, "url": u})

    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    cards = "".join(
        f'<div class="c"><img src="{x["file"]}" loading="lazy"><div class="t">{x["file"]}</div>'
        f'<div class="m">{x["category"]} · {x.get("width", "")}×{x.get("height", "")}</div></div>'
        for x in index if "error" not in x
    )
    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>商品图片速览</title>
<style>body{font-family:-apple-system,"Microsoft YaHei",sans-serif;background:#f7f8fa;color:#1f2329;margin:0;padding:22px}
h1{font-size:18px;margin:0 0 6px}.sub{font-size:12px;color:#646a73;margin-bottom:16px}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:14px}
.c{background:#fff;border:1px solid #e5e6eb;border-radius:8px;overflow:hidden}
.c img{width:100%;height:210px;object-fit:contain;background:#fff;display:block}
.t{padding:8px 10px 2px;font-size:12px;font-weight:600}.m{padding:0 10px 9px;font-size:11px;color:#86909c}
</style></head><body><h1>商品图片速览</h1>
<div class="sub">来源：页面内嵌 SSR JSON 中的图片 URL，按类别下载到本地；查看 index.json 可追溯每张图的 JSON 路径。</div>
<div class="g">__CARDS__</div></body></html>""".replace("__CARDS__", cards)
    (out / "contact_sheet.html").write_text(html, encoding="utf-8")
    print("总计", len(index), "张；成功", sum(1 for x in index if "error" not in x), "张")
    print("联系表:", out / "contact_sheet.html")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("evidence_dir")
    a = ap.parse_args()
    main(a.evidence_dir)
