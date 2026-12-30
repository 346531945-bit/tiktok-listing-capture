# -*- coding: utf-8 -*-
"""把 skill_input.json 转成适合人工核对的精简商品信息卡（HTML）。"""
import argparse
import json
from pathlib import Path


def e(s):
    return str(s if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main(evidence_dir):
    d = Path(evidence_dir)
    inp = json.loads((d / "skill_input.json").read_text(encoding="utf-8"))
    ld = inp["listing_data"]
    ls = inp["live_snapshot"]
    skus = ld.get("sku_list", [])
    colors = {}
    sizes = set()
    for s in skus:
        a = s.get("attributes", {})
        for k, v in a.items():
            if "color" in k.lower():
                colors[v] = colors.get(v, 0) + 1
            if "size" in k.lower():
                sizes.add(v)
    stock = sum(s.get("stock", 0) or 0 for s in skus)
    ship = ld.get("shipping_info", {})
    specs = ld.get("attributes", {})
    media = inp.get("media_list", [])
    cats = inp["category_info"]["category_path"]
    pid = inp["url"].rstrip("/").split("/")[-1]
    ratios = sorted({m.get("ratio") for m in media if m.get("ratio")})

    def row(k, v, note=""):
        return (f'<tr><td class="k">{e(k)}</td><td>{e(v)}</td>'
                + (f'<td class="n">{e(note)}</td>' if note else '<td class="n"></td>') + '</tr>')

    basics = "".join([
        row("商品 ID", pid),
        row("类目", cats),
        row("店铺", ls.get("shop_identity", {}).get("shop_name", ""),
            "评分 " + str(ls.get("shop_identity", {}).get("shop_rating", ""))),
        row("标题", ld.get("title", "")),
        row("价格区间", ld.get("price", {}).get("real_price", "")),
        row("SKU 结构", f'{len(colors)} 色 × {len(sizes)} 尺码 = {len(skus)} 个 SKU', "库存合计 " + str(stock)),
    ])
    spec_rows = "".join(row(k, v) for k, v in specs.items())
    ship_rows = "".join([
        row("运费", ship.get("shipping_fee"), "免邮" if ship.get("free_shipping") is True else "非包邮 / 有门槛"),
        row("预计送达", f'{ship.get("delivery_min_days")}–{ship.get("delivery_max_days")} 天', ship.get("lead_time", "")),
        row("促销/门槛", " | ".join(ld.get("discount", []))),
    ])
    trust_rows = "".join([
        row("商品评分", ls.get("rating"), f'评价 {ls.get("review_count")} 条'),
        row("已售", ls.get("sales"), "页面展示成交件数"),
        row("已采评价 / 买家秀", f'{len(ld.get("reviews", []))} 条 / {len(ld.get("buyer_shows", []))} 条', "SSR 首屏"),
        row("图片素材", f'{len(media)} 张', "尺寸 " + (", ".join(ratios) if ratios else "见 images/index.json")),
        row("描述块 / AI 文案 / FAQ",
            f'{len([t for t in (ld.get("detail_copy") or "").splitlines() if t])} 段 / '
            f'{len(ld.get("aigc_long_copy") or "")} 字 / {len(ld.get("aigc_faq") or "")} 字'),
    ])
    missing = "".join([
        f'<li>{e(inp.get(k, ""))}</li>' for k in ("product_spu_info",)
    ] + [
        '<li>真实问答 questions、优惠券：异步/未登录，本次未含</li>',
        '<li>退换与保修政策弹层：未展开</li>',
        '<li>图片内文字 OCR：默认为空，需补视觉识别后填入 media_list[].ocr_text</li>',
        '<li>店铺动态服务比率：按 v0.5.3 仅作身份记录，不进评分</li>',
    ])
    html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>商品信息简表</title><style>
body{{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:#f7f8fa;color:#1f2329;margin:0;padding:24px}}
.wrap{{max-width:940px;margin:0 auto}}
h1{{font-size:19px;margin:0 0 4px}}
.sub{{font-size:12px;color:#646a73;margin-bottom:18px}}
section{{background:#fff;border:1px solid #e5e6eb;border-radius:10px;margin-bottom:14px;overflow:hidden}}
h2{{font-size:14px;font-weight:600;margin:0;padding:11px 16px;background:#f2f3f5;border-bottom:1px solid #e5e6eb}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
td{{padding:9px 16px;border-bottom:1px solid #f0f1f3;vertical-align:top;line-height:1.55}}
tr:last-child td{{border-bottom:none}}
td.k{{width:150px;color:#646a73;white-space:nowrap}}
td.n{{width:200px;color:#86909c;font-size:12px}}
ul{{margin:0;padding:10px 16px 12px 32px;font-size:13px;line-height:1.8;color:#4e5969}}
details{{padding:9px 16px;font-size:13px;border-top:1px solid #f0f1f3}}
summary{{cursor:pointer;color:#1664ff;font-weight:500}}
pre{{white-space:pre-wrap;font-family:inherit;font-size:12px;color:#4e5969;line-height:1.7}}
</style></head><body><div class="wrap">
<h1>商品信息简表 — {e(pid)}</h1>
<div class="sub">来源：TikTok Shop 页面内嵌 SSR JSON（product_info / review_info / aigc_info / shop_info）· 采集于 {e(ls.get('captured_at',''))}</div>
<section><h2>基础信息</h2><table>{basics}</table></section>
<section><h2>规格属性（{len(specs)} 项）</h2><table>{spec_rows}</table></section>
<section><h2>价格与物流</h2><table>{ship_rows}</table></section>
<section><h2>内容素材与页面反馈</h2><table>{trust_rows}</table>
<details><summary>展开 AI 长文案（{len(ld.get('aigc_long_copy') or '')} 字）</summary><pre>{e(ld.get('aigc_long_copy',''))}</pre></details>
<details><summary>展开 AI FAQ（{len(ld.get('aigc_faq') or '')} 字）</summary><pre>{e(ld.get('aigc_faq',''))}</pre></details>
<details><summary>展开描述块原文</summary><pre>{e(ld.get('detail_copy',''))}</pre></details>
</section>
<section><h2>当前缺失 / 不参与评分</h2><ul>{missing}</ul></section>
</div></body></html>"""
    out = d / "summary.html"
    out.write_text(html, encoding="utf-8")
    print("生成:", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("evidence_dir")
    a = ap.parse_args()
    main(a.evidence_dir)
