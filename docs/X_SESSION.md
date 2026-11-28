# X 登录采集

安装可选依赖后，`x-collect` 通过开源客户端 twscrape 读取自己有权查看的公开账号时间线。普通公开资讯采集不需要这项依赖。

```powershell
.\.venv\Scripts\python.exe -m pip install ".[x]"
.\.venv\Scripts\python.exe -m ceyan_news_collector x-collect --account ReutersBiz --limit 40 --interval 300
```

## 在本机提供登录会话

1. 在浏览器登录自己用于采集的 X 账号。
2. 按 F12 打开开发者工具，进入 Application（应用）→ Cookies → `https://x.com`。
3. 找到 `auth_token` 和 `ct0`，按终端提示在本机输入这两个值。输入不回显，程序不需要账号密码。

Cookie 属于登录凭据，不要发到 AI 聊天、写入源码、提交 Git 或放进分享包。这个包不会自动读取浏览器的 Cookie 数据库，也不会替你购买或创建账号。

## 重复运行与定时采集

程序也接受 `CEYAN_X_AUTH_TOKEN`、`CEYAN_X_CT0` 两个环境变量。以 PowerShell 为例，可以隐藏输入，在当前终端会话中复用：

```powershell
$env:CEYAN_X_AUTH_TOKEN = [Net.NetworkCredential]::new('', (Read-Host 'auth_token' -AsSecureString)).Password
$env:CEYAN_X_CT0 = [Net.NetworkCredential]::new('', (Read-Host 'ct0' -AsSecureString)).Password
.\.venv\Scripts\python.exe -m ceyan_news_collector x-collect --account ReutersBiz --limit 40
.\.venv\Scripts\python.exe -m ceyan_news_collector x-collect --account business --limit 40
```

这些变量只供当前终端及其子进程使用。定时任务需要从自己的本机凭据配置加载；可以让 AI 根据操作系统生成脚本，但不要把真实值放入任务命令行。会话过期后重新登录并更新两个值即可。

## 参数与保存位置

| 参数 | 默认值 | 含义 |
|---|---|---|
| `--account` | `ReutersBiz` | 任意有效的公开账号名，可带或不带 `@` |
| `--limit` | `40` | 每轮最多检查的时间线记录数，1至100；排除转发、回复后，实际保存数可能更少 |
| `--seconds` | `60` | 本轮网络读取最长秒数，10至90 |
| `--interval` | `300` | 同一账号最小重访间隔，60至86400秒 |
| `--db` | `data/news.sqlite3` | 与普通来源共用的SQLite文件 |
| `--force` | 关闭 | 人工复核时忽略本地重访间隔 |

命令每次只运行一轮。资料来源ID为 `x_session_账号名小写`，可用已有 `search` 和 `export` 命令读取。同一账号建议选择登录或免登录其中一种模式。

会话临时数据库放在数据文件旁的 `private/x-session-*` 目录，运行结束后按确切文件名清理。回执应显示 `session_cache_removed: true`；若清理失败，先在本机处理该缓存，不要分享数据目录。客户端遥测已关闭，默认采用实测成功的 curl 后端，错误回执不输出上游响应正文或 Cookie。

## 实测范围

2026年11月28日，Windows、Python 3.13、twscrape 0.21.1 的一次同账号对照：

| 方式 | 原帖数 | 覆盖时间（北京时间） |
|---|---:|---|
| 免登录主页 | 5 | 11月28日00:30至07:15 |
| 登录时间线 | 40 | 11月26日08:15至11月28日07:15 |

登录采集约3秒完成，40条是人为设定的当轮上限。两种方式取得的最新帖子相同，增加的是历史覆盖；长时间运行、最大历史范围和完整性尚未验收。账号受限、会话过期和上游接口变化会导致失败，程序保留旧材料并返回错误。
