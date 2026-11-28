"""Optional, bounded X collection using the user's explicitly supplied session."""
from __future__ import annotations

import asyncio
from contextlib import aclosing
from datetime import datetime
import getpass
import os
from pathlib import Path
import re
import sys
import tempfile
import time

from .adapters.domain import Collection, Document, now
from .storage import Journal


def account_name(value):
    value = value.removeprefix('@')
    if not re.fullmatch(r'[A-Za-z0-9_]{1,15}', value):
        raise ValueError('X account must be a public handle, such as ReutersBiz')
    return value


def cookie_header(auth_token, ct0):
    if not all(isinstance(v, str) and re.fullmatch(r'[0-9a-fA-F]{20,1024}', v) for v in (auth_token, ct0)):
        raise ValueError('Invalid X session values; enter only auth_token and ct0 locally')
    return f'auth_token={auth_token}; ct0={ct0}'


def read_session():
    values = [os.environ.get(key) for key in ('CEYAN_X_AUTH_TOKEN', 'CEYAN_X_CT0')]
    if any(values):
        return cookie_header(*values)
    if not sys.stdin.isatty():
        raise ValueError('X session missing; run x-collect in a local terminal or supply both CEYAN_X_AUTH_TOKEN and CEYAN_X_CT0')
    print('在本机输入采集账号的X会话值，输入不回显；不要发到聊天或写入Git。', file=sys.stderr)
    return cookie_header(getpass.getpass('auth_token: '), getpass.getpass('ct0: '))


def _client_types():
    # Select the backend before importing twscrape. Its default curl backend was
    # verified against a real public timeline; httpx timed out in that trial.
    os.environ['TWS_TELEMETRY'] = '0'
    os.environ['TWS_HTTP_BACKEND'] = 'curl'
    try:
        from loguru import logger
        from twscrape import API, AccountsPool
    except ImportError:
        raise ValueError('Install the optional X client first: python -m pip install ".[x]"') from None
    logger.disable('twscrape')
    return API, AccountsPool


def _post(tweet, account):
    if getattr(getattr(tweet, 'user', None), 'username', '').casefold() != account.casefold():
        return None
    if getattr(tweet, 'retweetedTweet', None) or getattr(tweet, 'inReplyToTweetId', None):
        return None
    ident, body, stamp = str(getattr(tweet, 'id', '')), getattr(tweet, 'rawContent', ''), getattr(tweet, 'date', None)
    if not re.fullmatch(r'[0-9]{1,20}', ident) or not isinstance(body, str) or not body.strip():
        return None
    if not isinstance(stamp, datetime) or stamp.tzinfo is None or len(body) > 120000:
        return None
    return Document(
        id='x:' + ident, source_id='x_session_' + account.casefold(), source_name='X · @' + account,
        source_record_id=ident, title=body[:120], body=body,
        url=f'https://x.com/{account}/status/{ident}', published_at=stamp.isoformat(),
        publication_precision='second', collected_at=now(), category='全球与市场',
        evidence_kind='opinion', content_status='feed_text',
        metadata={'upstream': 'x', 'author_handle': account, 'discovered_via': 'authenticated_web_timeline',
                  'independent_provider': {'reuters': 'reuters', 'reutersbiz': 'reuters', 'business': 'bloomberg'}.get(account.casefold(), account.casefold())},
        limitations=['限定账号和条数的公开原帖窗口；不含转发、回复或链接文章正文，不保证完整历史。'],
    )


def _remove_cache(folder, private_root):
    folder, private_root = folder.resolve(), private_root.resolve()
    if folder.parent != private_root or not folder.name.startswith('x-session-'):
        raise ValueError('session_cleanup_outside_private_root')
    for suffix in ('', '-wal', '-shm', '-journal'):
        target = folder / ('accounts.sqlite3' + suffix)
        if target.is_file() and not target.is_symlink():
            target.unlink()
    folder.rmdir()


async def _scrape(account, limit, seconds, cookies, private_root, client_types):
    API, AccountsPool = client_types
    private_root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix='x-session-', dir=private_root))
    docs, error, cleaned = {}, None, False
    try:
        pool = AccountsPool(db_file=str(folder / 'accounts.sqlite3'), raise_when_no_account=True, wait_timeout=0)
        await pool.add_account_cookies('local_collector_session', cookies)
        api = API(pool=pool)

        async def read():
            user = await api.user_by_login(account)
            if user is None or user.username.casefold() != account.casefold():
                raise ValueError('target_not_resolved')
            inspected = 0
            async with aclosing(api.user_tweets(user.id, limit=limit)) as timeline:
                async for tweet in timeline:
                    inspected += 1
                    post = _post(tweet, account)
                    if post:
                        docs[post.id] = post
                    if inspected >= limit:
                        break
        await asyncio.wait_for(read(), timeout=seconds)
    except TimeoutError:
        error = 'X_session_timeout'
    except Exception as exc:
        error = type(exc).__name__  # Never emit vendor exception bodies or session values.
    finally:
        try:
            _remove_cache(folder, private_root)
            cleaned = True
        except (OSError, ValueError):
            error = 'X_session_cache_cleanup_failed'
    rows = sorted(docs.values(), key=lambda d: d.published_at, reverse=True)
    status = ('gap' if rows else 'failed') if error else ('partial' if rows else 'empty')
    result = Collection(source_id='x_session_' + account.casefold(), status=status, documents=rows,
                        coverage=f'@{account}登录后的公开时间线，最多检查{limit}条，网络读取最长{seconds}秒；非完整历史。',
                        error=error)
    return result, cleaned


def collect_x(account, database, limit=40, seconds=60, interval=300, force=False, *, session_loader=None, client_types=None):
    account = account_name(account)
    if not 1 <= limit <= 100 or not 10 <= seconds <= 90 or not 60 <= interval <= 86400:
        raise ValueError('X limits: limit 1..100, seconds 10..90, interval 60..86400')
    journal = Journal(database)
    try:
        identity = 'x_session_' + account.casefold()
        state, clock = journal.state(identity), time.time()
        if not force and clock < state['next_due']:
            return {'source': identity, 'status': 'scheduled_wait', 'next_due': state['next_due']}
        types = client_types or _client_types()
        cookies = (session_loader or read_session)()
        result, cleaned = asyncio.run(_scrape(account, limit, seconds, cookies, Path(database).parent / 'private', types))
        failures = state['failures'] + 1 if result.error else 0
        delay = min(3600, 300 * 2 ** min(failures, 4)) if failures else interval
        summary = journal.save(result, now(), time.time() + delay, failures)
        return {**summary, 'session_cache_removed': cleaned, 'client': 'twscrape', 'model_calls': 0}
    finally:
        journal.close()
