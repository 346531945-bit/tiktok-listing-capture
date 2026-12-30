# -*- coding: utf-8 -*-
"""TikTok Shop 只读页面采集器（v1.0，通用化）。

设计目标：解决「每个字段从哪里来、是否准确」的可核对问题。
- 复用本机 Chrome 的独立持久化 profile（首次人工通过 PoW/登录，后续自动复用会话）
- 或接管已由 Agent 启动、通过 CDP 开放的 Chrome 窗口（用户只需人工完成一次验证）
- 只做只读动作：导航、滚动、展开折叠文本、截图、读取 DOM 与网络响应
- 输出证据包：渲染后 HTML、全文纯文本、内嵌 JSON、商品接口响应、逐屏截图、字段溯源记录
- 绝不点击加购/下单/修改商品，不绕过平台风控，不使用任何写接口

用法（在工作区根目录执行）：
  python <skill>/scripts/collector.py init [--root <workspace>]
  python <skill>/scripts/collector.py collect <url> [--mode M2] [--out <name>] [--root <workspace>]
  python <skill>/scripts/collector.py attach <url> [--mode M2] [--out <name>] [--cdp-port 9222] [--root <workspace>]
  python <skill>/scripts/collector.py verify <evidence_dir>
"""

import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

SHOT_QUALITY = 85
MAX_SCREENS = 14
EXPAND_KEYWORDS = (
    "see more", "show more", "read more", "view all", "view details",
    "expand", "more details", "展开", "查看更多", "查看详情", "显示全部",
)

ROOT = Path.cwd()
PROFILE = ROOT / ".workbuddy" / "collector-profile"
EVIDENCE_ROOT = ROOT / "evidence"


def set_root(root):
    global ROOT, PROFILE, EVIDENCE_ROOT
    ROOT = Path(root).resolve()
    PROFILE = ROOT / ".workbuddy" / "collector-profile"
    EVIDENCE_ROOT = ROOT / "evidence"


def launch_context(pw):
    """启动独立 profile 的本机 Chrome；不触碰用户日常浏览器数据。"""
    PROFILE.mkdir(parents=True, exist_ok=True)
    return pw.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE),
        channel="chrome",
        headless=False,
        accept_downloads=True,
        no_viewport=True,
        args=["--start-maximized"],
    )


def cmd_init():
    """首次初始化会话：人工在打开的 Chrome 中完成 PoW 挑战与登录。"""
    print("即将打开独立 Chrome profile，请在该窗口中：")
    print("  1) 确认目标站点网络可用；2) 打开 shop.tiktok.com 通过挑战并按需登录；")
    print("  3) 确认能看到商品详情页后，回到本终端按 Enter 保存会话。")
    with sync_playwright() as pw:
        ctx = launch_context(pw)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://shop.tiktok.com/us/", wait_until="domcontentloaded", timeout=90000)
        input("\n完成页面验证后按 Enter 保存并关闭浏览器...")
        try:
            ctx.storage_state(path=str(PROFILE / "storage_state.json"))
        except Exception as exc:
            print("storage_state 保存失败（不影响 profile cookie）：", exc)
        ctx.close()
    print("会话已保存在:", PROFILE)


def safe_evaluate(page, expr, arg=None, default=None):
    """页面在挑战解算/客户端跳转时会销毁执行上下文，捕获后由调用方重试。"""
    try:
        return page.evaluate(expr) if arg is None else page.evaluate(expr, arg)
    except Exception:
        return default


def is_challenge(page):
    return safe_evaluate(page, """() => !!document.querySelector('meta[name="ssr-challenge-config"]')
        && (!document.body || document.body.innerText.trim().length < 100)""", default=True)


def expand_folded_blocks(page):
    """只点击「展开/See more」类只读控件，返回展开记录。"""
    logs = []
    for _ in range(8):
        candidates = safe_evaluate(page, """(kws) => {
            const out = [];
            for (const el of document.querySelectorAll('button,[role="button"],summary,a')) {
                const t = (el.innerText || el.getAttribute('aria-label') || '').trim().toLowerCase();
                if (t && kws.some(k => t.includes(k)) && el.getBoundingClientRect().width > 0) {
                    out.push({text: t.slice(0, 80), tag: el.tagName, cls: (el.className || '').toString().slice(0, 120)});
                }
            }
            return out;
        }""", list(EXPAND_KEYWORDS), default=[]) or []
        if not candidates:
            break
        clicked = False
        for c in candidates:
            try:
                locator = page.locator(f"{c['tag'].lower()}").filter(has_text=c["text"][:30]).first
                if locator.count() and locator.is_visible():
                    locator.click(timeout=1200)
                    logs.append({"action": "expand", **c, "at": datetime.now().isoformat(timespec="seconds")})
                    clicked = True
                    page.wait_for_timeout(350)
                    break
            except Exception:
                continue
        if not clicked:
            break
    return logs


