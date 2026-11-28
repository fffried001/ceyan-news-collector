"""Public collectors with pinned upstream provenance; no login or full-report inference.

Adapters use the public protocols documented in the named projects. NewsNow's
MIT WallstreetCN adapter is translated; its notice is in THIRD_PARTY_NEWS.md.
RSSHub/FreshRSS protocols are supported without embedding their server code.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree as ET

from .domain import Collection, Document, digest, now
from .sources import CLS, CNInfoListings, SharedOfficialDocuments, UnconfiguredSource, text, parse_pdf_bytes

PINS = {
    "report-cli": ("manymore13/report-cli", "0d98dde87a6b295359ae68152ca2693428baef83", "MIT"),
    "report": ("manymore13/report", "985a8acd6de46ff1a62bd4855cf3ecb14b48583e", "Apache-2.0"),
    "NewsNow": ("newsnext/newsnow", "0f95b2c998dffbfd2ddbc51b47b5809887dc6b97", "MIT"),
    "RSSHub": ("DIYgod/RSSHub", "9f0553d562e9caff528b6b2046895fc01577815c", "AGPL-3.0"),
    "OpenBB": ("openbq-org/OpenBB", "ae0268771f761b036996d81bd21522ce79d95415", "Apache-2.0"),
}


def timestamp(value):
    """Unknown dates stay unknown; local publisher times use Asia/Shanghai."""
    if not value:
        return None, "unknown"
    try:
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if len(str(value)) == 10:
            return date.date().isoformat(), "day"
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone(timedelta(hours=8)))
        return date.isoformat(), "second"
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                return None, "unknown"
            return date.isoformat(), "second"
        except (ValueError, TypeError):
            return None, "unknown"


class EastmoneyReports:
    """List endpoint contract from report-cli; the five lists share one upstream."""
    kinds = {"stock": (0, "个股"), "industry": (1, "行业"), "strategy": (2, "策略"),
             "macro": (3, "宏观"), "morning": (4, "晨会")}
    interval_seconds = 1800
    project = "report-cli"

    def __init__(self, http, kind):
        self.http, self.kind = http, kind
        self.id, self.name = "reports_" + kind, "东方财富·" + self.kinds[kind][1] + "研报索引"

    def collect(self, cursor=None):
        try:
            saved = json.loads(cursor) if cursor else {}
        except ValueError:
            saved = {}
        current = datetime.now(timezone(timedelta(hours=8))).date()
        # First page revisits corrections; a second page rolls through the same
        # fixed 30-day window, then advances the historical window.
        end = saved.get("backfill_end", current.isoformat())
        page = max(1, int(saved.get("page", 2)))
        docs, seen, windows, errors = [], set(), [], []
        for backfill, page_no, cutoff in ((False, 1, current.isoformat()), (True, page, end)):
            finish = datetime.fromisoformat(cutoff).date()
            begin = (finish - timedelta(days=29)).isoformat()
            params = {"pageSize": 30, "pageNo": page_no, "beginTime": begin, "endTime": cutoff,
                      "industryCode": "*", "orgCode": "", "rcode": ""}
            try:
                if self.kind == "stock":
                    # qType must NOT be sent to list2: it can silently return industry rows.
                    params.update(code="*", p=page_no, pageNum=page_no, pageNumber=page_no,
                                  rating=None, ratingChange=None, orgCode=None, rcode=None)
                    response = self.http.request("POST", "https://reportapi.eastmoney.com/report/list2", json=params).json()
                else:
                    params.update(qType=self.kinds[self.kind][0], fields="", industry="*", rating="*", ratingChange="*")
                    endpoint = "list" if self.kind == "industry" else "jg"
                    response = self.http.request("GET", "https://reportapi.eastmoney.com/report/" + endpoint, params=params).json()
            except Exception as exc:
                errors.append(f"page{page_no}:{type(exc).__name__}")
                continue
            rows = response.get("data")
            if not isinstance(rows, list):
                raise ValueError("eastmoney_list_contract_changed")
            for row in rows:
                record = str(row.get("infoCode") or ("JG" + str(row["id"]) if row.get("id") else ""))
                if not re.fullmatch(r"(?:AP|JG)\d+", record) or record in seen:
                    continue
                seen.add(record)
                # The original detail URL is separate from the unverified attachment.
                template = {"industry": "zw_industry", "strategy": "zw_strategy",
                            "macro": "zw_macresearch", "morning": "zw_macresearch"}.get(self.kind)
                url = "https://data.eastmoney.com/report/info/" + record + ".html"
                if template:
                    url = "https://data.eastmoney.com/report/" + template + ".jshtml?" + urlencode(
                        {"encodeUrl": row["encodeUrl"]} if row.get("encodeUrl") else {"infocode": record})
                published, precision = timestamp(row.get("publishDate"))
                if published:
                    published, precision = published[:10], "day"  # Listing dates do not establish publication seconds.
                code = str(row.get("stockCode") or "")
                docs.append(Document(id="eastmoney:" + record, source_id="eastmoney", source_name="东方财富研报索引",
                    source_record_id=record, title=text(row.get("title")), url=url, body="", published_at=published,
                    publication_precision=precision, collected_at=now(), category="观点与研报", evidence_kind="opinion",
                    content_status="metadata_only", symbols=[code] if re.fullmatch(r"\d{6}", code) else [],
                    subject_names=[row["stockName"]] if row.get("stockName") else [], grouping_key="report:" + record,
                    metadata={"report_type": self.kinds[self.kind][1], "institution": row.get("orgSName") or row.get("orgName"),
                              "authors": row.get("researcher") or row.get("author"), "industry": row.get("industryName"),
                              "rating": row.get("ratingName") or row.get("emRatingName"),
                              "attachment_url": "https://pdf.dfcfw.com/pdf/H3_" + record + "_1.pdf" if record.startswith("AP") else None,
                              "attachment_status": "unverified", "upstream": "eastmoney"},
                    limitations=["只取得公开索引；未下载或核验报告正文。PDF入口可能返回验证页。",
                                 "机构观点不等于公司披露；多开源项目使用同一东方财富上游。"] ))
            windows.append({"begin": begin, "end": cutoff, "page": page_no, "hits": response.get("hits")})
            if backfill:
                total = int(response.get("TotalPage") or 0)
                if page < total:
                    saved.update(page=page + 1, backfill_end=end)
                else:
                    # Bound historical work to one year, retaining partial coverage semantics.
                    older = finish - timedelta(days=30)
                    oldest = current - timedelta(days=365)
                    saved.update(page=2 if older < oldest else 1, backfill_end=(current if older < oldest else older).isoformat())
        return Collection(source_id=self.id, status=("gap" if docs else "failed") if errors else "partial" if docs else "empty", documents=docs,
            coverage="最新30天首页重访+一页滚动回补；回补最多一年，未证明全历史闭包。" + json.dumps(windows, ensure_ascii=False),
            error=";".join(errors) or None, cursor=json.dumps(saved) if windows else cursor)


class WallstreetCN:
    """Port of NewsNow's MIT public lives/information-flow adapter, retaining feed text."""
    interval_seconds = 300
    project = "NewsNow"

    def __init__(self, http, kind="live"):
        self.http, self.kind = http, kind
        self.id, self.name = "wallstreetcn_" + kind, "华尔街见闻·" + ("快讯" if kind == "live" else "新闻索引")

    def collect(self, cursor=None):
        endpoint = "lives" if self.kind == "live" else "information-flow"
        params = {"channel": "global-channel", "limit": 30}
        if self.kind != "live":
            params["accept"] = "article"
        result = self.http.request("GET", "https://api-one.wallstcn.com/apiv1/content/" + endpoint, params=params).json()
        rows = result.get("data", {}).get("items")
        if not isinstance(rows, list):
            raise ValueError("wallstreetcn_contract_changed")
        docs = []
        for item in rows:
            if item.get("resource_type") in {"ad", "theme"}:
                continue
            row = item if self.kind == "live" else item.get("resource", {})
            if row.get("type") == "live" and self.kind != "live":
                continue
            url = row.get("uri") or ""
            if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in {"wallstreetcn.com", "www.wallstreetcn.com"}:
                continue
            body = text(row.get("content_text") if self.kind == "live" else row.get("content_short"))
            title = text(row.get("title")) or body[:120]
            if not title:
                continue
            record = str(row["id"])
            stamp = row.get("display_time")
            published = datetime.fromtimestamp(stamp, timezone.utc).isoformat() if stamp else None
            docs.append(Document(id="wallstreetcn:" + record, source_id="wallstreetcn", source_name="华尔街见闻",
                source_record_id=record, title=title, url=url, body=body[:120000], published_at=published,
                publication_precision="second" if published else "unknown", collected_at=now(), category="全球与市场",
                evidence_kind="media_report", content_status="feed_text" if body else "metadata_only",
                limitations=["公开快讯或摘要窗口30条；未抓取付费正文、完整历史或实时行情。"],
                metadata={"upstream": "wallstreetcn", "feed_kind": self.kind}))
        return Collection(source_id=self.id, status="partial" if docs else "empty", documents=docs,
            coverage="公开最新30条；只重访当前窗口，不能保证窗口外无遗漏。", cursor=docs[0].source_record_id if docs else cursor)


