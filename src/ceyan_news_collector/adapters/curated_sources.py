"""Public digests, company-response indexes and calendars; no accounts or paid text."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin

import httpx

from .domain import Collection, digest
from .industry_sources import Page
from .market_sources import TonghuashunRealtime, CLSMarket, SHANGHAI, make_doc, public_link, result, phase
from .sources import CLS, text


def html_page(response):
    raw = response.content
    encoding = "gb18030" if re.search(br"charset\s*=\s*[\"']?(?:gb2312|gbk|gb18030)", raw[:3000], re.I) else "utf-8"
    return raw.decode(encoding), Page(raw.decode(encoding))


def next_data(page):
    scripts = [n for n in page.root.walk() if n.tag == "script" and n.attrs.get("id") == "__NEXT_DATA__"]
    if len(scripts) != 1:
        raise ValueError("public_page_data_missing")
    return json.loads(scripts[0].content())["props"]["pageProps"]


def meta_description(page):
    return next((n.attrs.get("content", "") for n in page.root.walk() if n.tag == "meta"
                 and n.attrs.get("name", "").lower() == "description"), "")


def secondary(doc, **extra):
    # Article identity is independent of the number of discovery columns.
    doc.metadata = {"upstream": doc.metadata["upstream"], "market_phase": phase(doc.title),
                    "content_kind": "publisher_curated_public", "secondary_discovery": True, **extra}
    return doc


class THSColumn(TonghuashunRealtime):
    interval_seconds = 600

    def __init__(self, http, kind):
        super().__init__(http)
        self.kind = kind
        self.id = "ths_" + kind
        self.name = "同花顺·" + ("公司互动" if kind == "interaction" else "公开公告解读")
        self.url = "https://yuanchuang.10jqka.com.cn/" + ("djgshd_list/" if kind == "interaction" else "djggjd_list/")

    def collect(self, cursor=None):
        c = super().collect(cursor)
        for doc in c.documents:
            secondary(doc, content_kind="company_response_index" if self.kind == "interaction" else "publisher_analysis_index")
            doc.limitations.append("媒体转载的公司答复保留来源；不等于交易所公告原文。" if self.kind == "interaction"
                                   else "包含发布方自动财报摘要和机构评级稿；后台未复算或确认观点。")
        return c


class THSPremarket:
    id, name = "ths_premarket", "同花顺·早盘必读"
    provider, publisher, publisher_name = "ths", "tonghuashun", "同花顺"
    url, interval_seconds = "https://stock.10jqka.com.cn/zaopan/", 1800

    def __init__(self, http): self.http = http

    def collect(self, cursor=None):
        raw, page = html_page(self.http.request("GET", self.url))
        # Ignore the legacy default Global.date=20130109; use the actual assignment.
        dates = re.findall(r"try\s*\{\s*Global\.date\s*=\s*[\"'](\d{8})[\"']", raw)
        sections = [n for n in page.root.walk() if n.tag == "div" and n.attrs.get("class") == "content"]
        if not dates or not sections:
            raise ValueError("ths_premarket_contract_changed")
        day = datetime.strptime(dates[-1], "%Y%m%d").date().isoformat()
        d = make_doc(self, "premarket-" + dates[-1], "早盘必读 " + day,
            self.url + dates[-1] + ".shtml", sections[0].content(), day, "day",
            title_origin="publisher_column_and_date", content_kind="daily_digest")
        d.content_status = "partial_text"
        d.limitations.append("公开页面前4000字符，非全文；标题由栏目名和页面明确日期组成。")
        return result(self, [d], cursor)


class EastmoneyDigest:
    provider, publisher, publisher_name = "eastmoney_news", "eastmoney", "东方财富"
    # The rolling finance homepage drops digests before the next edition appears.
    url, interval_seconds = "https://stock.eastmoney.com/bidu.html", 1800
    kinds = {"breakfast": ("财经早餐", r"^东方财富财经早餐"),
             "announcements": ("晚间公告快递", r"晚间.*重大事项公告.*快递"),
             "evening": ("财经晚报", r"东方财富财经晚报")}

    def __init__(self, http, kind):
        self.http, self.kind = http, kind
        self.id, self.name = "eastmoney_" + kind, "东方财富·" + self.kinds[kind][0]

    def collect(self, cursor=None):
        _, page = html_page(self.http.request("GET", self.url))
        candidates = {}
        for node in page.root.walk():
            if node.tag != "a" or not re.search(self.kinds[self.kind][1], node.content()):
                continue
            url = public_link(urljoin(self.url, node.attrs.get("href", "")), "eastmoney.com")
            match = re.search(r"/a/(\d{15,24})\.html$", url or "")
            if match:
                candidates[match[1]] = (url, text(node.content()))
        if not candidates:
            raise ValueError(self.id + "_entry_missing")
        docs, failures = [], []
        for record, (url, title) in list(candidates.items())[:2]:
            try:
                _, article = html_page(self.http.request("GET", url))
                # Publication must be visible in the article, never inferred from URL.
                visible = article.root.content()
                stamp = re.search(r"(20\d{2})年(\d{2})月(\d{2})日\s*(\d{2}):(\d{2})(?::(\d{2}))?", visible)
                published, precision = None, "unknown"
                if stamp:
                    try:
                        published = datetime(*map(int, stamp.groups()[:5]), int(stamp[6] or 0), tzinfo=SHANGHAI).isoformat()
                        precision = "second" if stamp[6] else "minute"
                    except ValueError:
                        pass
                d = make_doc(self, record, title, url, meta_description(article), published, precision)
                secondary(d, content_kind="daily_digest")
                d.metadata["market_phase"] = "盘前" if self.kind == "breakfast" else "盘后"
                d.limitations.append("仅来源公开description摘要；未镜像文章全文。")
                docs.append(d)
            except Exception as exc:
                failures.append(type(exc).__name__)
        if not docs:
            raise ValueError(self.id + "_article_metadata_unavailable")
        c = result(self, docs, cursor)
        if failures:
            c.status, c.error = "gap", ";".join(failures)
        return c


class EastmoneyListing:
    provider, publisher, publisher_name = "eastmoney", "eastmoney", "东方财富"
    interval_seconds = 1800

    def __init__(self, http, kind):
        self.http, self.kind = http, kind
        self.id = "eastmoney_" + kind
        self.name = "东方财富·" + ("机构调研索引" if kind == "visits" else "财经日历")
        self.url = "https://data.eastmoney.com/" + ("jgdy/" if kind == "visits" else "dcrl/")

    def collect(self, cursor=None):
        today = datetime.now(SHANGHAI).date()
        params = {"columns": "ALL", "pageNumber": 1, "pageSize": 20, "source": "WEB", "client": "WEB"}
        if self.kind == "visits":
            params.update(reportName="RPT_ORG_SURVEYNEW", sortColumns="NOTICE_DATE,RECEIVE_START_DATE", sortTypes="-1,-1",
                          filter='(NUMBERNEW="1")(IS_SOURCE="1")')
        else:
            params.update(reportName="RPT_CPH_FECALENDAR", sortColumns="START_DATE", sortTypes="1",
                          filter=f"(END_DATE>='{today.isoformat()}')(START_DATE<='{(today+timedelta(days=14)).isoformat()}')")
        data = self.http.request("GET", "https://datacenter-web.eastmoney.com/api/data/v1/get", params=params).json()
        rows = (data.get("result") or {}).get("data")
        if data.get("success") is not True or not isinstance(rows, list):
            raise ValueError(self.id + "_listing_contract_changed")
        docs = []
        for row in rows[:20]:
            if self.kind == "visits":
                code, company = str(row.get("SECURITY_CODE") or ""), text(row.get("SECURITY_NAME_ABBR"))
                if not re.fullmatch(r"\d{6}", code) or not company:
                    continue
                received = str(row.get("RECEIVE_START_DATE") or "")[:10]
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", received):
                    continue
                record = "survey:" + digest([code, received, row.get("NOTICE_DATE"), row.get("RECEIVE_WAY_EXPLAIN")])[:24]
                url = "https://data.eastmoney.com/jgdy/dyxx/" + code + "," + received + ".html"
                title = company + " " + text(row.get("RECEIVE_WAY_EXPLAIN")) + "（" + received + "）"
                reported = str(row.get("NOTICE_DATE") or "")[:10]
                published, precision = None, "unknown"
                try:
                    day = datetime.strptime(reported, "%Y-%m-%d").date()
                    if day <= today:
                        published, precision = day.isoformat(), "day"
                except ValueError:
                    pass
                d = make_doc(self, record, title, url, "", published, precision, content_kind="company_survey_index",
                    title_origin="structured_listing_label", reported_publication_date=reported,
                    receive_start_date=received, receive_end_date=row.get("RECEIVE_END_DATE"),
                    receive_method=row.get("RECEIVE_WAY_EXPLAIN"), receptionists=row.get("RECEPTIONIST"),
                    institution_count_reported=row.get("SUM"), publication_date_pending_verification=published is None)
                d.symbols, d.subject_names = [code], [company]
                d.limitations += ["仅公开结构化调研索引，未取得问答正文；标题由公司、活动方式和调研日期组成，非公告原题。",
                                  "公告日期与调研日期分列；未来公告日期仅保留原始字段，不标作已发布时间。"]
            else:
                record, title = str(row.get("FE_CODE") or ""), text(row.get("FE_NAME"))
                if not record or not title:
                    continue
                d = make_doc(self, "calendar:" + record, title, self.url, "", None, "unknown",
                    content_kind="scheduled_calendar_event", event_start=row.get("START_DATE"),
                    event_end=row.get("END_DATE"), event_type=row.get("FE_TYPE"), event_stage="计划日历，非已发生确认")
                d.limitations.append("开始/结束日期是计划事件时间，不是新闻发布时间；未确认活动已举行。")
            docs.append(d)
        return Collection(source_id=self.id, status="partial" if docs else "empty", documents=docs,
            coverage="公开索引首页最多20条；不请求行情字段、不宣称问答正文或全历史。" if self.kind == "visits"
                     else "公开未来14天财经事件索引最多20条；仅计划时间，不是已发生事实。",
            cursor=docs[0].source_record_id if docs else cursor)


class CLSSubject(CLSMarket):
    interval_seconds = 900

    def __init__(self, http, kind):
        super().__init__(http)
        self.id = "cls_" + kind
        self.subject_id = 1161 if kind == "premarket" else 1152
        self.name = "财联社·" + ("盘前题材挖掘" if kind == "premarket" else "盘后公告集锦")
        self.url = "https://www.cls.cn/subject/" + str(self.subject_id)


class CLSMorning:
    id, name, interval_seconds = "cls_morning", "财联社·早间精选与股市避雷针", 600

    def __init__(self, http): self.http = http

    def collect(self, cursor=None):
        c = CLS(self.http).collect(cursor)
        c.source_id = self.id
        c.documents = [d for d in c.documents if re.search(r"早间新闻精选|股市避雷针|投资日历", d.title)]
        for d in c.documents:
            d.evidence_kind = "opinion"
            d.metadata = {"upstream": "cls", "market_phase": "盘前", "secondary_discovery": True,
                          "content_kind": "morning_digest_or_risk"}
        if c.status != "gap":
            c.status = "partial" if c.documents else "empty"
        c.coverage = "公开电报当前最多60条内定向识别早间精选、股市避雷针及投资日历；窗口外历史查询实测为空，未证明历史闭包。"
        return c


class CLSHomeIndex:
    provider, publisher, publisher_name = "cls", "cls", "财联社"
    url, interval_seconds = "https://www.cls.cn/", 1800

    def __init__(self, http, kind):
        self.http, self.kind = http, kind
        self.id = "cls_" + kind
        self.name = "财联社·" + ("投资日历" if kind == "calendar" else "VIP公开栏目目录")

    def collect(self, cursor=None):
        _, page = html_page(self.http.request("GET", self.url))
        data = next_data(page)
        docs = []
        if self.kind == "vip_catalog":
            rows = data.get("vipColumn", {}).get("column_list")
            if not isinstance(rows, list): raise ValueError("cls_vip_catalog_contract_changed")
            for row in rows[:20]:
                record, title = str(row.get("id") or ""), text(row.get("title"))
                if not re.fullmatch(r"\d+", record) or not title: continue
                d = make_doc(self, "vip-column:" + record, title,
                    "https://api3.cls.cn/share/featured/" + record + "?os=web&sv=831", row.get("brief"), None, "unknown",
                    content_kind="paid_column_public_catalog", access_status="仅公开栏目说明，付费正文未接通")
                d.limitations.append("不是VIP文章正文或文章发布记录；未订阅、登录、购买或取得转载授权。")
                docs.append(d)
        else:
            days = data.get("investKalendarData")
            if not isinstance(days, list): raise ValueError("cls_calendar_contract_changed")
            today = datetime.now(SHANGHAI).date().isoformat()
            for day in days:
                if str(day.get("calendar_day", "")) < today: continue
                for row in day.get("items", []):
                    record, title = str(row.get("id") or ""), text(row.get("title"))
                    if not re.fullmatch(r"\d+", record) or not title: continue
                    d = make_doc(self, "calendar:" + record, title, self.url, "", None, "unknown",
                        content_kind="scheduled_calendar_event", scheduled_at=row.get("calendar_time"),
                        calendar_day=day["calendar_day"], calendar_type=row.get("type"),
                        event_stage="计划日历，非已发生确认")
                    d.limitations.append("首页公共日历最多40项；calendar_time是计划事件时间，不是新闻发布时间。")
                    docs.append(d)
                    if len(docs) >= 40: break
                if len(docs) >= 40: break
        return Collection(source_id=self.id, status="partial" if docs else "empty", documents=docs,
            coverage="首页公开VIP栏目说明，非文章正文。" if self.kind == "vip_catalog"
                     else "首页公开日历最多40项；仅计划时间，不确认已发生。",
            cursor=docs[0].source_record_id if docs else cursor)


class CLSVipPreview:
    id, name = "cls_vip_preview", "财联社·VIP公开文章预览"
    provider, publisher, publisher_name = "cls", "cls", "财联社"
    url, interval_seconds = "https://api3.cls.cn/share/featured/", 1800
    coverage = "11个公开专栏各最多5条，保留文章原题、列表摘要、来源时间和分享链接。"
    columns = (
        (20026, "电报解读"), (20087, "金牌纪要库"), (20022, "公告全知道"),
        (20021, "风口研报"), (20014, "狙击龙虎榜"), (20025, "财联社早知道"),
        (20091, "玩转ETF"), (20072, "风口专家会议"), (20015, "盘中宝"),
        (20023, "数据研选"), (20013, "九点特供"),
    )

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        documents, failures = {}, []
        for column_id, name in self.columns:
            url = f"{self.url}{column_id}?os=web&sv=831"
            try:
                _, page = html_page(self.http.request("GET", url))
                previews = self._previews(page, column_id, name, url)
            except httpx.HTTPStatusError as exc:
                failures.append(f"{column_id}:HTTP_{exc.response.status_code}")
                continue
            except (httpx.RequestError, ValueError) as exc:
                failures.append(f"{column_id}:{exc if isinstance(exc, ValueError) else type(exc).__name__}")
                continue
            for doc in previews:
                documents.setdefault(doc.id, doc)
        docs = sorted(documents.values(), key=lambda d: d.published_at or "", reverse=True)
        status = "partial" if not failures else "gap" if docs else "failed"
        return Collection(source_id=self.id, status=status, documents=docs, coverage=self.coverage,
                          error="; ".join(failures) or None,
                          cursor=docs[0].source_record_id if docs else cursor)

    def _previews(self, page, column_id, name, url):
        page_name = next((n.content().strip() for n in page.root.walk() if n.tag == "title"), "")
        section = next((n for n in page.root.walk() if n.tag == "section"
                        and "share-content-list-new" in n.attrs.get("class", "").split()
                        and "d-n" not in n.attrs.get("class", "").split()
                        and "hidden" not in n.attrs), None)
        if page_name != name or section is None:
            raise ValueError("public_preview_layout_changed")

        docs = {}
        checked = datetime.now(timezone.utc)
        for row in section.walk():
            if row.tag != "li" or "content-list" not in row.attrs.get("class", "").split():
                continue
            headline = next((n for n in row.walk() if n.tag == "a"
                             and "content-list-link" in n.attrs.get("class", "").split()), None)
            if headline is None:
                continue
            link = re.fullmatch(r"(?:https://api3\.cls\.cn)?/share/article/([0-9]{1,12})(?:\?[^#]*)?",
                                headline.attrs.get("href", ""))
            if not link or link[1] in docs:
                continue
            title = headline.content().strip()
            clock = None
            for node in headline.walk():
                classes = node.attrs.get("class", "").split()
                if "content-list-ctime" in classes:
                    clock = node.attrs.get("data-ctime")
                if "content-list-ctime" in classes or "article-tags" in classes:
                    title = title.removeprefix(node.content().strip()).lstrip()
            title = text(title)
            if not title:
                continue
            stamp = datetime.fromtimestamp(int(clock), timezone.utc) if re.fullmatch(r"[0-9]{10}", clock or "") else None
            published = stamp.isoformat() if stamp and stamp <= checked else None
            snippet = next((n for n in row.walk() if "content-list-text" in n.attrs.get("class", "").split()), None)
            summary = text(snippet.content())[:600] if snippet is not None else ""
            article_url = f"https://api3.cls.cn/share/article/{link[1]}?os=web&sv=831"
            doc = make_doc(self, link[1], title, article_url, summary, published,
                           "second" if published else "unknown")
            secondary(doc, content_kind="publisher_vip_public_preview", discovery_only=True,
                      column=name, column_id=column_id, public_entry=url)
            doc.limitations = ["发布方公开文章列表预览，摘要最多600字，完整订阅内容另有访问权限。"]
            docs[link[1]] = doc
        if not docs:
            raise ValueError("public_preview_rows_missing")
        return sorted(docs.values(), key=lambda d: d.published_at or "", reverse=True)[:5]


class KaipanlaNews:
    id, name = "kaipanla_news", "开盘啦·公开每日资讯"
    provider, publisher, publisher_name = "kaipanla", "kaipanla", "开盘啦"
    url, interval_seconds = "https://www.kaipanla.com/latest-news/1", 1800

    def __init__(self, http): self.http = http

    def collect(self, cursor=None):
        _, page = html_page(self.http.request("GET", self.url))
        docs, seen, errors = [], set(), []
        for node in page.root.walk():
            if node.tag != "a" or "article-item" not in node.attrs.get("class", "").split(): continue
            url = public_link(urljoin(self.url, node.attrs.get("href", "")), "kaipanla.com")
            match = re.search(r"/article/(\d+)$", url or "")
            original = text(node.content())
            stamp = re.search(r"(20\d{2}-\d{2}-\d{2})$", original)
            if not match or match[1] in seen or not stamp: continue
            day = datetime.strptime(stamp[1], "%Y-%m-%d").date().isoformat()
            title = original[:stamp.start()].strip()
            if not title: continue
            seen.add(match[1]); summary = ""
            # Revisit two latest public descriptions for corrections; older items
            # remain metadata. Ingestion never replaces their existing text with metadata.
            if len(docs) < 2:
                try:
                    _, detail = html_page(self.http.request("GET", url))
                    summary = meta_description(detail)
                except Exception as exc: errors.append(type(exc).__name__)
            d = make_doc(self, match[1], title, url, summary, day, "day", content_kind="daily_digest")
            d.limitations.append("公开列表最多20条，仅最新2条读取页面公开description；不采APP题材库、行情或付费功能。")
            docs.append(d)
            if len(docs) >= 20: break
        c = result(self, docs, cursor)
        if errors: c.status, c.error = "gap", ";".join(errors)
        return c
