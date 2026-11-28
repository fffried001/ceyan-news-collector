from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from ceyan_news_collector.cli import main
from ceyan_news_collector.storage import Journal
from ceyan_news_collector import x_session as x


def tweet(**changes):
    return SimpleNamespace(**{**dict(id=123, rawContent='Original financial update',
        date=datetime(2026, 11, 28, 1, tzinfo=timezone.utc), user=SimpleNamespace(username='ReutersBiz'),
        retweetedTweet=None, inReplyToTweetId=None), **changes})


class Pool:
    def __init__(self, db_file, **kwargs):
        self.path = Path(db_file)

    async def add_account_cookies(self, username, cookies):
        self.path.write_text(cookies, encoding='utf-8')


class API:
    fail = False
    body = 'Original financial update'
    timeout_after_post = False

    def __init__(self, pool):
        pass

    async def user_by_login(self, account):
        if self.fail:
            raise RuntimeError('secret upstream response auth_token=DO_NOT_DISCLOSE')
        return SimpleNamespace(id=15110357, username=account)

    async def user_tweets(self, uid, limit):
        yield tweet(rawContent=self.body)
        if self.timeout_after_post:
            raise TimeoutError('private timeout text')


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(API, 'fail', False)
    monkeypatch.setattr(API, 'body', 'Original financial update')
    monkeypatch.setattr(API, 'timeout_after_post', False)
    return API, Pool


def collect(path, client, **kwargs):
    return x.collect_x('ReutersBiz', path, client_types=client,
                       session_loader=lambda: x.cookie_header('a' * 40, 'b' * 64), **kwargs)


def test_x_writes_shared_journal_deduplicates_and_retains_on_failure(tmp_path, client, monkeypatch):
    path = tmp_path / 'news.sqlite3'
    first = collect(path, client)
    assert first['added'] == first['count'] == 1 and first['session_cache_removed']
    assert collect(path, client, force=True)['added'] == 0
    monkeypatch.setattr(API, 'body', 'The original author corrected the report.')
    assert collect(path, client, force=True)['revised'] == 1
    monkeypatch.setattr(API, 'fail', True)
    failed = collect(path, client, force=True)
    assert failed['status'] == 'failed' and failed['error'] == 'RuntimeError'
    assert 'secret' not in json.dumps(failed)
    journal = Journal(path)
    try:
        assert len(journal.search('x_session_reutersbiz')) == 1
        assert journal.search()[0]['body'] == API.body
        assert journal.db.execute('SELECT COUNT(*) FROM versions').fetchone()[0] == 2
        assert 'DO_NOT_DISCLOSE' not in str(journal.db.execute('SELECT payload FROM runs').fetchall())
    finally:
        journal.close()
    assert not list((tmp_path / 'private').iterdir())


def test_wait_does_not_read_session_or_load_optional_client(tmp_path, client, monkeypatch):
    path = tmp_path / 'news.sqlite3'
    collect(path, client)
    def forbidden():
        raise AssertionError('must not request session during scheduled_wait')
    monkeypatch.setattr(x, '_client_types', forbidden)
    result = x.collect_x('ReutersBiz', path, session_loader=forbidden)
    assert result['status'] == 'scheduled_wait'


def test_timeout_retains_received_posts_and_cleans_session(tmp_path, client, monkeypatch):
    monkeypatch.setattr(API, 'timeout_after_post', True)
    result = collect(tmp_path / 'news.sqlite3', client)
    assert result['status'] == 'gap' and result['count'] == 1
    assert result['error'] == 'X_session_timeout' and result['session_cache_removed']
    assert not list((tmp_path / 'private').iterdir())


@pytest.mark.parametrize('changes', [
    {'user': SimpleNamespace(username='another_author')}, {'retweetedTweet': object()},
    {'inReplyToTweetId': 456}, {'date': datetime(2026, 11, 28)},
    {'rawContent': ''}, {'rawContent': 'a' * 120001}, {'id': 'not-a-post-id'},
])
def test_only_valid_original_posts_are_saved(changes):
    assert x._post(tweet(**changes), 'ReutersBiz') is None


def test_private_client_fields_are_not_copied():
    post = x._post(tweet(cookies='private_cookie', user=SimpleNamespace(username='ReutersBiz', password='private_cookie')), 'ReutersBiz')
    assert 'private_cookie' not in post.model_dump_json()
    assert post.metadata['independent_provider'] == 'reuters'


def test_session_validation_and_missing_noninteractive_input(monkeypatch):
    with pytest.raises(ValueError, match='Invalid X session'):
        x.cookie_header('a' * 40 + '; extra=value', 'b' * 64)
    monkeypatch.delenv('CEYAN_X_AUTH_TOKEN', raising=False)
    monkeypatch.delenv('CEYAN_X_CT0', raising=False)
    monkeypatch.setattr(x.sys.stdin, 'isatty', lambda: False)
    with pytest.raises(ValueError, match='X session missing'):
        x.read_session()
    monkeypatch.setenv('CEYAN_X_AUTH_TOKEN', 'a' * 40)
    monkeypatch.setenv('CEYAN_X_CT0', 'b' * 64)
    assert x.read_session() == x.cookie_header('a' * 40, 'b' * 64)


def test_invalid_target_and_limit_do_not_create_database(tmp_path):
    path = tmp_path / 'must-not-exist.sqlite3'
    with pytest.raises(ValueError):
        x.collect_x('https://x.com/ReutersBiz', path)
    with pytest.raises(ValueError):
        x.collect_x('ReutersBiz', path, limit=0)
    assert not path.exists()


def test_cleanup_refuses_unexpected_directory(tmp_path):
    with pytest.raises(ValueError, match='outside_private_root'):
        x._remove_cache(tmp_path, tmp_path / 'private')


def test_cli_x_collect_uses_parameters(tmp_path, monkeypatch, capsys):
    seen = []
    def fake(*args):
        seen.append(args)
        return {'source': 'x_session_reutersbiz', 'status': 'partial', 'count': 40, 'error': None}
    monkeypatch.setattr(x, 'collect_x', fake)
    path = tmp_path / 'news.sqlite3'
    assert main(['x-collect', '--account', 'ReutersBiz', '--limit', '40', '--interval', '900', '--db', str(path)]) == 0
    assert seen[0] == ('ReutersBiz', path, 40, 60, 900, False)
    assert json.loads(capsys.readouterr().out)['count'] == 40