class NanhuaReports:
    """Public list protocol registered by RSSHub; restricted attachments are untouched."""
    interval_seconds = 1800
    project = "RSSHub"

    def __init__(self, http, sector):
        self.http, self.sector = http, sector
        self.id, self.name = "nanhua_" + sector, "南华期货·" + ("能化" if sector == "enchem" else "黑色")

    def collect(self, cursor=None):
        page = max(2, int(cursor or 2))
        docs, seen, next_page = [], set(), page
        for number in (1, page):
            payload = self.http.request("POST", "https://mall.nanhua.net/mall/nh/api/report/getPage.json",
                json={"type1Code": "WEEK", "type2Code": "WEEK_" + self.sector, "pageSize": 20, "pageNo": number}).json()
            if payload.get("success") is not True or not isinstance(payload.get("data", {}).get("result"), list):
                raise ValueError("nanhua_list_contract_changed")
            data = payload["data"]
            # Some sites ignore the supplied page field. Do not advance past a page we did not read.
            if int(data.get("pageNo", number)) != number:
                if number != 1:
                    break
                raise ValueError("nanhua_page_contract_changed")
            for row in data["result"]:
                record = str(row["id"])
                if record in seen:
                    continue
                seen.add(record)
                body = text(row.get("summary") or row.get("content") or row.get("desc"))
                published, precision = timestamp(row.get("createTime"))
                docs.append(Document(id="nanhua:" + record, source_id="nanhua", source_name="南华期货",
                    source_record_id=record, title=text(row["title"]),
                    url="https://mall.nanhua.net/mall/nh/p/pages/nanhuaReportDetail.html?id=" + record,
                    body=body[:120000], published_at=published, publication_precision=precision, collected_at=now(),
                    category="观点与研报", evidence_kind="opinion", content_status="feed_text" if body else "metadata_only",
                    metadata={"institution": "南华期货", "authors": row.get("personName"), "sector": row.get("type2Name"),
                              "report_type": row.get("type1Name"), "access_flag": {"vip": row.get("vip"), "isFree": row.get("isFree")},
                              "attachment_status": "not_requested", "upstream": "nanhua"},
                    limitations=["来自机构公开研报列表；未获取PDF正文或绕过附件访问限制。"] ))
            if number == page:
                next_page = page + 1 if data.get("hasNextPage") and page < 30 else 2
        return Collection(source_id=self.id, status="partial" if docs else "empty", documents=docs,
            coverage="机构公开周报列表首页+滚动一页，最多30页；报告下载权限未核验。", cursor=str(next_page))


