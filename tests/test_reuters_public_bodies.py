import json

import httpx
import pytest

from ceyan_news_collector.adapters.reuters_public_bodies import article_url, parse_public_reuters, read_public_reuters
from ceyan_news_collector.adapters.sources import PublicHTTP

CNA = 'https://www.channelnewsasia.com/business/market-update-6589306'
YAHOO = 'https://finance.yahoo.com/markets/articles/market-update-073405748.html'
PARAGRAPHS = ['A company announced a public project after publishing its financial results. ' * 2,
              'The project remains subject to a final decision and the public report describes the remaining conditions.']


def page(host='cna', provider='Reuters', paragraphs=None, date='2026-11-28T08:00:00+00:00',
         url=None, free=True, closed=True, gated=False):
    url = url or (CNA if host == 'cna' else YAHOO)
    node = {'@type': 'NewsArticle', 'headline': 'A financial news report', 'mainEntityOfPage': url,
            'datePublished': date, 'isAccessibleForFree': free,
            'provider': {'@type': 'Organization', 'name': provider}}
    if host == 'cna':
        node = {'@context': 'https://schema.org', '@graph': [node]}
        start = '<section class="block block-field-blocknodearticlefield-content"><div class="text-long">'
        end = '</div></section>'
        source = '<div class="source source--with-label">Source: ' + provider + '</div>'
    else:
        start = '<div class="body-wrap"><div data-testid="article-body">'
        end = '</div></div>'
        source = ''
    body = ''.join('<p>' + p + '</p>' for p in (PARAGRAPHS if paragraphs is None else paragraphs))
    if gated:
        body += '<div class="paywall">Subscribe</div>'
    return ('<html><script type="application/ld+json">' + json.dumps(node) + '</script>'
            '<nav><p>Navigation is not article text</p></nav>' + start + body + (end if closed else '')
            + (source if closed else '') + '<footer><p>Unrelated content</p></footer>' + ('</html>' if closed else '')).encode()


@pytest.mark.parametrize('host,url', [('cna', CNA), ('yahoo', YAHOO)])
def test_public_body_has_verified_attribution_scope_and_local_only_metadata(host, url):
    d = parse_public_reuters(page(host), url)
    assert d.body == '\n\n'.join(p.strip() for p in PARAGRAPHS)
    assert d.content_status == 'full_text' and d.evidence_kind == 'media_report'
    assert d.metadata['distribution_scope'] == 'local_research_only'
    assert d.metadata['full_text_scope'] == 'public_republished_page'
    assert d.published_at == '2026-11-28T08:00:00+00:00'
    assert 'Navigation' not in d.body and 'Unrelated' not in d.body
    assert parse_public_reuters(page(host), url).version == d.version


@pytest.mark.parametrize('host,url', [('cna', CNA), ('yahoo', YAHOO)])
def test_reuters_photo_or_body_mentions_do_not_establish_article_provider(host, url):
    with pytest.raises(ValueError, match='not_attributed'):
        parse_public_reuters(page(host, provider='CNA', paragraphs=['Photo: Reuters. ' + PARAGRAPHS[0], PARAGRAPHS[1]]), url)


@pytest.mark.parametrize('kwargs', [dict(free=False), dict(free='false'), dict(gated=True),
    dict(closed=False), dict(paragraphs=[]), dict(paragraphs=['A teaser only']),
    dict(paragraphs=[PARAGRAPHS[0], 'Subscribe to read the rest of the report']),
    dict(paragraphs=[PARAGRAPHS[0], PARAGRAPHS[1] + '…'])])
def test_incomplete_or_restricted_page_is_never_full_text(kwargs):
    with pytest.raises(ValueError):
        parse_public_reuters(page(**kwargs), CNA)


def test_identity_mismatch_and_ambiguous_article_metadata_are_rejected():
    with pytest.raises(ValueError, match='identity_mismatch'):
        parse_public_reuters(page(url='https://www.channelnewsasia.com/business/other-report-6589307'), CNA)
    raw = page()
    duplicate = raw.replace(b'</script>', b'</script>' + raw[raw.find(b'<script'):raw.find(b'</script>') + 9], 1)
    with pytest.raises(ValueError, match='ambiguous'):
        parse_public_reuters(duplicate, CNA)


def test_article_time_unknown_is_not_filled_with_fetch_time():
    for date in ['', '2026-11-28T08:00:00', 'bad-date']:
        d = parse_public_reuters(page(date=date), CNA)
        assert d.published_at is None and d.publication_precision == 'unknown'


def test_inline_markup_and_breaks_preserve_words_without_running_scripts():
    paragraphs = ['A public <strong>financial</strong> report contains a line<br>break and more factual context. ' * 3]
    d = parse_public_reuters(page(paragraphs=paragraphs), CNA)
    assert '<strong>' not in d.body and 'financial' in d.body and 'line break' in d.body


@pytest.mark.parametrize('url', ['http://www.channelnewsasia.com/business/a-6589306',
    'https://user@www.channelnewsasia.com/business/a-6589306',
    'https://www.channelnewsasia.com.evil/business/a-6589306',
    'https://www.channelnewsasia.com:8443/business/a-6589306',
    'https://127.0.0.1/business/a-6589306',
    'https://www.channelnewsasia.com/rss',
    'https://finance.yahoo.com/markets/articles/a.html?next=other'])
def test_unregistered_destinations_are_rejected_before_fetch(url):
    calls = []
    http = PublicHTTP(httpx.MockTransport(lambda req: calls.append(req)))
    try:
        with pytest.raises(ValueError):
            read_public_reuters(http, url)
        assert not calls
    finally:
        http.client.close()


@pytest.mark.parametrize('status', [302, 401, 403, 429])
def test_no_redirect_or_access_failure_retry(status):
    calls = []
    def transport(req):
        calls.append(req)
        return httpx.Response(status, headers={'location': 'https://example.org/alternate'})
    http = PublicHTTP(httpx.MockTransport(transport))
    try:
        with pytest.raises(httpx.HTTPStatusError):
            read_public_reuters(http, CNA)
        assert len(calls) == 1
    finally:
        http.client.close()


def test_reader_makes_one_public_request_with_no_account_credentials():
    calls = []
    def transport(req):
        calls.append(req)
        return httpx.Response(200, content=page())
    http = PublicHTTP(httpx.MockTransport(transport))
    try:
        d = read_public_reuters(http, CNA)
        assert d.content_status == 'full_text' and len(calls) == 1
        assert 'authorization' not in calls[0].headers and 'cookie' not in calls[0].headers
    finally:
        http.client.close()
