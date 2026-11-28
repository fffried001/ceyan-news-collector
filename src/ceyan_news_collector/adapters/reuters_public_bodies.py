"""Explicit local research reads of Reuters-attributed public republications.

This is not registered as a collector source or a publication input.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit

from .domain import Document, digest, now

HOSTS = {"www.channelnewsasia.com", "finance.yahoo.com"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


def article_url(value):
    p = urlsplit(value)
    if (p.scheme != "https" or p.hostname not in HOSTS or p.username or p.password
            or p.port not in {None, 443} or p.query):
        raise ValueError("unregistered_reuters_republication_url")
    if p.hostname == "www.channelnewsasia.com":
        valid = re.fullmatch(r"/business/[a-z0-9-]+-[0-9]{6,10}", p.path)
    else:
        valid = re.fullmatch(r"/(?:[a-z0-9-]+/)*[a-z0-9-]+\.html", p.path)
    if not valid:
        raise ValueError("unregistered_reuters_republication_path")
    return urlunsplit((p.scheme, p.hostname, p.path, "", ""))


def clean(value):
    return re.sub(r"\s+", " ", value).strip()


class _ArticlePage(HTMLParser):
    def __init__(self, host):
        super().__init__(convert_charrefs=True)
        self.host, self.stack = host, []
        self.jsonld, self.script, self.script_depth = [], None, None
        self.paragraphs, self.paragraph, self.paragraph_depth = [], None, None
        self.source_blocks, self.source, self.source_depth = [], None, None
        self.main_depth, self.main_count, self.main_closed, self.gated = None, 0, False, False

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag in VOID:
            if tag == "br" and self.paragraph is not None:
                self.paragraph.append(" ")
            return
        self.stack.append(tag)
        depth = len(self.stack)
        classes = set(attrs.get("class", "").split())
        if tag == "script" and attrs.get("type") == "application/ld+json":
            self.script, self.script_depth = [], depth
        if (self.host == "www.channelnewsasia.com" and "block-field-blocknodearticlefield-content" in classes
                or self.host == "finance.yahoo.com" and attrs.get("data-testid") == "article-body"):
            self.main_count += 1
            self.main_depth = depth
        if self.main_depth is not None:
            if "paywall" in classes or attrs.get("data-paywall", "").casefold() == "true":
                self.gated = True
            if tag in {"p", "h2", "h3", "li"} and self.paragraph is None:
                self.paragraph, self.paragraph_depth = [], depth
        if "source" in classes and self.source is None:
            self.source, self.source_depth = [], depth

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
        if self.paragraph is not None and not any(t in {"script", "style"} for t in self.stack):
            self.paragraph.append(data)
        if self.source is not None:
            self.source.append(data)

    def handle_endtag(self, tag):
        if tag not in self.stack:
            return
        depth = len(self.stack) - self.stack[::-1].index(tag)
        if self.script_depth is not None and self.script_depth >= depth:
            self.jsonld.append("".join(self.script))
            self.script, self.script_depth = None, None
        if self.paragraph_depth is not None and self.paragraph_depth >= depth:
            value = clean("".join(self.paragraph))
            if value and value.casefold() not in {"advertisement", "advertisements"}:
                self.paragraphs.append(value)
            self.paragraph, self.paragraph_depth = None, None
        if self.source_depth is not None and self.source_depth >= depth:
            self.source_blocks.append(clean("".join(self.source)))
            self.source, self.source_depth = None, None
        if self.main_depth is not None and self.main_depth >= depth:
            self.main_closed, self.main_depth = True, None
        self.stack = self.stack[:depth - 1]


def _news_articles(value, depth=0):
    if depth > 32:
        raise ValueError("article_metadata_too_deep")
    if isinstance(value, dict):
        kind = value.get("@type")
        if kind == "NewsArticle" or isinstance(kind, list) and "NewsArticle" in kind:
            yield value
        for node in value.values():
            yield from _news_articles(node, depth + 1)
    elif isinstance(value, list):
        for node in value:
            yield from _news_articles(node, depth + 1)


def parse_public_reuters(raw, url):
    url = article_url(url)
    host = urlsplit(url).hostname
    page = _ArticlePage(host)
    page.feed(raw.decode("utf-8"))
    articles = []
    for value in page.jsonld:
        try:
            articles.extend(_news_articles(json.loads(value)))
        except (ValueError, TypeError, RecursionError):
            continue
    if len(articles) != 1:
        raise ValueError("reuters_republication_metadata_missing_or_ambiguous")
    article = articles[0]
    entity = article.get("mainEntityOfPage")
    canonical = entity.get("@id") if isinstance(entity, dict) else entity
    if not isinstance(canonical, str) or article_url(canonical) != url:
        raise ValueError("reuters_republication_identity_mismatch")
    title = article.get("headline")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("reuters_republication_title_missing")
    if host == "www.channelnewsasia.com":
        if not any(re.fullmatch(r"Source\s*:\s*Reuters", source, re.I) for source in page.source_blocks):
            raise ValueError("article_not_attributed_to_reuters")
        distributor = "CNA"
    else:
        provider = article.get("provider")
        if not isinstance(provider, dict) or provider.get("name", "").casefold() != "reuters":
            raise ValueError("article_not_attributed_to_reuters")
        distributor = "Yahoo Finance"
    body = "\n\n".join(page.paragraphs)
    free = article.get("isAccessibleForFree")
    if (page.gated or free is False or isinstance(free, str) and free.casefold() == "false"
            or page.main_count != 1 or not page.main_closed or len(body) < 160 or len(body) > 120000
            or body.endswith(("…", "...")) or any(x in body.casefold() for x in (
                "subscribe to read", "subscribe to continue", "sign in to continue reading", "read the full article"))):
        raise ValueError("public_complete_republication_unavailable")
    published = None
    try:
        stamp = datetime.fromisoformat(article.get("datePublished", "").replace("Z", "+00:00"))
        if stamp.tzinfo is not None:
            published = stamp.isoformat()
    except (ValueError, TypeError, AttributeError):
        pass
    return Document(
        id="reuters-local:" + digest(url)[:28], source_id="reuters_local_public_body",
        source_name="路透社 Reuters（" + distributor + "转载，本机研究）", source_record_id=url,
        title=clean(title), body=body, url=url, published_at=published,
        publication_precision="second" if published else "unknown", collected_at=now(),
        category="全球与市场", evidence_kind="media_report", content_status="full_text",
        source_version=hashlib.sha256(body.encode()).hexdigest(),
        metadata={"upstream": "reuters", "redistributed_by": distributor,
                  "distribution_scope": "local_research_only", "full_text_scope": "public_republished_page",
                  "source_published_at": article.get("datePublished"), "source_modified_at": article.get("dateModified"),
                  "body_completeness": "public_article_body", "body_parser_version": "reuters-public-republication.v1"},
        limitations=["读取公开转载页的完整可见正文，以转载页此版本为准；未核验与路透原站或新闻线版本完全相同。",
                     "仅本机研究样本，未登记为采集或发布输入；对外使用范围另行核实。"],
    )


def read_public_reuters(http, url):
    url = article_url(url)
    response = http.request("GET", url)
    return parse_public_reuters(response.content, url)
