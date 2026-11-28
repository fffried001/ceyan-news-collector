import json

import pytest
import httpx

from ceyan_news_collector import collector
from ceyan_news_collector.adapters.domain import Collection, Document, now
from ceyan_news_collector.cli import main
from ceyan_news_collector.storage import Journal


class FixtureSource:
    id = 'fixture'
    interval_seconds = 300
    body = 'A public financial update with complete source attribution.'
    failure = False

    def collect(self, cursor=None):
        if self.failure:
            raise ValueError('private response text must not leak')
        d = Document(id='fixture:1', source_id=self.id, source_name='Fixture public publisher',
            source_record_id='1', title='Public financial news', body=self.body,
            url='https://example.com/news/1', published_at='2026-11-28T08:00:00+00:00',
            publication_precision='second', collected_at=now(), category='全球与市场',
            evidence_kind='media_report', content_status='feed_text')
        return Collection(source_id=self.id, status='partial', documents=[d], coverage='Constructed test input', cursor='one')


def test_duplicates_revisions_failures_and_saved_cursor(tmp_path, monkeypatch):
    source = FixtureSource()
    monkeypatch.setattr(collector, 'build_sources', lambda http: [source])
    path = tmp_path / 'news.sqlite3'
    first = collector.collect(['fixture'], path)
    assert first[0]['added'] == 1
    assert collector.collect(['fixture'], path)[0]['status'] == 'scheduled_wait'
    assert collector.collect(['fixture'], path, force=True)[0]['added'] == 0
    source.body = 'The publisher corrected its original factual report.'
    assert collector.collect(['fixture'], path, force=True)[0]['revised'] == 1
    source.failure = True
    failed = collector.collect(['fixture'], path, force=True)[0]
    assert failed['status'] == 'failed' and failed['error'] == 'ValueError'
    journal = Journal(path)
    try:
        assert journal.state('fixture')['cursor'] == 'one'
        assert journal.search()[0]['body'] == source.body
        assert journal.db.execute('SELECT COUNT(*) FROM versions').fetchone()[0] == 2
    finally:
        journal.close()


def test_unknown_source_does_not_create_database(tmp_path):
    path = tmp_path / 'not-created.sqlite3'
    with pytest.raises(ValueError, match='Unknown source'):
        collector.collect(['not-a-real-source'], path)
    assert not path.exists()


def test_catalog_is_available_without_network_or_pc(monkeypatch):
    monkeypatch.delenv('CEYAN_X_ENABLED', raising=False)
    rows = {row['id']: row for row in collector.list_sources()}
    assert len(rows) == 60
    assert sum(row['enabled'] for row in rows.values()) == 49
    assert rows['x_public_business']['independent_provider'] == 'bloomberg'
    assert rows['x_public_reutersbiz']['independent_provider'] == 'reuters'


def test_cli_config_search_export_and_invalid_config(tmp_path, monkeypatch, capsys):
    source = FixtureSource()
    monkeypatch.setattr(collector, 'build_sources', lambda http: [source])
    path = tmp_path / 'news.sqlite3'
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({'sources': ['fixture']}), encoding='utf-8')
    assert main(['collect', '--config', str(config), '--db', str(path)]) == 0
    assert main(['search', '--db', str(path), '--query', 'financial', '--full']) == 0
    export = tmp_path / 'news.jsonl'
    assert main(['export', '--db', str(path), '--output', str(export)]) == 0
    assert json.loads(export.read_text(encoding='utf-8'))['id'] == 'fixture:1'
    config.write_text('{"sources":"bad"}', encoding='utf-8')
    assert main(['collect', '--config', str(config), '--db', str(path)]) == 2
    assert 'Config sources' in capsys.readouterr().err


def test_body_http_failure_is_reported_without_traceback(tmp_path, monkeypatch, capsys):
    import ceyan_news_collector.cli as cli
    def unavailable(http, url):
        request = httpx.Request('GET', url)
        response = httpx.Response(403, request=request)
        raise httpx.HTTPStatusError('Source access denied', request=request, response=response)
    monkeypatch.setattr(cli, 'read_public_reuters', unavailable)
    assert main(['body', '--url', 'https://www.channelnewsasia.com/business/report-6589306', '--output', str(tmp_path / 'body')]) == 1
    assert 'HTTP_403' in capsys.readouterr().err
    assert not (tmp_path / 'body').exists()


def test_array_config_fails_before_network(tmp_path, capsys):
    config = tmp_path / 'config.json'
    config.write_text('[]', encoding='utf-8')
    assert main(['collect', '--config', str(config)]) == 2
    assert 'JSON object' in capsys.readouterr().err