def dump_embedded_json(html, out_dir):
    """提取页面内嵌 JSON：<script type="application/json" id="..."> 与全局变量赋值。"""
    found = []
    tag_pat = re.compile(r'<script([^>]*)>(.*?)</script>', re.S | re.I)
    assign_pat = [
        r'__UNIVERSAL_DATA_FOR_REHYDRATION__\s*=\s*(\{.*?\})\s*;',
        r'__INITIAL_STATE__\s*=\s*(\{.*?\})\s*;',
        r'__NEXT_DATA__\s*=\s*(\{.*?\})\s*;',
    ]
    for idx, (attrs, body) in enumerate(tag_pat.findall(html)):
        body = body.strip()
        sid = re.search(r'id="([^"]+)"', attrs)
        is_json_tag = 'application/json' in attrs.lower()
        if is_json_tag and body.startswith("{"):
            try:
                obj = json.loads(body)
                name = sid.group(1) if sid else f"json_{idx}"
                fn = out_dir / f"embedded_{name}.json"
                fn.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
                found.append({"file": fn.name, "pattern": f"script#id={name}", "bytes": fn.stat().st_size})
            except Exception:
                pass
        for pat in assign_pat:
            m = re.search(pat, body, re.S)
            if m:
                try:
                    obj = json.loads(m.group(1))
                    fn = out_dir / f"hydrated_{idx}.json"
                    fn.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
                    found.append({"file": fn.name, "pattern": pat.split(r"\s*=")[0], "bytes": fn.stat().st_size})
                except Exception:
                    pass
        if "self.__next_f.push" in body:
            chunks = re.findall(r'self\.__next_f\.push\(\[1,\s*("(?:[^"\\]|\\.)*")\]\)', body)
            if chunks:
                txt = "".join(json.loads(c) for c in chunks)
                fn = out_dir / f"rsc_{idx}.txt"
                fn.write_text(txt, encoding="utf-8")
                found.append({"file": fn.name, "pattern": "self.__next_f.push", "bytes": fn.stat().st_size})
    return found


