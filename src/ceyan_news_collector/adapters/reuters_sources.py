"""Public Google News Reuters index. No article text is requested or inferred."""
from __future__ import annotations

import re
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from .domain import Collection, Document, digest, now
from .sources import text


class ReutersGoogleRSS:
    id = "reuters_google_rss"
    name = "路透社·免费标题索引"
    independent_provider = "reuters"
    interval_seconds = 900
    max_items = 100
    url = "https://news.google.com/rss/search?q=site%3Areuters.com%20when%3A1d&hl=en-US&gl=US&ceid=US%3Aen"

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        raw = self.http.request("GET", self.url).content
        if re.search(br"<!\s*(DOCTYPE|ENTITY)", raw.replace(b"\x00", b""), re.I):
            raise ValueError("reuters_rss_external_entities_rejected")
        root = ET.fromstring(raw)
        if root.tag != "rss" or root.find("channel") is None:
            raise ValueError("reuters_google_rss_contract_changed")
        docs, seen = [], set()
        for item in root.findall("./channel/item")[:self.max_items]:
            publisher = item.find("source")
            if publisher is None:
                continue
            publisher_url = urlsplit(publisher.get("url", ""))
            if (text(publisher.text).casefold() != "reuters" or publisher_url.scheme != "https"
                    or publisher_url.hostname not in {"reuters.com", "www.reuters.com"}
                    or publisher_url.username or publisher_url.password or publisher_url.port not in {None, 443}):
                continue
            title = re.sub(r"\s+-\s+Reuters$", "", text(item.findtext("title"))).strip()
            url = (item.findtext("link") or "").strip()
            parsed = urlsplit(url)
            if (not title or parsed.scheme != "https" or parsed.hostname != "news.google.com"
                    or parsed.username or parsed.password or parsed.port not in {None, 443}
                    or not parsed.path.startswith(("/rss/articles/", "/articles/"))):
                continue
            guid = (item.findtext("guid") or url).strip()
            if not guid or len(guid) > 4096 or guid in seen:
                continue
            seen.add(guid)
            published, source_timestamp = None, item.findtext("pubDate")
            try:
                stamp = parsedate_to_datetime(source_timestamp or "")
                if stamp.tzinfo is not None:
                    published = stamp.isoformat()
            except (ValueError, TypeError, OverflowError):
                pass
            docs.append(Document(
                id="reuters-google:" + digest(guid)[:28], source_id=self.id,
                source_name="路透社 Reuters（Google News索引）", source_record_id=guid,
                title=title, url=url, body="", published_at=published,
                publication_precision="second" if published else "unknown", collected_at=now(),
                category="全球与市场", evidence_kind="media_report", content_status="metadata_only",
                metadata={"upstream": "reuters", "discovered_via": "google_news_rss",
                          "publisher_url": publisher.get("url"), "source_timestamp": source_timestamp,
                          "timestamp_basis": "google_news_reported_publication_time",
                          "identity_basis": "google_news_guid", "body_completeness": "headline_only"},
                limitations=["仅Google News收录的路透标题、时间和跳转链接，未取得路透新闻正文。",
                             "时间来自索引；近一天最多100条，每15分钟重访，未证明全部收录或实时完整。"],
            ))
        return Collection(source_id=self.id, status="partial" if docs else "empty", documents=docs,
                          coverage="Google News路透近一天索引，最多100条，每15分钟；仅标题，无正文和完整性保证。",
                          cursor=docs[0].source_record_id if docs else cursor)
