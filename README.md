# 公开资讯采集工具

作者：[JiaminFeng](https://github.com/fffried001)。工具来自策研（CeyanAI）的资讯采集实践；策研是 AI 赋能二级市场的解决方案提供者 www.ceyan.ai 。

用 Python 按需采集公开资讯，保存历史版本，查询并导出 JSONL。日常采集由程序完成，不调用大模型、不消耗模型 token。需要个性化时，把这个仓库交给 AI，告诉它你要哪些来源、哪些账号、什么频率和输出格式，让它调整配置或代码。

内置 60 个来源/栏目登记，包括财联社、华尔街见闻、东方财富、同花顺、巨潮资讯、路透标题索引与公开转载正文等；另有可选的 X 登录采集。**默认不会全部抓取，必须自己选择来源。** 完整目录见 [SOURCES.md](SOURCES.md)，网站当前是否可用以实际采集回执为准。

## 安装并跑通一个来源

需要 Python 3.11 或以上。Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m ceyan_news_collector sources
.\.venv\Scripts\python.exe -m ceyan_news_collector collect --source cls
.\.venv\Scripts\python.exe -m ceyan_news_collector search --source cls
```

macOS/Linux 使用 `python3` 和 `.venv/bin/python`。默认数据文件为 `data/news.sqlite3`；本次实机验证环境为 Windows、Python 3.13。

## 把需求告诉 AI，生成自己的配置

在支持读取、修改本地文件的 AI 编程工具中打开本仓库，可以直接复制下面的要求：

```text
先阅读 README.md、SOURCES.md 和相关代码。
我只要财联社、华尔街见闻快讯和路透财经转载正文，其他来源不采集。
请生成 examples/my-sources.json，并给出采集、查询和导出命令。
我希望每15分钟检查一次，请核对各来源的重访间隔，必要时修改对应适配器，
再给出适合我操作系统的定时运行方法。
优先用现有功能和配置，确实缺少时再改代码。
保留来源、原链接、发布时间和错误状态，不要把登录信息写入Git。
最后说明改了哪些文件，并验证配置和命令能运行。
```

X 账号也可以这样调整：

```text
我想用自己的X登录会话采集 ReutersBiz 和 business，每轮各检查40条，
每5分钟运行一次。请使用现有 x-collect 命令，生成运行脚本，
告诉我怎样在本机配置会话；同一账号不要同时跑免登录采集。
采集时不要调用大模型，也不要把Cookie写进代码或公开文件。
```

AI 修改代码、解释问题时，可能使用你所选 AI 工具的额度；配置完成后的常规采集不需要 AI 参与。更多提示词、文件入口与扩展方法见 [AI 个性化配置指南](docs/AI_CUSTOMIZATION.md)。

| 想调整什么 | 现在怎么调整 |
|---|---|
| 采集哪些来源 | `--source`，或 JSON 配置中的 `sources` 列表 |
| X 登录采集的账号、条数 | `x-collect --account ... --limit ...` |
| X 登录采集的最小重访间隔 | `x-collect --interval 秒数` |
| 其他来源的重访间隔、每轮读取量 | 修改对应适配器；可让 AI 定位和修改 |
| 每天几点或每隔多久启动 | 用操作系统的任务计划调用命令；每次命令只运行一轮 |
| 新网站、关键词筛选、输出格式 | 让 AI 先查已有能力，再修改相应模块并验证 |

## 按配置采集、查询和导出

配置文件只列出自己需要的来源，例如：

```json
{
  "sources": ["cls", "wallstreetcn_live", "reuters_cna_business"]
}
```

```powershell
.\.venv\Scripts\python.exe -m ceyan_news_collector collect --config examples/finance.json
.\.venv\Scripts\python.exe -m ceyan_news_collector search --query inflation --full
.\.venv\Scripts\python.exe -m ceyan_news_collector export --output data/news.jsonl
```

`examples/finance.json` 是另一份现成的财经组合示例。工具按来源保存游标和重访时间，间隔未到会返回 `scheduled_wait`；`--force` 用于人工复核。长期运行时只启动一个采集进程。

## X 登录采集：可选安装

0.2.0 已将开源工具 [twscrape](https://github.com/vladkens/twscrape) 接入 Python 包，按需安装：

```powershell
.\.venv\Scripts\python.exe -m pip install ".[x]"
.\.venv\Scripts\python.exe -m ceyan_news_collector x-collect --account ReutersBiz --limit 40
.\.venv\Scripts\python.exe -m ceyan_news_collector search --source x_session_reutersbiz
```

先在浏览器登录自己的采集账号，再按本机终端提示输入 `auth_token` 和 `ct0` 两个会话值。获取方法与定时运行配置见 [X 登录采集说明](docs/X_SESSION.md)。浏览器登录状态不会自动传给独立的 Python 程序。

2026年11月28日同账号实测：免登录取得 5 条，登录模式取得 40 条，约 3 秒完成；40 条是当轮设定的上限。该功能读取公开原帖，按条数和时长限制范围。无需购买官方 X API；账号限制、会话过期和接口变化仍可能影响使用。

不安装额外依赖时，仍可使用免登录来源 `x_public_reuters`、`x_public_reutersbiz`、`x_public_business`，公开主页通常只返回约 5 条原帖及置顶。

## 路透标题与正文

- `reuters_google_rss`：Google News 收录的路透标题、时间和跳转链接，没有正文。
- `reuters_cna_business`：从 CNA 官方财经 RSS 发现 Reuters 署名的公开转载，读取该转载页的完整可见正文。
- 指定文章读取命令支持 CNA 和 Yahoo Finance 的 Reuters 公开转载页：

```powershell
.\.venv\Scripts\python.exe -m ceyan_news_collector body --url "https://www.channelnewsasia.com/business/musk-says-google-interested-in-renting-more-computing-capacity-spacex-6589306"
```

路透官网免费正文直采尚未验证成功，未随包提供。转载正文以转载页版本为准。

## 结果、限制与开发

每条材料保留原题、正文、链接、发布与采集时间、内容状态和版本。`metadata_only` 是标题/目录，`feed_text` 是来源原帖或快讯，`partial_text` 是部分文字，`full_text` 是当前公开页面的完整可见正文。失败保留旧材料，相同版本不重复新增；真实修订另存历史。

源码分为来源适配器、采集调度、SQLite 存储和命令行入口；修改入口见 [AI 个性化配置指南](docs/AI_CUSTOMIZATION.md)。测试命令：

```powershell
.\.venv\Scripts\python.exe -m pip install ".[test]"
.\.venv\Scripts\python.exe -m pytest -q
```

代码采用 [MIT License](LICENSE)，第三方声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。软件包不包含新闻语料、数据库或登录信息。CNA 的[免费 RSS 说明](https://www.channelnewsasia.com/rss)限定个人、非商业使用；新闻内容的使用范围按各来源要求处理。

## 免责声明

- 本项目提供资讯采集与整理工具。第三方内容及观点归相应发布者，不代表作者或策研的认可；内容的著作权、商标和数据权益归各权利人。
- 采集结果可能存在延迟、遗漏、错误或中断，不保证准确性、完整性或持续可用性。相关信息不构成投资建议或收益承诺，使用者应独立核实并审慎决策，市场有风险。
- 代码的 MIT 许可不包含第三方新闻、研报及其他内容的转载、再分发或商业使用授权。使用者应确认所需权限，并遵守适用法律、来源网站条款及访问限制。
- 软件依 [MIT License](LICENSE) 按现状提供，不作明示或默示保证。责任范围以许可证及适用法律为准；本声明不排除依法不得免除的责任。

## 作者与联系方式

作者：[JiaminFeng](https://github.com/fffried001)。工具来自策研（CeyanAI）的资讯采集实践；策研是 AI 赋能二级市场的解决方案提供者。

- 策研总官网：[www.ceyan.ai](https://www.ceyan.ai/)
- 产品官网：[ceyanai.com](https://ceyanai.com/)

扫码添加作者微信，交流工具使用与来源接入。

<img src="docs/assets/wechat-qr.jpg" alt="作者微信二维码" width="240">
