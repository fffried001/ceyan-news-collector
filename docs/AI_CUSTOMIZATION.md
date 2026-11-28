# 用 AI 调整采集工具

在 AI 编程工具中打开本仓库，用日常语言说明需要什么。AI 负责修改配置或代码；改好后由 Python 程序采集，不需要让 AI 逐条打开网页。

## 先说明四件事

- 来源：网站、栏目、X 账号，或一两个示例链接。
- 时间：多久检查一次，是否补读历史，每轮最多读取多少。
- 内容：只要标题、快讯还是正文，需要哪些主题或关键词。
- 输出：SQLite、JSONL，或希望新增的格式、字段和保存位置。

## 可以直接复制的要求

### 减少来源

```text
我只需要财联社和华尔街见闻快讯。请先看 SOURCES.md，
生成 examples/my-sources.json，只保留这两个来源，给出运行和查询命令。
不要修改其他来源，也不要默认启用全部采集。
```

### 增加 X 账号

```text
用现有 x-collect 命令采集 ReutersBiz、business 和我指定的另一个公开账号。
每轮每个账号最多检查40条，最小间隔5分钟，写入同一个SQLite文件。
请生成顺序运行脚本，说明本机会话配置，不把真实Cookie写进代码。
```

### 调整频率

```text
我在Windows上运行，希望财经资讯每15分钟检查一次。
请检查来源的 interval_seconds，并区分来源重访间隔和任务计划的启动间隔，
修改必要的代码，给出定时运行方法，再验证到期与未到期的行为。
```

### 增加新网站

```text
请尝试接入这个网站的公开资讯：[填写网址]。
先检查已有适配器能否复用，优先使用网站公开RSS或公开页面。
没有现成能力时再新增适配器，保留原链接、时间、正文状态和失败回执。
用真实公开页面做一次有界验证，说明能取得什么以及哪些内容没有接通。
```

### 增加筛选或导出格式

```text
采集后只导出与半导体、能源和美联储相关的记录，原始材料继续保留。
先检查现有search/export功能；不足时新增机械关键词筛选和CSV导出。
不要为每条资讯调用大模型。说明关键词筛选可能漏掉哪些内容。
```

## 给 AI 的代码入口

| 任务 | 入口 |
|---|---|
| 选择来源 | `SOURCES.md`、`examples/finance.json`、`cli.py` 的配置读取 |
| 一般采集与重访间隔 | `src/ceyan_news_collector/collector.py`，各适配器的 `interval_seconds` |
| 新网站解析与来源注册 | `src/ceyan_news_collector/adapters/`，其中 `ingestion_sources.py` 负责注册 |
| X 登录采集 | `src/ceyan_news_collector/x_session.py` |
| 命令与参数 | `src/ceyan_news_collector/cli.py` |
| 去重、修订、历史与查询 | `src/ceyan_news_collector/storage.py` |
| 正文完整性与来源记录 | `adapters/domain.py`、`adapters/reuters_public_bodies.py` |

增加新域名时，也要核对 `adapters/sources.py` 中的公开 HTTP 域名登记。`SOURCE_MANIFEST.json` 保存最初提取的适配器哈希；它帮助定位代码来源，不应拿旧哈希冒充修改后的版本。

## 改好后怎么验收

让 AI 给出改动文件、运行命令、一次实际结果和仍未验证的部分。检查是否只运行选中的来源、是否遵守间隔、失败是否保留已有数据，以及输出是否保留真实来源与时间。

AI 工具本身可能计费；常规 Python 采集没有模型调用。若另外要求自动翻译、摘要或语义分类，需另选实现并说明其成本，不能继续一概声称不消耗模型额度。
