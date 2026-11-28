"""Bounded Bloomberg publisher RSS previews; article bodies are not requested."""
from __future__ import annotations

import re
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from .domain import Collection, Document, digest, now
from .sources import text


class BloombergFeed:
    channels = {"markets": "市场", "technology": "科技"}
    interval_seconds = 1800
    project = None
    max_items = 20

    def __init__(self, http, channel):
        self.http = http
        self.id = "bloomberg_" + channel
        self.name = "彭博社·" + self.channels[channel] + "公开摘要"
        self.url = "https://www.bloomberg.com/feeds/" + channel + "/news.rss"

    def collect(self, cursor=None):
        raw = self.http.request("GET", self.url).content
        if re.search(br"<!\s*(DOCTYPE|ENTITY)", raw.replace(b"\x00", b""), re.I):
            raise ValueError("bloomberg_rss_external_entities_rejected")
        root = ET.fromstring(raw)
        if root.tag != "rss" or root.find("channel") is None:
            raise ValueError("bloomberg_rss_contract_changed")
        docs, seen = [], set()
        for item in root.findall("./channel/item")[:self.max_items]:
            fields = {node.tag.rsplit("}", 1)[-1]: "".join(node.itertext()).strip() for node in item}
            title, url = text(fields.get("title")), fields.get("link", "")
            parsed = urlsplit(url)
            if (not title or parsed.scheme != "https" or parsed.hostname not in {"www.bloomberg.com", "bloomberg.com"}
                    or parsed.username or parsed.password or parsed.port not in {None, 443}
                    or not parsed.path.startswith(("/news/", "/opinion/"))):
                continue
            # Publisher GUID survives headline/URL edits and discovery in another channel.
            guid = fields.get("guid", "")
            record = guid if re.fullmatch(r"[A-Z0-9]{14}", guid) else "url-" + digest(url)[:28]
            if record in seen:
                continue
            seen.add(record)
            published = None
            try:
                stamp = parsedate_to_datetime(fields.get("pubDate", ""))
                if stamp.tzinfo is not None:
                    published = stamp.isoformat()
            except (TypeError, ValueError, OverflowError):
                pass
            # Ignore content:encoded even if present: this source contract is preview-only.
            body = text(fields.get("description"))[:600]
            opinion = parsed.path.startswith(("/opinion/", "/news/newsletters/"))
            docs.append(Document(
                id="bloomberg:" + record, source_id="bloomberg", source_name="彭博社 Bloomberg",
                source_record_id=record, title=title, url=url, body=body,
                published_at=published, publication_precision="second" if published else "unknown",
                collected_at=now(), category="观点与研报" if opinion else "全球与市场",
                evidence_kind="opinion" if opinion else "media_report",
                content_status="partial_text" if body else "metadata_only",
                metadata={"upstream": "bloomberg", "content_kind": "public_rss_preview",
                          "body_completeness": "summary_only", "source_timestamp": fields.get("pubDate"),
                          "author": fields.get("creator") or fields.get("author"),
                          "identity_basis": "publisher_guid" if record == guid else "article_url"},
                limitations=["彭博官方RSS公开摘要，最多600字；未取得文章正文。",
                             "发布时间来自RSS，不作为事件发生时间；观点和通讯单列为opinion。"],
            ))
        return Collection(source_id=self.id, status="partial" if docs else "empty", documents=docs,
                          coverage="彭博官方RSS当前窗口最多20条，每30分钟重访；公开摘要，不补历史、不读取付费正文。",
                          cursor=docs[0].source_record_id if docs else cursor)
