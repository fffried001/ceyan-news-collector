"""Bounded Reuters-attributed public CNA business republications for editorial review."""
from __future__ import annotations

import json
import re
from xml.etree import ElementTree as ET

from .domain import Collection
from .reuters_public_bodies import article_url, read_public_reuters


class ReutersCNABusiness:
    id = "reuters_cna_business"
    name = "路透社·CNA财经转载正文"
    independent_provider = "reuters"
    interval_seconds = 900
    max_articles = 4
    url = "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6936"

    def __init__(self, http):
        self.http = http

    def collect(self, cursor=None):
        offset = 0
        if cursor:
            try:
                value = json.loads(cursor)
                offset = value['offset']
                if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 20:
                    raise ValueError()
            except (ValueError, TypeError, KeyError):
                raise ValueError('reuters_cna_cursor_contract_changed') from None
        raw = self.http.request('GET', self.url).content
        if re.search(br'<!\s*(DOCTYPE|ENTITY)', raw.replace(b'\x00', b''), re.I):
            raise ValueError('reuters_cna_rss_entities_rejected')
        root = ET.fromstring(raw)
        if root.tag != 'rss' or root.find('channel') is None:
            raise ValueError('reuters_cna_rss_contract_changed')
        candidates, seen = [], set()
        for item in root.findall('./channel/item')[:20]:
            try:
                url = article_url((item.findtext('link') or '').strip())
            except ValueError:
                continue
            if not url.startswith('https://www.channelnewsasia.com/business/') or url in seen:
                continue
            seen.add(url)
            candidates.append((url, item.findtext('pubDate')))
        recent, rest = candidates[:3], candidates[3:]
        selected = recent + ([rest[offset % len(rest)]] if rest else [])
        documents, errors, non_reuters = [], [], 0
        for url, feed_time in selected:
            try:
                doc = read_public_reuters(self.http, url)
                metadata = {**doc.metadata, 'discovered_via': 'cna_business_rss', 'feed_timestamp': feed_time,
                            'distribution_scope': 'editorial_input', 'publication_review': 'user_final_filter',
                            'source_usage_note': 'CNA RSS states personal, non-commercial use; external use remains for final review.'}
                identity = re.search(r'-([0-9]{6,10})$', url)[1]
                documents.append(doc.model_copy(update={
                    'id': 'reuters-cna:' + identity, 'source_id': self.id, 'source_record_id': identity,
                    'source_name': '路透社 Reuters（CNA转载）', 'metadata': metadata,
                    'limitations': ['CNA公开转载页完整可见正文，以该页版本为准；未核验与路透新闻线版本完全相同。',
                                    'CNA免费RSS注明个人、非商业使用；按用户决定进入资料及整理链路，最终发布由用户过滤。'],
                }))
            except ValueError as exc:
                if str(exc) == 'article_not_attributed_to_reuters':
                    non_reuters += 1
                else:
                    errors.append(type(exc).__name__)
            except Exception as exc:
                errors.append('HTTP_' + str(exc.response.status_code) if hasattr(exc, 'response') else type(exc).__name__)
        return Collection(
            source_id=self.id, status='gap' if errors else 'partial' if documents else 'empty', documents=documents,
            coverage=f'CNA官方财经RSS当前最多20项；每15分钟读取前3项并滚动补读1项，最多4页正文；本轮排除{non_reuters}项非Reuters署名，非完整路透新闻线。',
            error=';'.join(errors) or None,
            cursor=json.dumps({'offset': (offset + 1) % len(rest) if rest else 0}, separators=(',', ':')),
        )