def collect_provenance(page, evidence_dir):
    """按通用探针在渲染后文本中定位原文，产出逐条可核对的溯源记录。"""
    text = safe_evaluate(page, "() => document.body.innerText", default="") or ""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    probes = {
        "price": ["$", "Free shipping", "Shipping"],
        "attributes": ["Material", "Composition", "Chain material", "Pattern", "Style", "Season"],
        "trust": ["Add to cart", "sold", "rating", "Reviews"],
        "policy": ["Return", "Warranty", "See more", "See all"],
    }
    rows = []
    for field, keys in probes.items():
        for key in keys:
            hits = [i for i, l in enumerate(lines) if key.lower() in l.lower()]
            if hits:
                i = hits[0]
                ctx_lines = lines[max(0, i - 2): i + 3]
                rows.append({
                    "field_probe": field,
                    "keyword": key,
                    "source_type": "rendered_dom_text",
                    "locator": f"body.innerText line {i + 1} (context {max(1, i - 1)}-{min(len(lines), i + 3)})",
                    "raw_excerpt": " | ".join(ctx_lines),
                    "capture_time": datetime.now().isoformat(timespec="seconds"),
                })
    with open(evidence_dir / "provenance.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def cmd_collect(url, mode, out_name, cdp=False, cdp_port=9222):
    """cdp=False 启动独立 profile；cdp=True 接管已打开的 Chrome（--remote-debugging-port）。"""
    if not url.startswith("http"):
        raise ValueError("URL 必须以 http:// 或 https:// 开头")
    pid = re.search(r"(\d{15,})", url)
    tag = out_name or f"TT_US_{mode}_{pid.group(1) if pid else 'unknown'}_{datetime.now():%Y%m%d_%H%M%S}"
    out = EVIDENCE_ROOT / tag
    (out / "shots").mkdir(parents=True, exist_ok=True)
    (out / "network").mkdir(parents=True, exist_ok=True)
    (out / "scripts").mkdir(parents=True, exist_ok=True)
    net_log = []
    net_urls = []

    with sync_playwright() as pw:
        if cdp:
            browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{cdp_port}")
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
        else:
            ctx = launch_context(pw)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()

        def on_response(resp):
            ct = resp.headers.get("content-type", "")
            u = resp.url
            if "json" not in ct:
                return
            rec = {"url": u, "status": resp.status, "content_type": ct}
            net_urls.append(rec)
            low = u.lower()
            priority = any(k in low for k in ("product", "detail", "item", "pdp", "listing", "sku", "price", "review", "seller", "shop"))
            if len(net_log) < 40 and (priority or len(net_urls) <= 20):
                try:
                    data = resp.json()
                    if len(json.dumps(data)) <= 6_000_000:
                        n = len(net_log)
                        fn = out / "network" / f"resp_{n:02d}.json"
                        fn.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                        rec["file"] = fn.name
                        net_log.append(rec)
                except Exception:
                    pass

        page.on("response", on_response)
        print("打开:", url)
        page.goto(url, wait_until="domcontentloaded", timeout=90000)

        # PoW 挑战由真实浏览器 JS 自动解算；等待正文出现
        deadline = time.time() + 90
        while time.time() < deadline and is_challenge(page):
            page.wait_for_timeout(1500)
        page.wait_for_timeout(1500)
        if is_challenge(page):
            raise RuntimeError("页面仍处于 PoW 挑战页，请先在 Chrome 窗口完成验证后再运行采集")
        try:
            page.wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception:
            pass
        title = safe_evaluate(page, "() => document.title", default="") or ""
        print("页面标题:", title)

        expand_log = expand_folded_blocks(page)
        page.evaluate("() => window.scrollTo(0, 0)")
        page.wait_for_timeout(400)

        # 逐屏截图作为视觉证据（用 scrollBy，避免键盘焦点导致未滚动）
        shot_files = []
        for i in range(MAX_SCREENS):
            fn = out / "shots" / f"S{i + 1:02d}.jpg"
            page.screenshot(path=str(fn), type="jpeg", quality=SHOT_QUALITY)
            shot_files.append(fn.name)
            before = safe_evaluate(page, "() => window.scrollY", default=0) or 0
            safe_evaluate(page, "() => window.scrollBy(0, Math.max(400, Math.floor(window.innerHeight * 0.8)))")
            page.wait_for_timeout(350)
            after = safe_evaluate(page, "() => window.scrollY", default=before)
            if after is None or after <= before:
                break

        html = page.content()
        text = safe_evaluate(page, "() => document.body.innerText", default="") or ""
        (out / "dom.html").write_text(html, encoding="utf-8")
        (out / "visible_text.txt").write_text(text, encoding="utf-8")
        images = page.evaluate("""() => Array.from(document.querySelectorAll('img'))
            .filter(i => i.getBoundingClientRect().width > 40)
            .map(i => ({alt: i.alt || '', src: (i.src || '').slice(0, 300)})).slice(0, 60)""")
        prov = collect_provenance(page, out)
        if not cdp:
            ctx.close()

    embedded = dump_embedded_json(html, out / "scripts")
    m = re.search(r"tiktok\.com/([a-z]{2})/", url)
    manifest = {
        "url": url,
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "page_title": title,
        "challenge_page": "ssr-challenge-config" in html and len(text) < 200,
        "site_code": m.group(1).upper() if m else "US",
        "review_mode": mode,
        "data_source": "page_audit",
        "screenshots": shot_files,
        "network_json": net_log,
        "json_urls": net_urls[:80],
        "embedded_json": embedded,
        "expand_actions": expand_log,
        "provenance_rows": len(prov),
        "images_count": len(images),
        "note": "字段值并未自动臆造；请基于 dom.html / visible_text.txt / network/*.json 与逐屏截图逐条核对后组装 skill 输入。",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "images.json").write_text(json.dumps(images, ensure_ascii=False, indent=2), encoding="utf-8")
    print("证据包已生成:", out)
    print("截图", len(shot_files), "张 | 内嵌JSON", len(embedded), "个 | 商品接口响应", len(net_log), "个 | 溯源行", len(prov))


def cmd_verify(evidence_dir):
    d = Path(evidence_dir)
    m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    print("=== 证据包核对表 ===")
    for k in ("url", "captured_at", "page_title", "review_mode", "screenshots", "network_json", "embedded_json"):
        print(f"{k}: {m[k]}")
    p = d / "provenance.jsonl"
    if p.exists():
        print("\n--- 字段原文定位（请逐条确认）---")
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            r = json.loads(line)
            print(f"[{i:02d}] {r['field_probe']} / {r['keyword']} @ {r['locator']}\n     {r['raw_excerpt'][:180]}")


def main():
    ap = argparse.ArgumentParser(description="TikTok Shop 只读采集与证据留痕")
    ap.add_argument("--root", default=str(Path.cwd()), help="工作区根目录（证据包写入 <root>/evidence，profile 写入 <root>/.workbuddy/collector-profile）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="首次初始化独立 Chrome 会话（人工过 PoW / 登录）")
    c = sub.add_parser("collect", help="采集一条商品链接（独立 profile）")
    c.add_argument("url")
    c.add_argument("--mode", default="M2", choices=["M1", "M2"])
    c.add_argument("--out", default=None)
    a2 = sub.add_parser("attach", help="接管已打开的 Chrome（CDP）采集一条链接")
    a2.add_argument("url")
    a2.add_argument("--mode", default="M2", choices=["M1", "M2"])
    a2.add_argument("--out", default=None)
    a2.add_argument("--cdp-port", type=int, default=9222)
    v = sub.add_parser("verify", help="打印证据包字段核对表")
    v.add_argument("evidence_dir")
    a = ap.parse_args()
    set_root(a.root)
    if a.cmd == "init":
        cmd_init()
    elif a.cmd == "collect":
        cmd_collect(a.url, a.mode, a.out, cdp=False)
    elif a.cmd == "attach":
        cmd_collect(a.url, a.mode, a.out, cdp=True, cdp_port=a.cdp_port)
    else:
        cmd_verify(a.evidence_dir)


if __name__ == "__main__":
    main()
