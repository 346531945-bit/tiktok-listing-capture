# 数据契约：SSR JSON → tiktok-product-review 输入

## 1. 权威数据源

渲染后 `dom.html` 中的 `<script type="application/json" id="__MODERN_ROUTER_DATA__">`。

路径模式：

```
.loaderData.<含 pdp 的路由键>.page_config.components_map[<i>].component_data
```

其中 `component_data` 含 `product_info`、`review_info`、`aigc_info`、`shop_info`、`categories`、`promotion_tag`、`benefit_info` 等。`collector.py` 使用 `dump_embedded_json()` 自动提取该节点；`build_skill_input.py` 动态定位 `pdp` 路由键与 `components_map` 索引，不硬编码索引 3。

直连 HTTP（`curl`/requests）返回的是约 679 字节的 PoW 挑战页（含 `ssr-challenge-config`、`sha256-leading-zero-v1`），不含任何商品字段，禁止作为数据源。

## 2. 字段映射表

| skill_input 字段 | SSR JSON 路径 | 说明 |
|---|---|---|
| `listing_data.title` | `product_info.title` | 标题原文 |
| `listing_data.detail_copy` / `selling_points` | `product_info.desc_blocks[].text` | 描述块；`【` 开头视为卖点 |
| `listing_data.aigc_long_copy` / `aigc_faq` | `aigc_info.long_text` / `.faq` | AI 长文案与 FAQ |
| `listing_data.attributes` | `product_info.specifications` | 规格属性字典（如 `Material`、`Chain material`） |
| `listing_data.price` | `product_info.price` | `real_price`、`min_sku_price`、`max_sku_price`、`currency` |
| `listing_data.discount` | `product_info.lock_up_shipping` | 促销与门槛文本 |
| `listing_data.sku_list` | `product_info.skus` + `sale_props` | 每 SKU 含颜色/尺码、价格、库存、状态 |
| `listing_data.shipping_info` | `product_info.logistic` + `shipping_module` | 运费、免邮、送达天数、备注 |
| `listing_data.reviews` / `buyer_shows` | `review_info.product_reviews` | 首屏评价原文、评分、验证购买、买家秀图片 |
| `live_snapshot` | `product_info.sold_count` / `.review` / `skus[].stock` | 已售、评分、评价数、库存、店铺身份 |
| `category_info.category_path` | `categories[].category_name` | 三级类目，用于匹配 `rules/sites/<site>.json` |
| `media_list` | `images.index.json` | 主图/轮播图、详情长图、SKU 色图、买家秀，含本地文件与 JSON 路径 |

每个字段在 `skill_input.json` 的 `_provenance` 中均有路径记录，便于逐条复查。

## 3. 图片来源

`download_images.py` 从以下四处提取 URL 并下载到 `images/`，生成 `index.json` 与 `contact_sheet.html`：

1. `product_info.images[]` → `main_XX.webp`（主图/轮播图）
2. `product_info.desc_blocks[type=image].image` → `desc_XX.webp`（详情长图）
3. `product_info.sale_props[].sale_prop_values[].image` → `sku_*.webp`（SKU 色图）
4. `review_info.product_reviews[].review_images` / `display_image_url` → `buyer_rXX_YY.webp`（买家秀）

`media_list[].ocr_text` 默认为 `null`。图片中若含尺码建议、材质宣称、促销角标，必须经视觉判读或 OCR 补齐，否则评审的 B1/B2 板块无法识别图内冲突。

## 4. 缺失项与禁止臆造

| 项目 | 状态 | 原因与处理 |
|---|---|---|
| `product_spu_info` | `missing_data` | 线上 PDP 无 SPU 基准；`tiktok-product-review` B8 子项按规则降级为页面内一致性 |
| `listing_data.qa` | `missing_data` | `questions` 板块异步加载，SSR 未含；需额外滚动/接口采集 |
| `live_snapshot.coupons` | `missing_data` | 未登录时优惠券中心不展开 |
| `listing_data.after_sales` | `missing_data` | 退换/保修政策弹层未在 SSR 中展开；需点击只读弹层补采 |
| 店铺动态服务比率 | 仅身份记录 | 按 `tiktok-product-review` v0.5.3，响应率/发货率/好评率不进 B9/B7、不建 `action_items` |
| CTR/CVR/曝光/退货率 | 不采集 | 评审技能不接收后台经营指标 |

## 5. 与评审技能的对接

- `review_mode`：已上架 PDP 链接默认 `M2`；预上架草稿使用 `M1`。若无法确认，先向用户确认，不默认按 M1 将评价/优惠判为 `mode_na`。
- `site_code`：从 URL 的 `/{region}/` 提取，对应 `rules/sites/<region>.json`。
- `data_source` 固定为 `page_audit`，`link_type` 默认 `unknown`。
- 本技能输出仅作为输入数据；评分矩阵、硬错误定级与建议单由 `tiktok-product-review` 负责。

## 6. 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `页面仍处于 PoW 挑战页` | 会话未完成验证或出口区域不可用 | 在已打开的 Chrome 窗口完成验证后重跑 `attach` |
| `embedded___MODERN_ROUTER_DATA__.json` 不存在 | 页面未成功加载或站点结构变更 | 检查 `dom.html` 大小与 `manifest.json`；不要基于挑战页继续组装 |
| 截图仅 1 张 | 页面为内部滚动容器或 `scrollY` 未变化 | 字段仍以 SSR JSON 为准；视觉证据可改用 `page.screenshot(full_page=True)` 补充 |
| 图片下载部分失败 | CDN 链接过期或防盗链 | `images/index.json` 会记录 `error`，不中断流程；对照 `json_path` 复查 |
