"""Bounded public-source pilot adapters. No raw data writes or login interception."""
from __future__ import annotations

import io
import re
import time
import json
import hashlib
from datetime import datetime, timezone
from html import unescape
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
import threading

from .domain import Collection, Document, now


def text(value):
    return unescape(re.sub(r"<[^>]*>", "", str(value or ""))).strip()


def classification(title, body):
    # Content labels only, never an impact or sentiment judgement.
    value = title + body[:500]
    for category, terms in [("政策与宏观", ["政策", "央行", "PMI", "采购经理", "国务院", "美联储"]),
                            ("观点与研报", ["研报", "分析师", "专家"]),
                            ("全球与市场", ["空袭", "导弹", "武装", "革命卫队", "外交部", "选举"]),
                            ("产业与商品", ["原油", "黄金", "期货", "产能", "产业", "天然气"]),
                            ("公司与公告", ["股份", "股票", "上市", "回购", "董事会", "净利润", "并购", "证券代码"])]:
        if any(term in value for term in terms):
            return category
    return "全球与市场"


class PublicHTTP:
    ALLOWED = {"api.x.com", "www.cls.cn", "api3.cls.cn", "www.cninfo.com.cn", "static.cninfo.com.cn", "www.ceyan.ai",
               "reportapi.eastmoney.com", "api-one.wallstcn.com", "mall.nanhua.net",
               "feeds.bbci.co.uk", "www.globenewswire.com", "www.federalreserve.gov",
               "raw.githubusercontent.com", "www.icviews.cn", "www.dramx.com", "auto.gasgoo.com",
               "www.ithome.com", "nvidianews.nvidia.com", "ir.amd.com", "investor.asml.com",
               "stock.10jqka.com.cn", "yuanchuang.10jqka.com.cn", "np-listapi.eastmoney.com",
               "finance.eastmoney.com", "stock.eastmoney.com", "data.eastmoney.com",
               "datacenter-web.eastmoney.com", "www.kaipanla.com", "www.bloomberg.com",
               "news.google.com", "x.com", "www.channelnewsasia.com", "finance.yahoo.com"}

    def __init__(self, transport=None):
        self.transport = transport
        self._lock = threading.RLock()
        self._renew_client()

    def _renew_client(self):
        self.client = httpx.Client(timeout=18, follow_redirects=False, transport=self.transport,
                                  headers={"User-Agent": "CeyanResearchRadar/0.1 (local research preview)"})
        self._opened_at, self._requests = time.monotonic(), 0

    def _recycle_client(self):
        try:
            self.client.close()
        finally:
            self._renew_client()

    def request(self, method, url, **kwargs):
        if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in self.ALLOWED:
            raise ValueError("unregistered_source_host")
        # Keep reuse within a bounded collection window. One poisoned pool must
        # not disable unrelated publishers for the lifetime of the process.
        with self._lock:
            if self._requests >= 128 or time.monotonic() - self._opened_at >= 300:
                self._recycle_client()
            self._requests += 1
            try:
                return self._request(method, url, **kwargs)
            except httpx.PoolTimeout:
                self._recycle_client()
                raise  # Record this failure; never replay the request here.

    def _request(self, method, url, **kwargs):
        with self.client.stream(method, url, **kwargs) as response:
            response.raise_for_status()
            size, chunks = 0, []
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > 8_000_000:
                    raise ValueError("source_response_too_large")
                chunks.append(chunk)
            # iter_bytes() already decompresses. Do not decode the same gzip/brotli body twice.
            headers = {key: value for key, value in response.headers.items()
                       if key.lower() not in {"content-encoding", "content-length"}}
            return httpx.Response(response.status_code, headers=headers,
                                  content=b"".join(chunks), request=response.request)