class RSSFeed:
    """RSS2/Atom ingestion; compatible with official feeds, RSSHub and FreshRSS exports."""
    interval_seconds = 900

    def __init__(self, http, id, name, url, category="全球与市场", evidence="media_report", project="OpenBB"):
        self.http, self.id, self.name, self.url = http, id, name, url
        self.category, self.evidence, self.project = category, evidence, project

    def collect(self, cursor=None):
        raw = self.http.request("GET", self.url).content
        if re.search(br"<!\s*(DOCTYPE|ENTITY)", raw.replace(b"\x00", b""), re.I):
            raise ValueError("rss_external_entities_rejected")
        root = ET.fromstring(raw)
        local = lambda node: node.tag.rsplit("}", 1)[-1]
        if local(root) not in {"rss", "feed", "RDF"}:
            raise ValueError("rss_contract_changed")
        docs, seen = [], set()
        for entry in [node for node in root.iter() if local(node) in {"item", "entry"}][:50]:
            fields, links = {}, []
            for node in entry:
                key = local(node)
                value = "".join(node.itertext()).strip()
                fields.setdefault(key, value)
                if key == "link":
                    links.append(node.attrib.get("href") or value)
            url = next((link for link in links if urlsplit(link).scheme == "https"), None)
            title = text(fields.get("title"))
            if not url or not title:
                continue
            record = fields.get("guid") or fields.get("id") or url
            if record in seen:
                continue
            seen.add(record)
            body = text(fields.get("encoded") or fields.get("content") or fields.get("description") or fields.get("summary"))[:120000]
            published, precision = timestamp(fields.get("pubDate") or fields.get("published") or fields.get("date"))
            docs.append(Document(id="rss:" + digest(url)[:28], source_id=self.id, source_name=self.name,
                source_record_id=record, title=title, url=url, body=body, published_at=published,
                publication_precision=precision, collected_at=now(), category=self.category, evidence_kind=self.evidence,
                content_status="feed_text" if body else "metadata_only", metadata={"author": fields.get("author") or fields.get("creator"),
                    "upstream": urlsplit(self.url).hostname, "feed_url": self.url},
                limitations=["仅读取发布方RSS摘要，未读取链接全文；feed时间不等于事实发生时间。"] ))
        return Collection(source_id=self.id, status="partial" if docs else "empty", documents=docs,
            coverage="单次最多50条RSS/Atom；保留无日期材料，非全历史抓取。", cursor=docs[0].source_record_id if docs else cursor)


