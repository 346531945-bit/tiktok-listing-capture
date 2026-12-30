---
name: tiktok-listing-capture
description: 只读取证并结构化 TikTok Shop 商品详情页，输出可按 JSON 路径逐字段核对的证据包、商品图片包、精简信息卡，以及可直接交给 tiktok-product-review 的 skill_input.json。适用于给出 shop.tiktok.com 商品链接后需要核实标题/价格/SKU/属性/描述/评价/图片来源、批量采集成交前数据、或为商品评审与运营优化准备输入数据的场景。本技能只采集与整理，不做评分、不给优化建议、不执行任何修改。
agent_created: true
---

# TikTok Shop 商品只读取证与结构化

## 用途与职责边界

将 TikTok Shop 商品详情页（PDP）转化为**可逐字段溯源**的结构化数据，作为 `tiktok-product-review` 等评审技能的输入层。

- 负责：通过已通过反爬挑战的浏览器会话取得渲染后页面，解析页面内嵌 SSR JSON，下载全部商品图片，输出字段核对表、精简信息卡与合规输入 JSON。
- 不负责：多角色打分、合规定级、优化建议、自动修改商品信息；也不实现或绕过平台 PoW 挑战算法。
- 只读约束：仅执行导航、滚动、点击「展开/See more」类只读控件、截图、读取 DOM 与网络响应；严禁点击加购、下单、修改商品或调用写接口。

## 触发条件

- 用户给出 `shop.tiktok.com/.../pdp/...` 链接并要求获取商品信息、核对字段来源、下载商品图片。
- 用户准备对预上架或已上架商品执行评审，需要先取得可信输入数据。
- 用户质疑某个字段值是否准确、来自页面的哪个位置。

若用户要求直接给出评分或优化建议，先在完成本技能采集后，将 `skill_input.json` 交接给 `tiktok-product-review`。

## 环境前置

1. Python 3.10+ 与 `playwright` 库；本机已安装 Chrome（脚本使用 `channel="chrome"`，不另下载浏览器）。缺失时执行 `python -m pip install playwright`。
2. 目标站点所在区域的网络出口可用。
3. 首次会话必须通过真实浏览器人工完成 PoW 挑战与登录；脚本复用该会话，不替代人工验证。

优先采用**Agent 启动独立 Chrome、用户只在窗口内完成一次验证**的方式，避免要求用户手动输入终端命令：

```bash
"/c/Program Files/Google/Chrome/Application/chrome.exe" --remote-debugging-port=9222 --user-data-dir="<workspace>/.workbuddy/collector-profile" --start-maximized "https://shop.tiktok.com/us/pdp/<slug>/<product_id>"
```

打开后请用户确认页面已正常显示商品详情，再接管该窗口执行采集。独立 profile 与用户日常 Chrome 完全隔离。

## 标准流程

以当前工作区为 `<workspace>`，脚本位于本技能 `scripts/` 目录。

1. **采集证据包**：执行 `pipeline.py attach "<url>" --mode M2 --root "<workspace>"`（或 `collector.py attach ...`）。
   - `attach` 接管 CDP 9222 窗口；`collect` 自行启动独立 profile（需先执行 `init`）。
   - 默认 `M2` 对应已上架 PDP 链接；预上架草稿另行指定 `M1`。
   - 产出 `evidence/TT_US_<mode>_<product_id>_<timestamp>/`，含 `dom.html`、`visible_text.txt`、`scripts/embedded___MODERN_ROUTER_DATA__.json`、`network/*.json`、`shots/S*.jpg`、`provenance.jsonl`、`manifest.json`。
2. **核对字段来源**：执行 `field_audit.py <evidence_dir>` 生成 `field_audit.html` / `.json`，列出核心字段的 JSON 路径与源码原始值。若需与此前报告对比，传入 `--compare <old_values.json>`。将核对表展示给用户确认后，再进入评审。
3. **下载图片并组装输入**：`pipeline.py` 已自动执行 `download_images.py`（产出 `images/index.json` 与 `contact_sheet.html`）与 `build_skill_input.py`（产出 `skill_input.json`，附 `_provenance` 路径映射）。
4. **补齐图片内文字**：执行 `make_ocr_sheets.py <evidence_dir>` 生成主图/详情图拼图，逐张视觉判读图内尺码表、材质/功效宣称与促销角标，将原文回填至 `skill_input.json` 的 `media_list[].ocr_text` 并记录 `ocr_source`。此步不可省略：B1/B2 的图内冲突与无依据宣称只能靠 OCR 发现。
5. **展示精简信息卡**：`make_summary.py` 生成 `summary.html`，按基础信息、规格、物流、素材与反馈分组，长文案折叠展示，供用户快速核对。
6. **交接到评审技能**：确认 `skill_input.json` 口径后，交给 `tiktok-product-review` 执行多角色打分与建议生成。

对已有证据包重跑后处理而不重新打开浏览器：`pipeline.py --evidence <evidence_dir> --mode M2 --skip-images`。

## 输出清单

| 文件 | 用途 |
|---|---|
| `scripts/embedded___MODERN_ROUTER_DATA__.json` | SSR 内嵌完整商品 JSON，字段溯源的权威数据源 |
| `dom.html` / `visible_text.txt` | 渲染后 HTML 与页面纯文本 |
| `network/*.json` | 捕获的商品/评价/店铺接口响应（若存在） |
| `shots/S*.jpg` | 逐屏视觉证据 |
| `provenance.jsonl` | 通用关键词探针的原文行号定位 |
| `field_audit.html` / `.json` | 核心字段「JSON 路径 + 原始值」核对表 |
| `images/index.json` / `contact_sheet.html` | 全部图片本地文件、原始 URL 与 JSON 路径 |
| `skill_input.json` | 按 `tiktok-product-review` 输入结构全量组装，含 `_provenance` |
| `summary.html` | 面向人工核对的精简商品信息卡 |

## 数据契约与边界

字段映射、缺失项判定与评审技能对接规则见 `references/data_contract.md`。核心纪律：

- 字段值一律取自 SSR JSON 原始值，禁止凭截图肉眼整理后直接写入评审输入。
- 无法取得的数据明确标为 `missing_data` 并写明原因，不得臆造。
- 后台经营指标（CTR/CVR/曝光/退货率等）不采集；店铺动态服务比率仅作身份记录，不进评分。
- 直连 HTTP 请求只会返回 PoW 挑战页（约 679 字节），不得将挑战页当作商品数据解析。

## 只读与安全约束

- 仅使用独立 profile 目录 `<workspace>/.workbuddy/collector-profile`，不读写用户日常浏览器数据。
- 不实现、不绕过反爬或风控逻辑；PoW 与登录必须由人工在真实浏览器中完成一次。
- 不点击任何交易类按钮，不提交任何表单，不调用平台写接口。