class CLS:
    id = "cls"
    name = "财联社"

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        docs, seen = [], set()
        last_time = int(time.time())
        reached = cursor is None
        for _ in range(3):
            payload = self.http.request("GET", "https://www.cls.cn/api/cache",
                                        params={"rn": 20, "lastTime": last_time, "name": "telegraph"}).json()
            if payload.get("errno") != 0 or not isinstance(payload.get("data", {}).get("roll_data"), list):
                raise ValueError("cls_feed_contract_changed")
            rows = payload["data"]["roll_data"]
            if not rows:
                break
            for row in rows:
                record = str(row["id"])
                if record in seen:
                    continue
                seen.add(record)
                if cursor and record == cursor:
                    reached = True
                    # Revisit the current window, including the cursor record:
                    # a publisher correction must not disappear behind the watermark.
                body = text(row.get("content") or row.get("brief"))
                title = text(row.get("title")) or body[:90]
                if not body:
                    continue
                stamp = row.get("ctime")
                published = datetime.fromtimestamp(stamp, timezone.utc).isoformat() if stamp else None
                docs.append(Document(id=f"cls:{record}", source_id=self.id, source_name=self.name,
                    source_record_id=record, title=title, url=f"https://www.cls.cn/detail/{record}",
                    body=body, published_at=published, publication_precision="second" if stamp else "unknown",
                    collected_at=now(), category=classification(title, body), evidence_kind="media_report",
                    content_status="feed_text", limitations=["快讯为媒体报道；其所述原始事实仍需原公告或官方资料交叉核验。",
                    "公开电报有限窗口；未覆盖付费内容、全部历史、完整专题及专家专栏。" ]))
            if (reached and cursor) or len(rows) < 20:
                break
            next_time = int(rows[-1]["ctime"])
            if next_time >= last_time:
                break
            last_time = next_time
        state = "gap" if cursor and not reached else "partial"
        return Collection(source_id=self.id, documents=docs, status=state,
            coverage="公开电报至多三页；非全历史；同秒分页边界可能遗漏，完整增量须接正式稳定游标。",
            cursor=docs[0].source_record_id if docs else cursor)


class CNInfo:
    id = "cninfo"
    name = "巨潮资讯网"

    def __init__(self, http, parse_pdf=None):
        self.http, self.parse_pdf = http, parse_pdf

    def collect(self, cursor=None):
        html = self.http.request("GET", "https://www.cninfo.com.cn/new/index").content.decode("utf-8")
        links = re.findall(r'<a\b[^>]*href="([^\"]*announcementId=\d+[^\"]*)"[^>]*>(.*?)</a>', html, re.S)
        docs, seen, errors = [], set(), 0
        if not links:
            raise ValueError("cninfo_index_contract_changed")
        for href, label in links:
            query = parse_qs(urlsplit(unescape(href)).query)
            record = query["announcementId"][0]
            if record in seen:
                continue
            seen.add(record)
            if len(docs) >= 10:
                break
            title, body, status, limits = text(label), "", "metadata_only", []
            code = query.get("stockCode", [""])[0]
            date = query.get("announcementTime", [None])[0]
            names, source_version, pdf_url = [], None, None
            try:
                # Endpoint and fields verified from the site's own notice-detail.js.
                result = self.http.request("POST", "https://www.cninfo.com.cn/new/announcement/bulletin_detail",
                    params={"announceId": record, "flag": "true" if code.startswith(("0", "3")) else "false",
                            "announceTime": date}).json()
                metadata = result["announcement"]
                title = text(metadata["announcementTitle"])
                names = [metadata["secName"]] if metadata.get("secName") else []
                adjunct = metadata.get("adjunctUrl")
                if adjunct and re.fullmatch(r"finalpage/[\d-]+/\d+\.[Pp][Dd][Ff]", adjunct):
                    pdf_url = f"https://static.cninfo.com.cn/{adjunct}"
                    if self.parse_pdf:
                        raw = self.http.request("GET", pdf_url).content
                        import hashlib
                        source_version = hashlib.sha256(raw).hexdigest()
                        body, truncated = self.parse_pdf(raw)
                        status = "partial_text" if truncated else "full_text"
                        if len(body.strip()) < 40:
                            body, status = "", "metadata_only"
                            limits.append("PDF 未提取到可读正文；需要 OCR，不能从标题推断内容。")
                        if truncated:
                            limits.append("PDF 仅解析前40页；全文结论仍待补充。")
            except Exception as exc:
                errors += 1
                limits.append(f"公告正文未核验：{type(exc).__name__}")
            if status == "metadata_only":
                limits.append("仅取得公告标题/链接；分析需先读取正文。")
            limits.append("仅官网首页最新公告有限样本；尚未覆盖沪深京全市场分页/历史修订。证券代码是来源身份，未接策研永久身份。")
            docs.append(Document(id=f"cninfo:{record}", source_id=self.id, source_name=self.name,
                source_record_id=record, title=title, url=pdf_url or urljoin("https://www.cninfo.com.cn", unescape(href)),
                body=body[:120000], published_at=date, publication_precision="day" if date else "unknown",
                collected_at=now(), category="公司与公告", evidence_kind="company_disclosure", content_status=status,
                symbols=[code] if code else [], subject_names=names, source_version=source_version, limitations=limits))
        return Collection(source_id=self.id, status="partial", documents=docs,
                          coverage=f"首页最新公告最多10份；{errors}份正文读取异常；非全市场覆盖。")