class ReportArchive:
    id, name, project, interval_seconds = "report_archive", "report开源研报历史入口", "report", 86400

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        # A pinned bounded archive seed, not a recurring download of the 21MB database.
        repo, commit, _ = PINS["report"]
        rows = self.http.request("GET", f"https://raw.githubusercontent.com/{repo}/{commit}/eastmoney/today.json").json()
        if not isinstance(rows, list):
            raise ValueError("report_archive_contract_changed")
        docs = []
        for row in rows[:100]:
            match = re.fullmatch(r"https://pdf\.dfcfw\.com/pdf/H3_(AP\d+)_1\.pdf(?:\?[^#]*)?", row.get("pdf_url", ""))
            if not match:
                continue
            record, title = match[1], row["title"]
            published, _ = timestamp(row.get("publish_date"))
            docs.append(Document(id="eastmoney:" + record, source_id="eastmoney", source_name="东方财富研报索引",
                source_record_id=record, title=text(title), url="https://pdf.dfcfw.com/pdf/H3_" + record + "_1.pdf",
                body="", published_at=published, publication_precision="day" if published else "unknown", collected_at=now(),
                category="观点与研报", evidence_kind="opinion", content_status="metadata_only", grouping_key="report:" + record,
                metadata={"upstream": "eastmoney", "archive_commit": commit, "attachment_status": "unverified",
                          "institution": row.get("org_name"), "industry": row.get("industry_name")},
                limitations=["冻结的开源历史索引；日期由档案提供，尚未经原报告核验，未读取PDF。"] ))
        return Collection(source_id=self.id, status="partial" if docs else "empty", documents=docs,
                          coverage="冻结版本eastmoney/today.json有限历史种子；不把旧档案当成当日更新。", cursor=commit)


