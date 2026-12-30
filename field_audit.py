# -*- coding: utf-8 -*-
"""从证据包 __MODERN_ROUTER_DATA__ 提取核心字段并生成逐字段源码核对表。

用法：
  python field_audit.py <evidence_dir> [--compare <old_values.json>]
old_values.json 可选，格式为 {"field": "此前报告值"}，用于与源码原始值逐项对比。
"""
import argparse
import html as html_mod
import json
from pathlib import Path

from download_images import load_product


def find_product_info(obj, path=""):
    if isinstance(obj, dict):
        if "product_id" in obj and "title" in obj and "price" in obj:
            return obj, path
        for k, v in obj.items():
            got = find_product_info(v, f"{path}.{k}")
            if got:
                return got
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            got = find_product_info(v, f"{path}[{i}]")
            if got:
                return got
    return None


def main(evidence_dir, compare_file=None):
    d = Path(evidence_dir)
    src = d / "scripts" / "embedded___MODERN_ROUTER_DATA__.json"
    data = json.loads(src.read_text(encoding="utf-8"))
    pi, base = find_product_info(data)
    if not pi:
        raise RuntimeError("未在 __MODERN_ROUTER_DATA__ 中定位到 product_info")
    _, c3 = load_product(d)
    specs = {x["name"]: x["value"] for x in pi.get("specifications", []) if isinstance(x, dict) and "name" in x}
    props = {x.get("prop_name"): [v.get("prop_value") for v in x.get("sale_prop_values", [])]
             for x in pi.get("sale_props", []) if isinstance(x, dict)}
    price = pi.get("price", {})
    review = pi.get("review", {})
    seller = pi.get("seller", {})
    logistic = pi.get("logistic", {})
    desc_texts = [b.get("text", "") for b in pi.get("desc_blocks", []) if isinstance(b, dict) and b.get("text")]
    full_text = str(pi.get("title", "")) + " " + " ".join(desc_texts)
    claims = sorted({w for w in ("Hypoallergenic", "Nickel free", "Waterproof", "Anti-allergy", "No heat damage")
                     if w.lower() in full_text.lower()})

    rows = [
        ("product_id", "product_info.product_id", pi.get("product_id")),
        ("title", "product_info.title", pi.get("title")),
        ("price", "product_info.price.real_price / min_sku_price / max_sku_price",
         f'{price.get("real_price")} | min={price.get("min_sku_price")} max={price.get("max_sku_price")}'),
        ("shipping_fee", "product_info.logistic.shipping_fee.price_str",
         logistic.get("shipping_fee", {}).get("price_str")),
        ("free_shipping", "product_info.logistic.free_shipping", logistic.get("free_shipping")),
        ("delivery_days", "product_info.logistic.delivery_min_days / delivery_max_days",
         f'{logistic.get("delivery_min_days")}-{logistic.get("delivery_max_days")} 天'),
        ("sold_count", "product_info.sold_count", pi.get("sold_count")),
        ("product_rating", "product_info.review.product_rating_str", review.get("product_rating_str")),
        ("review_count", "product_info.review.review_count_str", review.get("review_count_str")),
        ("seller_name", "product_info.seller.name", seller.get("name")),
        ("specifications", "product_info.specifications", json.dumps(specs, ensure_ascii=False)),
        ("sale_props", "product_info.sale_props[].sale_prop_values", json.dumps(props, ensure_ascii=False)),
        ("sku_count", "product_info.skus", len(pi.get("skus", []))),
        ("image_count", "product_info.images", len(pi.get("images", []))),
        ("desc_blocks", "product_info.desc_blocks[].text", " | ".join(desc_texts[:3])),
        ("aigc_copy_chars", "aigc_info.long_text / .faq",
         f'long={len(c3.get("aigc_info", {}).get("long_text") or "")} faq={len(c3.get("aigc_info", {}).get("faq") or "")}'),
        ("detected_claims", "全文检索 title + desc_blocks 高风险词", ", ".join(claims) if claims else "未检出"),
        ("compliance", "product_info.compliance.contents", " | ".join(pi.get("compliance", {}).get("contents", []))),
    ]
    old = json.loads(Path(compare_file).read_text(encoding="utf-8")) if compare_file else {}
    out = []
    for key, jpath, actual in rows:
        actual_s = str(actual)
        old_s = str(old.get(key, "—"))
        verdict = "—" if not old else ("一致" if old_s == actual_s else "不一致")
        out.append({"field": key, "json_path": base + "." + jpath, "source_file": src.name,
                    "actual": actual_s, "previous_report": old_s, "verdict": verdict})

    (d / "field_audit.json").write_text(json.dumps({"product_info_path": base, "rows": out},
                                                   ensure_ascii=False, indent=2), encoding="utf-8")
    trs = []
    for r in out:
        badge = r["verdict"]
        cls = "ok" if badge == "一致" else ("bad" if badge == "不一致" else "na")
        trs.append(
            f'<tr><td class="k">{html_mod.escape(r["field"])}</td><td class="p"><code>{html_mod.escape(r["json_path"])}</code></td>'
            f'<td>{html_mod.escape(r["actual"])}</td><td class="old">{html_mod.escape(r["previous_report"])}</td>'
            f'<td><span class="{cls}">{badge}</span></td></tr>'
        )
    has_compare = bool(old)
    head = ("<th>此前报告值</th><th>判定</th>" if has_compare else "<th>说明</th>")
    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>字段级源码核对表</title><style>