class CNInfoListings:
    """Scan issuer-grouped latest listings; download bodies only after selection."""
    id = "cninfo"
    name = "巨潮资讯网"
    columns = ("szse_latest", "sse_latest", "bj_latest")

    def __init__(self, http, parse_pdf=None):
        self.http, self.parse_pdf = http, parse_pdf

    def collect(self, cursor=None):
        from zoneinfo import ZoneInfo
        from .domain import digest
        try:
            pages = json.loads(cursor) if cursor else {}
        except ValueError:
            pages = {}
        docs, seen, coverage, errors = [], set(), [], []
        for column in self.columns:
            next_page = max(2, int(pages.get(column, 2)))
            for page in (1, next_page):
                try:
                    result = self.http.request("POST", "https://www.cninfo.com.cn/new/disclosure", data={
                        "column": column, "pageNum": page, "pageSize": 30, "sortName": "", "sortType": "", "clusterFlag": "true"}).json()
                    groups = result.get("classifiedAnnouncements")
                    if not isinstance(groups, list):
                        raise ValueError("cninfo_listing_contract_changed")
                    for group in groups:
                        for row in group if isinstance(group, list) else [group]:
                            identity = str(row["announcementId"])
                            if identity in seen:
                                continue
                            seen.add(identity)
                            adjunct = row.get("adjunctUrl", "")
                            if not re.fullmatch(r"finalpage/[\d-]+/\d+\.[Pp][Dd][Ff]", adjunct):
                                continue
                            stamp = row.get("announcementTime")
                            published = datetime.fromtimestamp(stamp / 1000, timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat() if stamp else None
                            docs.append(Document(id=f"cninfo:{identity}", source_id=self.id, source_name=self.name,
                                source_record_id=identity, title=text(row["announcementTitle"]),
                                url="https://static.cninfo.com.cn/" + adjunct, body="", published_at=published,
                                publication_precision="day" if published else "unknown", collected_at=now(),
                                category="公司与公告", evidence_kind="company_disclosure", content_status="metadata_only",
                                symbols=[row["secCode"]] if row.get("secCode") else [], subject_names=[row["secName"]] if row.get("secName") else [],
                                source_version=digest([adjunct, stamp, row.get("storageTime")]),
                                limitations=["公告列表初筛；仅选入研究时读取PDF正文，未逐篇检查PDF修订。",
                                             "按沪深京最新披露列表扫描；滚动分页并保留首页重访，未覆盖全部历史或非PDF附件。"] ))
                    total = result.get("totalRecordNum")
                    coverage.append(f"{column}第{page}页/来源报告{total}组")
                    if page == next_page:
                        pages[column] = next_page + 1 if result.get("hasMore") else 2
                except Exception as exc:
                    errors.append(f"{column}:{type(exc).__name__}")
                    break
        if not docs and errors:
            return Collection(source_id=self.id, status="failed", coverage="本次列表读取失败，保留此前资料。", error=";".join(errors), cursor=cursor)
        return Collection(source_id=self.id, status="gap" if errors else "partial", documents=docs,
            coverage="；".join(coverage) + "。每轮首页+一页滚动回补；列表可能变动，不能据此认定全量闭包。",
            error=";".join(errors) or None, cursor=json.dumps(pages))

    def read_document(self, document):
        if not self.parse_pdf:
            raise RuntimeError("pdf_parser_not_configured")
        if not re.fullmatch(r"https://static\.cninfo\.com\.cn/finalpage/[\d-]+/\d+\.[Pp][Dd][Ff]", document.url):
            raise ValueError("unregistered_announcement_pdf")
        raw = self.http.request("GET", document.url).content
        body, truncated = self.parse_pdf(raw)
        if len(body.strip()) < 40:
            raise ValueError("announcement_body_needs_ocr")
        capped = len(body) > 120000
        return document.model_copy(update={"body": body[:120000], "content_status": "partial_text" if truncated or capped else "full_text",
            "collected_at": now(), "source_version": hashlib.sha256(raw).hexdigest(),
            "body_processing_version": "cninfo-pdf-text.v2",
            "limitations": ["本次选入研究后读取PDF；并非每轮重新读取所有附件。", "提取正文合并PDF行内换行、移除每页开头的独立页码；原PDF为准。"] + (["仅读取前40页。"] if truncated else []) + (["提取正文超过120000字符，仅保留前120000字符。"] if capped else [])})


class SharedOfficialDocuments:
    id = "official"
    name = "官方政策与宏观资料"

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        payload = self.http.request("POST", "https://www.ceyan.ai/api/data/v1/query", json={
            "resource_id": "derived.market_review_document", "arguments": {
                "start_date": "2026-09-01", "cutoff_at": now(), "limit": 20}}).json()
        if payload.get("result_status") not in {"MATCH_IN_PARTIAL_CORPUS", "NO_MATCH_IN_PARTIAL_CORPUS"}:
            raise ValueError("shared_document_resource_unavailable")
        docs = []
        for row in payload.get("items", []):
            title, body = row["title"], row["body_text"]
            if "\ufffd" in title + body:
                raise ValueError("source_text_encoding_error")
            period = re.search(r"(20\d{2})年(\d{1,2})月", title)
            group = f"NBS-PMI:{period[1]}-{period[2]}" if period and "采购经理" in title else None
            docs.append(Document(id=f"official:{row['document_id']}", source_id=self.id, source_name=row["publisher"],
                source_record_id=row["document_id"], title=title, url=row["original_url"], body=body,
                published_at=row.get("source_published_at"), publication_precision="minute",
                collected_at=now(), category="政策与宏观", evidence_kind="official_release", content_status="full_text",
                source_version=payload["data_version"], grouping_key=group,
                limitations=["当前共享语料仅两份9月PMI原文；不是全部政策与产业资料。",
                             "首次收集时间：" + row["first_collected_at"],
                             "发布时的历史正文版本尚未核验；不得倒写为当时已知。" ]))
        return Collection(source_id=self.id, status="partial", documents=docs, coverage=payload["coverage"])


class UnconfiguredSource:
    def __init__(self, id, name, coverage):
        self.id, self.name, self.coverage = id, name, coverage

    def collect(self, cursor=None):
        return Collection(source_id=self.id, status="not_configured", coverage=self.coverage)


def parse_pdf_bytes(raw):
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(raw))
    pages = []
    for number, page in enumerate(reader.pages[:40], 1):
        lines = (page.extract_text() or '').splitlines()
        if lines and lines[0].strip() == str(number):
            lines = lines[1:]
        pages.append(''.join(line.strip() for line in lines))
    return ''.join(pages), len(reader.pages) > 40
