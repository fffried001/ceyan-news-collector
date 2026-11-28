"""Bounded public market columns. Publisher commentary is never our analysis."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

from .domain import Collection, Document, now
from .industry_sources import Page
from .sources import text

SHANGHAI = timezone(timedelta(hours=8))
COVERAGE = "仅公开栏目最新有限窗口和来源摘要；不读取付费正文、账户、行情接口或全历史。发布方解读及归因未经本程序确认。"


def public_link(value, publisher):
    try:
        p = urlsplit(str(value or ""))
        port = p.port
    except ValueError:
        return None
    if p.scheme not in {"http", "https"} or p.username or p.password or port:
        return None
    host = p.hostname or ""
    if not (host == publisher or host.endswith("." + publisher)):
        return None
    return urlunsplit(("https", host, p.path, p.query, ""))


def phase(title):
    # These labels describe a publisher's named column, not a market judgement.
    for label, terms in (("盘前", ("盘前", "早间新闻", "早盘必读", "财经早餐", "投资日历")),
                         ("盘后", ("收评", "复盘", "连板股分析", "涨停分析")),
                         ("午间", ("午评", "午报")), ("盘中", ("点快评", "盘中", "异动"))):
        if any(term in title for term in terms):
            return label
    return "未指定"


def make_doc(source, record, title, url, summary, published, precision, **extra):
    return Document(id=source.provider + ":" + str(record), source_id=source.provider,
        source_name=source.publisher_name, source_record_id=str(record), title=title, url=url,
        body=text(summary)[:4000], published_at=published, publication_precision=precision,
        collected_at=now(), category="全球与市场", evidence_kind="opinion",
        content_status="feed_text" if text(summary) else "metadata_only",
        metadata={"upstream": source.publisher, "public_entry": source.url,
                  "column": source.name, "market_phase": phase(title),
                  "content_kind": "publisher_market_commentary", **extra}, limitations=[COVERAGE])


def result(source, docs, cursor):
    if not docs:
        raise ValueError(source.id + "_public_column_contract_changed")
    return Collection(source_id=source.id, status="partial", documents=docs,
        coverage=COVERAGE, cursor=docs[0].source_record_id)


class TonghuashunRealtime:
    id, name = "ths_realtime", "同花顺·实时解盘"
    provider, publisher, publisher_name = "ths", "tonghuashun", "同花顺"
    url = "https://stock.10jqka.com.cn/jiepan_list/index.shtml"
    interval_seconds = 300

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        raw = self.http.request("GET", self.url).content
        encoding = "gb18030" if re.search(br"charset\s*=\s*[\"']?(?:gb2312|gbk|gb18030)", raw[:3000], re.I) else "utf-8"
        page = Page(raw.decode(encoding))
        containers = [n for n in page.root.walk() if "list-con" in n.attrs.get("class", "").split()]
        docs, seen = [], set()
        for container in containers:
            for node in container.walk():
                if node.tag != "li":
                    continue
                links = [n for n in node.walk() if n.tag == "a"]
                if not links:
                    continue
                url = public_link(links[0].attrs.get("href"), "10jqka.com.cn")
                m = re.search(r"/(\d{8})/c(\d+)\.shtml$", url or "")
                if not m or m[2] in seen:
                    continue
                title = text(links[0].attrs.get("title") or links[0].content())
                if not title:
                    continue
                seen.add(m[2])
                date = re.search(r"(\d{2})月(\d{2})日\s+(\d{2}):(\d{2})", node.content())
                published, precision = None, "unknown"
                # The visible month/day/time corroborates the year in this article URL.
                if date and m[1][4:] == date[1] + date[2]:
                    try:
                        published = datetime.strptime(m[1] + date[3] + date[4], "%Y%m%d%H%M").replace(tzinfo=SHANGHAI).isoformat()
                        precision = "minute"
                    except ValueError:
                        pass
                summary = next((n.content() for n in links if "arc-cont" in n.attrs.get("class", "").split()), "")
                docs.append(make_doc(self, m[2], title, url, summary, published, precision))
                if len(docs) >= 40:
                    break
        return result(self, docs, cursor)


class EastmoneyMarket:
    provider, publisher, publisher_name = "eastmoney_news", "eastmoney", "东方财富"
    interval_seconds = 300

    def __init__(self, http, kind="live"):
        self.http, self.kind = http, kind
        self.id = "eastmoney_" + kind
        self.name = "东方财富·" + ("股市直播" if kind == "live" else "大盘分析")
        self.column = 406 if kind == "live" else 407
        self.url = "https://stock.eastmoney.com/a/" + ("cgszb" if kind == "live" else "cdpfx") + ".html"

    def collect(self, cursor=None):
        payload = self.http.request("GET", "https://np-listapi.eastmoney.com/comm/web/getNewsByColumns", params={
            "client": "web", "biz": "web_news_col", "column": self.column, "order": 1,
            "needInteractData": 0, "page_index": 1, "page_size": 30, "req_trace": uuid.uuid4().hex,
            "fields": "code,showTime,title,mediaName,summary,url,uniqueUrl", "types": "1,20"}).json()
        rows = (payload.get("data") or {}).get("list")
        if str(payload.get("code")) != "1" or not isinstance(rows, list):
            raise ValueError("eastmoney_market_contract_changed")
        docs, seen = [], set()
        for row in rows[:30]:
            record, title = str(row.get("code") or ""), text(row.get("title"))
            url = public_link(row.get("uniqueUrl"), "eastmoney.com")
            if not re.fullmatch(r"\d{15,24}", record) or record in seen or not title or not url:
                continue
            if not re.fullmatch(r"/a/" + record + r"\.html", urlsplit(url).path):
                continue
            seen.add(record)
            published, precision = None, "unknown"
            try:
                published = datetime.strptime(row["showTime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=SHANGHAI).isoformat()
                precision = "second"
            except (KeyError, TypeError, ValueError):
                pass
            doc = make_doc(self, record, title, url, row.get("summary"), published, precision)
            # One publisher article has one version across two discovery columns.
            # Actual discovery columns remain in the index's observations table.
            doc.metadata = {"upstream": self.publisher, "original_source_name": text(row.get("mediaName")),
                            "market_phase": phase(title), "content_kind": "publisher_market_commentary"}
            docs.append(doc)
        return result(self, docs, cursor)


class CLSMarket:
    id, name = "cls_market", "财联社·盘面直播"
    provider, publisher, publisher_name = "cls", "cls", "财联社"
    url = "https://www.cls.cn/subject/1103"
    interval_seconds = 300
    subject_id = 1103

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        page = Page(self.http.request("GET", self.url).content.decode("utf-8"))
        scripts = [n for n in page.root.walk() if n.tag == "script" and n.attrs.get("id") == "__NEXT_DATA__"]
        if len(scripts) != 1:
            raise ValueError("cls_market_subject_contract_changed")
        data = json.loads(scripts[0].content())["props"]["pageProps"]["data"]
        if data.get("id") != self.subject_id or not isinstance(data.get("articles"), list):
            raise ValueError("cls_market_subject_contract_changed")
        docs, seen = [], set()
        for row in data["articles"][:20]:
            record = str(row.get("article_id") or "")
            original = text(row.get("article_title"))
            if not re.fullmatch(r"\d+", record) or record in seen or not original:
                continue
            # Public teaser only, including for VIP entries. No article-page requests.
            telegraph = row.get("article_type") == -1
            bracket = re.match(r"【([^】]+)】", original) if telegraph else None
            title = bracket[1] if bracket else original[:90] if telegraph else original
            summary = original if telegraph else row.get("article_brief") or row.get("article_guide_text") or ""
            published, precision = None, "unknown"
            stamp = row.get("article_time")
            if isinstance(stamp, (int, float)) and not isinstance(stamp, bool) and stamp > 0:
                try:
                    published = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
                    precision = "second"
                except (ValueError, OSError, OverflowError):
                    pass
            seen.add(record)
            docs.append(make_doc(self, record, title, "https://www.cls.cn/detail/" + record,
                                 summary, published, precision, author=text(row.get("article_author")),
                                 subject_id=self.subject_id, article_type=row.get("article_type"),
                                 secondary_discovery=True))
        return result(self, docs, cursor)