body{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:#f7f8fa;color:#1f2329;margin:0;padding:28px}
h1{font-size:20px;margin:0 0 8px}.sub{color:#646a73;font-size:13px;margin-bottom:20px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e5e6eb;border-radius:8px;overflow:hidden;font-size:13px}
th{background:#f2f3f5;text-align:left;padding:10px 12px;font-weight:600;border-bottom:1px solid #e5e6eb}
td{padding:10px 12px;border-bottom:1px solid #f0f1f3;vertical-align:top;line-height:1.55}
td.k{font-weight:600;white-space:nowrap}td.p{max-width:260px;word-break:break-all}
code{font-size:11px;color:#5c6670;background:#f5f6f7;padding:2px 4px;border-radius:3px}
td.old{color:#8a1f1f;max-width:300px;word-break:break-word}
.ok{color:#1a7f37;background:#e8f6ec;padding:3px 8px;border-radius:4px;white-space:nowrap}
.bad{color:#c0392b;background:#fdecea;padding:3px 8px;border-radius:4px;white-space:nowrap}
.na{color:#646a73;background:#f2f3f5;padding:3px 8px;border-radius:4px;white-space:nowrap}
</style></head><body>
<h1>字段级源码核对表 — __PID__</h1>
<div class="sub">数据源：<code>dom.html</code> 内嵌 <code>&lt;script type="application/json" id="__MODERN_ROUTER_DATA__"&gt;</code> → <code>product_info</code>；每个字段均可按 JSON 路径直接复查。</div>
<table><thead><tr><th>字段</th><th>源码 JSON 路径</th><th>源码原始值（以此为准）</th>__HEAD__</tr></thead>
<tbody>__ROWS__</tbody></table></body></html>""".replace("__PID__", html_mod.escape(str(pi.get("product_id", "")))).replace("__HEAD__", head).replace("__ROWS__", "\n".join(trs))
    (d / "field_audit.html").write_text(html, encoding="utf-8")
    for r in out:
        print(f"[{r['verdict']}] {r['field']}: {r['actual'][:110]}")
    print("核对表:", d / "field_audit.html")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("evidence_dir")
    ap.add_argument("--compare", default=None, help="此前报告值 JSON 文件（可选）")
    a = ap.parse_args()
    main(a.evidence_dir, a.compare)
