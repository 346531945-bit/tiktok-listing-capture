# -*- coding: utf-8 -*-
"""从证据包 SSR JSON 全量组装 tiktok-product-review 的 input_schema 输入，并附字段溯源。"""
import argparse
import json
from datetime import datetime
from pathlib import Path

PROV = "_provenance"


def pick_text(node):
    """从 TikTok rich_text / 文本节点中取纯文本。"""
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        if "text" in node and isinstance(node["text"], str):
            return node["text"]
        if "description_list" in node:
            return " | ".join(pick_text(x) for x in node["description_list"])
    return ""


def load_page(evidence_dir):
    d = Path(evidence_dir)
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    router = json.loads((d / "scripts" / "embedded___MODERN_ROUTER_DATA__.json").read_text(encoding="utf-8"))
    ld = router["loaderData"]
    pdp_key = next(k for k in ld if "pdp" in k)
    page = ld[pdp_key]
    idx, c3 = next((i, c["component_data"]) for i, c in enumerate(page["page_config"]["components_map"])
                   if isinstance(c.get("component_data"), dict) and "product_info" in c["component_data"])
    base = f".loaderData.{pdp_key}.page_config.components_map[{idx}].component_data"
    return manifest, c3, base


def main(evidence_dir, mode="M2", out_name="skill_input.json"):
    d = Path(evidence_dir)
    manifest, c3, base = load_page(d)
    pi = c3["product_info"]
    rev = c3.get("review_info", {})
    shop = c3.get("shop_info", {})
    aigc = c3.get("aigc_info", {})
    cats = c3.get("categories", [])
    prov = {}

    specs = {x.get("name"): x.get("value") for x in pi.get("specifications", []) if isinstance(x, dict)}
    desc_blocks = [x.get("text", "") for x in pi.get("desc_blocks", []) if isinstance(x, dict) and x.get("text")]
    price = pi.get("price", {})
    logistic = pi.get("logistic", {})
    ship_mod = pi.get("shipping_module", {})

    sku_list = []
    for s in pi.get("skus", []):
        attrs = {p.get("prop_name"): p.get("prop_value") for p in s.get("sku_sale_props", [])}
        sku_list.append({
            "sku_id": s.get("sku_id"), "attributes": attrs,
            "price": s.get("price", {}).get("sale_price_decimal") or s.get("price", {}).get("sale_price_format"),
            "stock": s.get("stock"), "status": s.get("status"),
        })

    reviews = []
    buyer_shows = []
    for r in rev.get("product_reviews", []):
        reviews.append({
            "review_id": r.get("review_id"), "rating": r.get("review_rating"),
            "text": r.get("review_text"), "sku_id": r.get("sku_id"),
            "is_verified_purchase": r.get("is_verified_purchase"),
            "review_time": r.get("review_time"),
        })
        imgs = [u for u in (r.get("display_image_url") or []) if isinstance(u, str)]
        if imgs:
            buyer_shows.append({"review_id": r.get("review_id"), "images": imgs})

    idx_file = d / "images" / "index.json"
    img_rows = json.loads(idx_file.read_text(encoding="utf-8")) if idx_file.exists() else []
    img_index = {x.get("url"): x for x in img_rows}
    media = []
    for i, im in enumerate(pi.get("images", [])):
        urls = im.get("url_list") or []
        if urls:
            w, h = im.get("width"), im.get("height")
            meta = img_index.get(urls[0], {})
            media.append({"slot": "main_or_detail", "index": i, "url": urls[0],
                          "local_file": "images/" + meta.get("file", ""),
                          "json_path": meta.get("json_path", ""),
                          "ratio": f"{w}:{h}" if w and h else None, "width": w, "height": h,
                          "ocr_text": None})
    for x in img_rows:
        if "error" not in x and x.get("category") in ("详情长图", "SKU 颜色图", "买家秀"):
            media.append({"slot": x["category"], "url": x["url"], "local_file": "images/" + x["file"],
                          "json_path": x.get("json_path", ""), "width": x.get("width"),
                          "height": x.get("height"), "ocr_text": None})

    listing = {
        "title": pi.get("title"),
        "selling_points": [t for t in desc_blocks if t.startswith("【")],
        "detail_copy": "\n".join(desc_blocks),
        "aigc_long_copy": aigc.get("long_text"),
        "aigc_faq": aigc.get("faq"),
        "attributes": specs,
        "price": {"real_price": price.get("real_price"), "min": price.get("min_sku_price"),
                  "max": price.get("max_sku_price"), "currency": price.get("currency")},
        "discount": [pick_text(x) for x in pi.get("lock_up_shipping", []) if pick_text(x)],
        "sku_list": sku_list,
        "shipping_info": {
            "free_shipping": logistic.get("free_shipping"),
            "shipping_fee": logistic.get("shipping_fee", {}).get("price_str"),
            "delivery_min_days": logistic.get("delivery_min_days"),
            "delivery_max_days": logistic.get("delivery_max_days"),
            "lead_time": logistic.get("lead_time"),
            "notes": [pick_text(x) for x in ship_mod.get("description_list", []) if pick_text(x)],
        },
        "after_sales": "missing_data: 页面退换/保修政策弹层未在 SSR 中展开",
        "reviews": reviews,
        "qa": "missing_data: questions 板块为异步加载，SSR 未含真实问答",
        "buyer_shows": buyer_shows,
    }
    prov["listing_data"] = {
        "title": base + ".product_info.title",
        "selling_points/detail_copy": base + ".product_info.desc_blocks[].text",
        "aigc_long_copy/aigc_faq": base + ".aigc_info.long_text / .faq",
        "attributes": base + ".product_info.specifications",
        "price": base + ".product_info.price",
        "discount": base + ".product_info.lock_up_shipping",
        "sku_list": base + ".product_info.skus + sale_props",
        "shipping_info": base + ".product_info.logistic + shipping_module",
        "reviews/buyer_shows": base + ".review_info.product_reviews",
    }

    inp = {
        "site_code": manifest.get("site_code", "US"),
        "review_mode": mode,
        "url": manifest["url"],
        "data_source": "page_audit",
        "link_type": "unknown",
        "category_info": {
            "category_path": " > ".join(c.get("category_name", "") for c in cats),
            "category_ids": [c.get("category_id") for c in cats],
            "site_rule_pack": f'rules/sites/{manifest.get("site_code", "US").lower()}.json',
        },
        "listing_data": listing,
        "media_list": media,
        "live_snapshot": {
            "captured_at": manifest["captured_at"],
            "price": price.get("min_sku_price"),
            "currency": price.get("currency"),
            "sales": pi.get("sold_count"),
            "rating": pi.get("review", {}).get("product_rating"),
            "review_count": pi.get("review", {}).get("review_count"),
            "total_reviews_in_feedback": rev.get("total_reviews"),
            "reviews": reviews,
            "qa": listing["qa"],
            "buyer_shows": buyer_shows,
            "stock": sum(s.get("stock", 0) or 0 for s in pi.get("skus", [])),
            "coupons": "missing_data: 未登录，优惠券中心未展开",
            "shop_identity": {
                "shop_name": shop.get("shop_name"), "shop_rating": shop.get("shop_rating"),
                "shop_sold_count": shop.get("sold_count"), "on_sell_product_count": shop.get("on_sell_product_count"),
                "shop_review_count": shop.get("review_count"),
                "note": "按 v0.5.3：仅作身份与社会证明记录，店铺动态服务比率不进 B9/B7、不建建议",
            },
        },
        "product_spu_info": "missing_data: 线上页面无 SPU 基准，B8↔SPU 子项降级为页面内一致性",
        PROV: prov,
        "source_files": {
            "dom_html": "dom.html",
            "router_json": "scripts/embedded___MODERN_ROUTER_DATA__.json",
            "visible_text": "visible_text.txt",
            "manifest": "manifest.json",
        },
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    out = d / out_name
    out.write_text(json.dumps(inp, ensure_ascii=False, indent=2), encoding="utf-8")
    print("生成:", out)
    print("类目:", inp["category_info"]["category_path"])
    print("规格", len(specs), "项 | SKU", len(sku_list), "个 | 描述块", len(desc_blocks),
          "| 评价", len(reviews), "条 | 买家秀", len(buyer_shows), "条 | 图片", len(media), "张")
    print("AI长文案", len(aigc.get("long_text") or ""), "字 | AI FAQ", len(aigc.get("faq") or ""), "字")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("evidence_dir")
    ap.add_argument("--mode", default="M2", choices=["M1", "M2"])
    ap.add_argument("--out", default="skill_input.json")
    a = ap.parse_args()
    main(a.evidence_dir, a.mode, a.out)