def build_sources(http):
    from .bloomberg_sources import BloombergFeed
    from .reuters_sources import ReutersGoogleRSS
    from .reuters_cna_source import ReutersCNABusiness
    from .x_public_source import XPublicProfile
    from .x_source import configured as configured_x
    from .industry_sources import ICViews, Dramx, Gasgoo, ASML
    from .market_sources import TonghuashunRealtime, EastmoneyMarket, CLSMarket
    from .curated_sources import THSColumn, THSPremarket, EastmoneyDigest, EastmoneyListing, CLSSubject, CLSMorning, CLSHomeIndex, CLSVipPreview, KaipanlaNews
    return [CLS(http), CNInfoListings(http, parse_pdf=parse_pdf_bytes), SharedOfficialDocuments(http),
        *[EastmoneyReports(http, kind) for kind in EastmoneyReports.kinds],
        WallstreetCN(http, "live"), WallstreetCN(http, "news"),
        NanhuaReports(http, "enchem"), NanhuaReports(http, "black"),
        RSSFeed(http, "bbc_business", "BBC商业", "https://feeds.bbci.co.uk/news/business/rss.xml"),
        RSSFeed(http, "bbc_world", "BBC国际", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        *[BloombergFeed(http, channel) for channel in BloombergFeed.channels],
        ReutersGoogleRSS(http), ReutersCNABusiness(http), XPublicProfile(http, "Reuters"),
        XPublicProfile(http, "ReutersBiz"), XPublicProfile(http, "business"),
        RSSFeed(http, "globenewswire", "GlobeNewswire公司新闻稿", "https://www.globenewswire.com/RssFeed/orgclass/1/feedTitle/GlobeNewswire-AllNews",
                evidence="opinion"),
        RSSFeed(http, "fed", "美联储公开发布", "https://www.federalreserve.gov/feeds/press_all.xml", "政策与宏观", "official_release", project=None),
        ReportArchive(http),
        TonghuashunRealtime(http), EastmoneyMarket(http, "live"), EastmoneyMarket(http, "analysis"), CLSMarket(http),
        THSColumn(http, "interaction"), THSColumn(http, "announcements"), THSPremarket(http),
        *[EastmoneyDigest(http, kind) for kind in EastmoneyDigest.kinds],
        EastmoneyListing(http, "visits"), EastmoneyListing(http, "calendar"),
        CLSSubject(http, "premarket"), CLSSubject(http, "announcements"), CLSMorning(http),
        CLSHomeIndex(http, "calendar"), CLSHomeIndex(http, "vip_catalog"), CLSVipPreview(http), KaipanlaNews(http),
        UnconfiguredSource("cls_vip_fulltext", "财联社·VIP付费全文（未接通）", "2026-11-06已核验公开栏目目录和文章列表预览。付费全文需要单独的访问权限，当前未取得。"),
        UnconfiguredSource("kaipanla_theme", "开盘啦·APP题材库（未接通）", "2026-11-05官网公开教程可读，未核验到持续公开的题材/成分数据入口；不抓包登录、调用非公开移动接口或绕过验证。"),
        UnconfiguredSource("kaipanla_review", "开盘啦·复盘啦数据（未接通）", "2026-11-05公开复盘教程不等于每日涨停原因/梯队数据；尚无已核验公开数据入口，保留候选范围。"),
        UnconfiguredSource("kaipanla_indicators", "开盘啦·专有情绪强度指标（未接通）", "2026-11-05仅确认官网功能说明；计算口径、数据权限和公开供给未核验，不能以教程或营销说明替代指标值。"),
        ICViews(http), Dramx(http), Gasgoo(http),
        RSSFeed(http, "ithome", "IT之家", "https://www.ithome.com/rss/", "产业与商品", project=None),
        RSSFeed(http, "nvidia_official", "英伟达官方发布", "https://nvidianews.nvidia.com/releases.xml", "产业与商品", "official_release", project=None),
        RSSFeed(http, "amd_official", "AMD官方发布", "https://ir.amd.com/news-events/press-releases/rss", "产业与商品", "official_release", project=None),
        UnconfiguredSource("asml_official", "ASML官方发布", "2026-10-16目录浏览曾200，但采集客户端实测 https://investor.asml.com/news/press-releases-and-announcements HTTP403；适配器已备，未接通，不绕过验证。"),
        UnconfiguredSource("tesla_official", "特斯拉官方发布", "2026-10-16实测 https://ir.tesla.com/press HTTP403；未接通。不登录或绕过验证，媒体报道独立保留。"),
        UnconfiguredSource("tsmc_official", "台积电官方发布", "2026-10-16实测 https://pr.tsmc.com/english/news HTTP403挑战页；未接通。不绕过验证。"),
        UnconfiguredSource("rsshub", "RSSHub扩展路由", "公共演示实例403；未登记自建实例。公开机构列表已直接接入，不依赖演示站。"),
        configured_x(http),
        UnconfiguredSource("commodities", "商品连续报价", "商品报道和期货研报已收集；连续行情与异动阈值尚未接通。"),
        UnconfiguredSource("experts", "指定专家观点", "尚未指定人物和公开来源。")]


def source_catalog(sources):
    result = []
    for source in sources:
        project = getattr(source, "project", None)
        pin = PINS.get(project)
        provider = "eastmoney" if source.id.startswith(("reports_", "eastmoney_")) or source.id == "report_archive" else (
            "nanhua" if source.id.startswith("nanhua_") else "wallstreetcn" if source.id.startswith("wallstreetcn_") else
            "bbc" if source.id.startswith("bbc_") else "bloomberg" if source.id.startswith("bloomberg_") else "NBS" if source.id == "official" else
            "tonghuashun" if source.id.startswith("ths_") else "cls" if source.id.startswith("cls_") else
            "kaipanla" if source.id.startswith("kaipanla_") else source.id)
        result.append({"id": source.id, "name": source.name, "enabled": not isinstance(source, UnconfiguredSource),
            "interval_seconds": getattr(source, "interval_seconds", 300), "project": project,
            "upstream_revision": pin[1] if pin else None, "upstream_repository": pin[0] if pin else None,
            "license": pin[2] if pin else None, "requires_credentials": source.id in {"x", "cls_vip_fulltext"},
            "mode": "public_metadata_or_feed", "independent_provider": getattr(source, "independent_provider", provider) if not isinstance(source, UnconfiguredSource) else None})
    return result
