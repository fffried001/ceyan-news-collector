"""Bounded publisher metadata only. No accounts, browser challenges or article mirrors."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from .domain import Collection, Document, digest, now
from .sources import text


class Node:
    def __init__(self, tag="", attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def content(self):
        return "".join(child.content() if isinstance(child, Node) else child for child in self.children)


class Page(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]
        self.feed(raw)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in {"meta", "link", "img", "br", "hr", "input", "source", "wbr", "area", "embed"}:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def metadata(source, record, title, url, published=None, precision="unknown", summary="", **extra):
    return Document(id=source.id + ":" + str(record), source_id=source.id, source_name=source.name,
        source_record_id=str(record), title=text(title), url=url, body=text(summary)[:600],
        published_at=published, publication_precision=precision, collected_at=now(),
        category="产业与商品", evidence_kind=getattr(source, "evidence", "media_report"),
        content_status="feed_text" if summary else "metadata_only",
        metadata={"public_entry": source.url, **extra}, limitations=[source.coverage])


def result(source, docs, cursor=None):
    if not docs:
        # A rendered/challenge/changed page is not a successful empty news feed.
        raise ValueError(source.id + "_public_listing_contract_changed")
    return Collection(source_id=source.id, status="partial", documents=docs,
                      coverage=source.coverage, cursor=cursor)


class ICViews:
    id, name, interval_seconds = "icviews", "半导纵横", 600
    url = "https://www.icviews.cn/news/industDynamic"
    coverage = "产业动态和产品前沿两页公开目录，各最多15条；仅标题、摘要和来源标注时间，非全历史或事实真实性背书。"

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        docs = {}
        for url in (self.url, "https://www.icviews.cn/news/prodFront"):
            page = Page(self.http.request("GET", url).text)
            links = {n.attrs.get("href") for n in page.root.walk() if n.tag == "a"}
            for node in page.root.walk():
                if node.tag != "script":
                    continue
                script = node.content().strip()
                if not script.startswith("self.__next_f.push(") or not script.endswith(")"):
                    continue
                chunk = json.loads(script[len("self.__next_f.push("):-1])
                if len(chunk) < 2 or not isinstance(chunk[1], str):
                    continue
                for match in re.finditer(r'\{\s*"id"\s*:\s*\d+', chunk[1]):
                    row, _ = json.JSONDecoder().raw_decode(chunk[1][match.start():])
                    path = f'/news/{row.get("id")}/{row.get("type")}'
                    if path not in links or not row.get("title"):
                        continue
                    stamp = row.get("publishDate")
                    published = datetime.fromtimestamp(int(stamp) // 60000 * 60, timezone.utc).isoformat() if stamp else None
                    docs[path] = metadata(self, row["id"], row["title"], urljoin(url, path),
                        published, "minute" if published else "unknown", row.get("summary", ""))
        return result(self, list(docs.values())[:30])


class Dramx:
    id, name, interval_seconds = "dramx", "全球半导体观察", 900
    url = "https://www.dramx.com/Info/"
    coverage = "公开资讯目录最多20条及每轮最多5个日期核验；仅目录摘要，无会员资料。无绝对发布时间时保留未知，不换算相对时间。"

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        page = Page(self.http.request("GET", self.url).text)
        try:
            cached = json.loads(cursor or "{}")
        except ValueError:
            cached = {}
        docs, attempts, warnings = [], 0, []
        for node in page.root.walk():
            if "Article-box-cont" not in node.attrs.get("class", "").split():
                continue
            nodes = list(node.walk())
            anchor = next((a for h in nodes if h.tag == "h3" for a in h.walk() if a.tag == "a"), None)
            if anchor is None:
                continue
            path = anchor.attrs.get("href", "")
            if not re.fullmatch(r"/News/[\w-]+/\d{8}-\d+\.html", path):
                continue
            record = path.rsplit("-", 1)[-1].split(".")[0]
            url = urljoin(self.url, path)
            if record not in cached and attempts < 5:
                attempts += 1
                try:
                    raw = self.http.request("GET", url).text
                    # Absolute publisher date in article metadata/visible publication line only.
                    detail = Page(raw)
                    dates = [n.attrs.get("content", "") for n in detail.root.walk() if n.tag == "meta" and
                             (n.attrs.get("property") in {"article:published_time", "datePublished"} or n.attrs.get("name") in {"pubdate", "date", "publishdate"})]
                    dates.extend(n.content().strip() for n in detail.root.walk() if n.tag == "time" and
                                 re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?", n.content().strip()))
                    dates.extend(re.findall(r'(?:发布时间|發佈時間|发布日期|发布日期：|发布于|發表於)[\s:：]*([\d-]{10}(?:[ T][\d:]{5,8})?)', text(raw)))
                    if dates:
                        from .ingestion_sources import timestamp
                        cached[record] = timestamp(dates[0])
                except Exception as exc:
                    warnings.append(type(exc).__name__)
            published, precision = cached.get(record, (None, "unknown"))
            summary = next((n.content().strip() for n in nodes if "Article-essay" in n.attrs.get("class", "").split()), "")
            docs.append(metadata(self, record, anchor.content().strip(), url, published, precision, summary,
                                 date_verification="publisher_absolute" if published else "pending", url_date_hint=path.split("/")[-1][:8]))
            if len(docs) == 20:
                break
        current_ids = {d.source_record_id for d in docs}
        out = result(self, docs, json.dumps({k:v for k,v in cached.items() if k in current_ids}))
        if warnings:
            out.coverage += " 部分详情日期核验失败：" + ",".join(sorted(set(warnings)))
        return out


class Gasgoo:
    id, name, interval_seconds = "gasgoo", "盖世汽车", 600
    url = "https://auto.gasgoo.com/"
    coverage = "首页公开新闻链接最多60条；已实测RSS及文章页403，不绕过验证。只取标题/链接，URL日期仅作线索，发布时间未核验。"

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        page = Page(self.http.request("GET", self.url).text)
        docs = {}
        for a in page.root.walk():
            if a.tag != "a":
                continue
            url = urljoin(self.url, a.attrs.get("href", "")).split("#")[0]
            if urlsplit(url).hostname != "auto.gasgoo.com":
                continue
            match = re.fullmatch(r"/news/(\d{6})/(\d{2})I(\d+)C\d+\.shtml", urlsplit(url).path)
            title = a.attrs.get("title") or a.content().strip()
            if not match or not title or len(title) > 180:
                continue
            record = match[3]
            if record not in docs or len(title) > len(docs[record].title):
                docs[record] = metadata(self, record, title, url, url_date_hint=match[1]+match[2],
                    article_access="http_403_at_verification", date_verification="pending")
        return result(self, list(docs.values())[:60])


class ASML:
    id, name, interval_seconds = "asml_official", "ASML官方发布", 1800
    url = "https://investor.asml.com/news/press-releases-and-announcements"
    evidence = "official_release"
    coverage = "官方新闻目录当前页最多20条，日期仅到日；只保留标题和链接，不读取正文；公司声明未经独立核实。"

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        raw = self.http.request("GET", self.url).text
        pattern = r'class="nir-widget--news--date-time[^\"]*"[^>]*>([^<]+)</div>\s*<div[^>]*>\s*<span><a href="(/news-releases/[^\"]+)"[^>]*>(.*?)</a>'
        docs = []
        for date, path, title in re.findall(pattern, raw, re.S)[:20]:
            published = datetime.strptime(date.strip(), "%B %d, %Y").date().isoformat()
            docs.append(metadata(self, digest(path)[:24], title, urljoin(self.url,path), published, "day"))
        return result(self, docs)
