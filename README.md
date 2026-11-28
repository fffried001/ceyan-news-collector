# 策研公开资讯采集工具

这是从[策研（CeyanAI）](https://ceyanai.com/)资讯采集器提取的独立 Python 工具。你可以按来源配置抓取公开资讯、保存历史版本、查询和导出结果。日常采集由程序执行，不调用大模型，不消耗模型token；不需要策研 PC、策研账号或原作者的数据目录。

官网：**[ceyanai.com](https://ceyanai.com/)**。作者微信二维码见文末，可交流工具使用、来源接入和策研产品。

已带入60个来源登记，其中49项在无账号配置时可运行；这是适配器目录，不表示49项外部网站此刻都能成功返回。2026年11月28日重点实测了路透标题索引、CNA路透财经转载正文，以及X的Reuters、ReutersBiz和彭博business公开主页。其他来源的实际状态看每次采集回执。

## 安装

需要 Python 3.11 或以上；本次实际验收环境是 Windows、Python 3.13。解压后进入包含本文件的目录，在 PowerShell 中执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m ceyan_news_collector sources
```

macOS/Linux 将上面的 Python 命令换为 `python3`，虚拟环境解释器路径换为 `.venv/bin/python`。这两个系统尚未实机验收。若需要单独解析公告PDF，可在同一虚拟环境安装 `.[pdf]`；基础采集不依赖PDF库。

完整来源ID见 [SOURCES.md](SOURCES.md)。本次干净环境的运行依赖版本保存在 `requirements-tested.txt`，需要复现同一组依赖时可先在虚拟环境安装该文件，再安装本工具。

## 先运行一个来源

```powershell
.\.venv\Scripts\python.exe -m ceyan_news_collector collect --source x_public_reutersbiz
.\.venv\Scripts\python.exe -m ceyan_news_collector search --source x_public_reutersbiz
```

默认将数据保存在当前目录的 `data/news.sqlite3`。再次运行时复用游标和来源间隔；间隔未到返回 `scheduled_wait`。`--force` 可跳过本地间隔，用于人工复核，日常运行通常不需要。

## 采集财经组合

```powershell
.\.venv\Scripts\python.exe -m ceyan_news_collector collect --config examples/finance.json
.\.venv\Scripts\python.exe -m ceyan_news_collector search --query inflation --full
.\.venv\Scripts\python.exe -m ceyan_news_collector export --output data/news.jsonl
```

示例组合包含：

| 来源ID | 内容 | 原适配器间隔 |
|---|---|---|
| `reuters_google_rss` | Google News收录的路透标题、时间和跳转链接，无文章正文 | 15分钟 |
| `reuters_cna_business` | CNA官方财经RSS发现的Reuters署名公开转载正文；每轮前3项加1项滚动补读 | 15分钟 |
| `x_public_reutersbiz` | ReutersBiz公开主页原帖 | 5分钟 |
| `x_public_business` | 彭博business公开主页原帖 | 5分钟 |

`x_public_reuters` 是路透综合账号，会混入体育等内容。X免登录页面通常仅展示约5条原帖及置顶，窗口可能陈旧；它不提供完整时间线。相邻窗口失去重叠会报告 `gap`。Reuters主账号、ReutersBiz、路透标题索引和CNA转载属于同一报道提供方；彭博RSS与business也归同一提供方。

每次 `collect` 只运行一轮。若需要定时执行，可由自己的任务计划程序每5分钟调用财经组合；工具仍按各来源间隔决定是否发请求。请只运行一个采集进程。

## 读取一篇指定的路透转载正文

```powershell
.\.venv\Scripts\python.exe -m ceyan_news_collector body --url "https://www.channelnewsasia.com/business/musk-says-google-interested-in-renting-more-computing-capacity-spacex-6589306"
```

也支持 `finance.yahoo.com` 的公开Reuters转载页。工具检查转载署名、正文容器和页面身份，保存当前转载页的完整可见文字；无法取得完整正文、登录/验证页或付费内容时会报错。转载页的内容和时间可能与路透原站或新闻线版本不同。此命令输出独立JSON文件，不启动采集或发布。

## 怎么读结果

每条材料保留原题、正文、原链接、发布及抓取时间、发布方、内容状态和版本。`published_at` 是来源报告的时间；`collected_at` 是本次取得时间。没有可核验日期时保持空值。

- `metadata_only`：标题/目录，不能当作已读正文。
- `feed_text`：原帖或来源快讯。
- `partial_text`：部分文字，不能当作全文。
- `full_text`：当前公开转载页的完整可见正文。

采集状态 `partial` 表示已返回有界窗口；`gap` 表示有缺口；`failed` 表示本次失败。失败保留旧材料，重复采集不会新增相同版本，真实修订另存历史。命令因来源错误返回退出码1，参数或文件错误返回2；完整结果看JSON回执。

`search` 默认显示正文前300字，加 `--full` 看完整文字。`export` 默认最多导出10,000条当前版本，可用 `--source`、`--query` 和 `--limit` 筛选；历史版本保存在SQLite的 `versions` 表。

## 来源与使用范围

本包只提供代码，不包含新闻语料、数据库、凭据、账号Cookie、模型记录或发布功能。使用者自行完成最终内容过滤和发布审核。CNA的[免费RSS说明](https://www.channelnewsasia.com/rss)注明个人、非商业使用；相关材料保留此使用范围提示，送入整理输入本身不授予对外使用权。其他来源也保留各自的授权要求。

公开页面可能变化、限流或中断，工具不会通过付费墙、验证页或登录获取内容。X官方API仅保留配置式适配框架，未用付费凭据验收；默认的公开主页采集无需密钥。

原采集适配器位于 `src/ceyan_news_collector/adapters/`。`SOURCE_MANIFEST.json` 记录提取文件及SHA256，便于核对本次冻结版本；此分享包不是原系统运行状态的权威入口。自有代码采用 [MIT License](LICENSE)，第三方代码及来源声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。代码许可不授予新闻内容、商标或作者微信二维码的使用权。

## 验证

```powershell
.\.venv\Scripts\python.exe -m pip install ".[test]"
.\.venv\Scripts\python.exe -m pytest -q
```

测试使用构造输入与临时目录，不访问原作者运行数据，也不发起模型或发布调用。

## 作者、策研与联系方式

作者：[JiaminFeng（fffried001）](https://github.com/fffried001)。这个开源工具来自策研资讯工具的实际开发，保留了可独立使用的采集、存储和查询部分。

**策研（CeyanAI）**提供市场观察、公开资讯整理和研究复盘工具，帮助使用者减少资料整理的重复劳动。产品与工具使用交流可访问官网或添加作者微信：

- 官网：[https://ceyanai.com/](https://ceyanai.com/)
- 开源仓库：[fffried001/ceyan-news-collector](https://github.com/fffried001/ceyan-news-collector)

<img src="docs/assets/wechat-qr.jpg" alt="作者个人微信二维码，扫码添加好友" width="280">

二维码由作者本人提供，仅用于添加微信和项目交流。
