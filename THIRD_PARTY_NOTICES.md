# 第三方来源与代码声明

| 项目 | 冻结提交 | 接入方式 |
| --- | --- | --- |
| manymore13/report-cli / MIT | 0d98dde87a6b295359ae68152ca2693428baef83 | 按公开列表协议实现东方财富五类增量适配器；修正JG列表身份字段和TotalPage分页口径；不运行下载器 |
| manymore13/report / Apache-2.0 | 985a8acd6de46ff1a62bd4855cf3ecb14b48583e | 获取冻结的eastmoney/today.json历史种子；不把旧档案称作当日更新，不循环下载完整SQLite档案 |
| newsnext/newsnow / MIT | 0f95b2c998dffbfd2ddbc51b47b5809887dc6b97 | 将server/sources/wallstreetcn.ts的公开快讯/新闻接口适配为Python，额外保留正文摘要与发布时间 |
| DIYgod/RSSHub / AGPL-3.0 | 9f0553d562e9caff528b6b2046895fc01577815c | 参考公开源协议定位南华研报目录；独立实现有界目录采集。支持标准RSS/Atom协议；未嵌入RSSHub服务端源码、未运行公共403演示实例 |
| openbq-org/OpenBB / Apache-2.0 | ae0268771f761b036996d81bd21522ce79d95415 | 使用RSS注册目录定位BBC和GlobeNewswire官方订阅；解析器独立实现，标注feed_text，不调用全文提取 |
| FreshRSS / AGPL-3.0 | 4e5e142cd08e99e56d0bcb5d71767079d5c6288c | 同一标准RSS/Atom协议兼容；本轮未启动第二套阅读器或复制其源码 |
| sansan0/TrendRadar / GPL-3.0 | 792bcc3928b1617bba09df34989fd5675c159b86 | 本轮不接其新闻解释、LiteLLM或通知链路；批量筛选沿用本机Codex受预算约束的路径 |
| akfamily/akshare / MIT | fac1e50ebf9b907960d6aab4c3df658559689f39 | 其相关研报源同为东方财富；不重复部署采集或增加一个独立证据来源 |

源码许可与上游数据获取/使用权是不同事项。接通公开索引不代表接通全部付费研报正文。X官方API需由使用者配置；本工具不读取浏览器Cookie。

NewsNow适配器的原始文件：https://github.com/newsnext/newsnow/blob/0f95b2c998dffbfd2ddbc51b47b5809887dc6b97/server/sources/wallstreetcn.ts

## NewsNow许可全文

MIT License

Copyright (c) 2024 ourongxing

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.


## report-cli许可全文

MIT License

Copyright (c) manymore13

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
