# 来源目录

登记快照：2026-11-28。启用仅表示有适配器；当前可达性、覆盖和错误以采集回执为准。

以下60项为普通 `collect` 来源目录。0.2.0另提供可选的 `x-collect --account 账号名` 登录模式，账号由参数指定，不计入固定来源数量；详见 [X登录采集](docs/X_SESSION.md)。

| 来源ID | 名称 | 无账号默认启用 | 间隔（秒） | 独立发布方 |
|---|---|---:|---:|---|
| `cls` | 财联社 | 是 | 300 | cls |
| `cninfo` | 巨潮资讯网 | 是 | 300 | cninfo |
| `official` | 官方政策与宏观资料 | 是 | 300 | NBS |
| `reports_stock` | 东方财富·个股研报索引 | 是 | 1800 | eastmoney |
| `reports_industry` | 东方财富·行业研报索引 | 是 | 1800 | eastmoney |
| `reports_strategy` | 东方财富·策略研报索引 | 是 | 1800 | eastmoney |
| `reports_macro` | 东方财富·宏观研报索引 | 是 | 1800 | eastmoney |
| `reports_morning` | 东方财富·晨会研报索引 | 是 | 1800 | eastmoney |
| `wallstreetcn_live` | 华尔街见闻·快讯 | 是 | 300 | wallstreetcn |
| `wallstreetcn_news` | 华尔街见闻·新闻索引 | 是 | 300 | wallstreetcn |
| `nanhua_enchem` | 南华期货·能化 | 是 | 1800 | nanhua |
| `nanhua_black` | 南华期货·黑色 | 是 | 1800 | nanhua |
| `bbc_business` | BBC商业 | 是 | 900 | bbc |
| `bbc_world` | BBC国际 | 是 | 900 | bbc |
| `bloomberg_markets` | 彭博社·市场公开摘要 | 是 | 1800 | bloomberg |
| `bloomberg_technology` | 彭博社·科技公开摘要 | 是 | 1800 | bloomberg |
| `reuters_google_rss` | 路透社·免费标题索引 | 是 | 900 | reuters |
| `reuters_cna_business` | 路透社·CNA财经转载正文 | 是 | 900 | reuters |
| `x_public_reuters` | X公开主页·@Reuters | 是 | 300 | reuters |
| `x_public_reutersbiz` | X公开主页·@ReutersBiz | 是 | 300 | reuters |
| `x_public_business` | X公开主页·@business | 是 | 300 | bloomberg |
| `globenewswire` | GlobeNewswire公司新闻稿 | 是 | 900 | globenewswire |
| `fed` | 美联储公开发布 | 是 | 900 | fed |
| `report_archive` | report开源研报历史入口 | 是 | 86400 | eastmoney |
| `ths_realtime` | 同花顺·实时解盘 | 是 | 300 | tonghuashun |
| `eastmoney_live` | 东方财富·股市直播 | 是 | 300 | eastmoney |
| `eastmoney_analysis` | 东方财富·大盘分析 | 是 | 300 | eastmoney |
| `cls_market` | 财联社·盘面直播 | 是 | 300 | cls |
| `ths_interaction` | 同花顺·公司互动 | 是 | 600 | tonghuashun |
| `ths_announcements` | 同花顺·公开公告解读 | 是 | 600 | tonghuashun |
| `ths_premarket` | 同花顺·早盘必读 | 是 | 1800 | tonghuashun |
| `eastmoney_breakfast` | 东方财富·财经早餐 | 是 | 1800 | eastmoney |
| `eastmoney_announcements` | 东方财富·晚间公告快递 | 是 | 1800 | eastmoney |
| `eastmoney_evening` | 东方财富·财经晚报 | 是 | 1800 | eastmoney |
| `eastmoney_visits` | 东方财富·机构调研索引 | 是 | 1800 | eastmoney |
| `eastmoney_calendar` | 东方财富·财经日历 | 是 | 1800 | eastmoney |
| `cls_premarket` | 财联社·盘前题材挖掘 | 是 | 900 | cls |
| `cls_announcements` | 财联社·盘后公告集锦 | 是 | 900 | cls |
| `cls_morning` | 财联社·早间精选与股市避雷针 | 是 | 600 | cls |
| `cls_calendar` | 财联社·投资日历 | 是 | 1800 | cls |
| `cls_vip_catalog` | 财联社·VIP公开栏目目录 | 是 | 1800 | cls |
| `cls_vip_preview` | 财联社·VIP公开文章预览 | 是 | 1800 | cls |
| `kaipanla_news` | 开盘啦·公开每日资讯 | 是 | 1800 | kaipanla |
| `cls_vip_fulltext` | 财联社·VIP付费全文（未接通） | 否 | 300 |  |
| `kaipanla_theme` | 开盘啦·APP题材库（未接通） | 否 | 300 |  |
| `kaipanla_review` | 开盘啦·复盘啦数据（未接通） | 否 | 300 |  |
| `kaipanla_indicators` | 开盘啦·专有情绪强度指标（未接通） | 否 | 300 |  |
| `icviews` | 半导纵横 | 是 | 600 | icviews |
| `dramx` | 全球半导体观察 | 是 | 900 | dramx |
| `gasgoo` | 盖世汽车 | 是 | 600 | gasgoo |
| `ithome` | IT之家 | 是 | 900 | ithome |
| `nvidia_official` | 英伟达官方发布 | 是 | 900 | nvidia_official |
| `amd_official` | AMD官方发布 | 是 | 900 | amd_official |
| `asml_official` | ASML官方发布 | 否 | 300 |  |
| `tesla_official` | 特斯拉官方发布 | 否 | 300 |  |
| `tsmc_official` | 台积电官方发布 | 否 | 300 |  |
| `rsshub` | RSSHub扩展路由 | 否 | 300 |  |
| `x` | X公开账户 | 否 | 300 |  |
| `commodities` | 商品连续报价 | 否 | 300 |  |
| `experts` | 指定专家观点 | 否 | 300 |  |
