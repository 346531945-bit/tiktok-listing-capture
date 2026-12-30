# -*- coding: utf-8 -*-
"""一键采集流水线：采集 → 下载图片 → 组装 skill 输入 → 字段核对表 → 简表。

示例：
  # 接管已打开的 Chrome（CDP 9222）并完成全部步骤
  python pipeline.py attach "https://shop.tiktok.com/us/pdp/.../1729..." --mode M2

  # 对已有证据包重跑后处理（不重新打开浏览器）
  python pipeline.py --evidence evidence/TT_US_M2_... --mode M2 --skip-images
"""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(script, *args):
    cmd = [sys.executable, str(HERE / script), *map(str, args)]
    print("\n>>>", " ".join(cmd))
    subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser(description="TikTok Shop 只读取证与 skill 输入组装流水线")
    ap.add_argument("action", nargs="?", choices=["attach", "collect"], default="attach",
                    help="attach=接管已打开的 Chrome（CDP）；collect=启动独立 profile 的 Chrome")
    ap.add_argument("url", nargs="?", help="商品链接；使用 --evidence 时可省略")
    ap.add_argument("--mode", default="M2", choices=["M1", "M2"])
    ap.add_argument("--out", default=None, help="证据包目录名（默认按商品 ID + 时间戳生成）")
    ap.add_argument("--evidence", default=None, help="已有证据包目录（跳过浏览器采集，仅重跑后处理）")
    ap.add_argument("--cdp-port", type=int, default=9222)
    ap.add_argument("--root", default=str(Path.cwd()))
    ap.add_argument("--compare", default=None, help="与此前报告值对比的 JSON 文件，传给 field_audit.py")
    ap.add_argument("--skip-images", action="store_true", help="跳过图片下载")
    ap.add_argument("--no-audit", action="store_true", help="跳过字段核对表")
    a = ap.parse_args()

    if a.evidence:
        d = Path(a.evidence).resolve()
        if not d.is_absolute():
            d = (Path(a.root) / d).resolve()
        if not (d / "manifest.json").exists():
            raise FileNotFoundError(f"证据包缺少 manifest.json: {d}")
    else:
        if not a.url:
            ap.error("未提供 --evidence 时必须给出商品 URL")
        cmd = [sys.executable, str(HERE / "collector.py"), "--root", a.root, a.action, a.url,
               "--mode", a.mode]
        if a.out:
            cmd += ["--out", a.out]
        if a.action == "attach":
            cmd += ["--cdp-port", str(a.cdp_port)]
        print("\n>>>", " ".join(cmd))
        subprocess.run(cmd, check=True)
        import re
        pid = re.search(r"(\d{15,})", a.url)
        if a.out:
            d = Path(a.root) / "evidence" / a.out
        else:
            prefix = f"TT_US_{a.mode}_{pid.group(1) if pid else 'unknown'}_"
            cands = sorted((Path(a.root) / "evidence").glob(prefix + "*"), key=lambda p: p.stat().st_mtime)
            d = cands[-1]

    if not a.skip_images:
        run("download_images.py", d)
    run("build_skill_input.py", d, "--mode", a.mode)
    if not a.no_audit:
        cmd = [sys.executable, str(HERE / "field_audit.py"), str(d)]
        if a.compare:
            cmd += ["--compare", str(a.compare)]
        print("\n>>>", " ".join(cmd))
        subprocess.run(cmd, check=True)
    run("make_summary.py", d)
    print("\n流水线完成，证据包:", d)


if __name__ == "__main__":
    main()
