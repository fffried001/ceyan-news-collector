import argparse
import json
from pathlib import Path
import sys
import httpx

from .collector import collect, list_sources
from .storage import Journal
from .adapters.reuters_public_bodies import read_public_reuters
from .adapters.sources import PublicHTTP


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='公开资讯采集工具；按来源运行，无模型调用，X登录采集为可选功能。')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('sources', help='列出来源ID、启用状态和覆盖范围')
    run = commands.add_parser('collect', help='按指定来源采集一次，保留游标和历史版本')
    run.add_argument('--source', action='append', default=[])
    run.add_argument('--config', type=Path)
    run.add_argument('--db', type=Path, default=Path('data/news.sqlite3'))
    run.add_argument('--force', action='store_true', help='忽略本地来源间隔；只用于人工复核')
    xrun = commands.add_parser('x-collect', help='用自己的X登录会话采集指定公开账号；需要安装.[x]')
    xrun.add_argument('--account', default='ReutersBiz')
    xrun.add_argument('--limit', type=int, default=40, help='每轮最多检查的时间线记录数，1至100')
    xrun.add_argument('--seconds', type=int, default=60, help='本轮网络读取超时，10至90秒')
    xrun.add_argument('--interval', type=int, default=300, help='来源最小重访间隔，60至86400秒')
    xrun.add_argument('--db', type=Path, default=Path('data/news.sqlite3'))
    xrun.add_argument('--force', action='store_true', help='仅用于人工复核，忽略本地重访间隔')
    for name in ['search', 'export']:
        p = commands.add_parser(name)
        p.add_argument('--db', type=Path, default=Path('data/news.sqlite3'))
        p.add_argument('--source')
        p.add_argument('--query')
        p.add_argument('--limit', type=int, default=20 if name == 'search' else 10000)
        if name == 'export':
            p.add_argument('--output', type=Path, required=True)
        else:
            p.add_argument('--full', action='store_true')
    p = commands.add_parser('body', help='读取一篇显式指定的路透公开转载页')
    p.add_argument('--url', required=True)
    p.add_argument('--output', type=Path, default=Path('data/bodies'))
    args = parser.parse_args(argv)
    try:
        if args.command == 'sources':
            emit(list_sources())
        elif args.command == 'x-collect':
            from .x_session import collect_x
            value = collect_x(args.account, args.db, args.limit, args.seconds, args.interval, args.force)
            emit(value)
            return 1 if value.get('error') else 0
        elif args.command == 'collect':
            selected = list(args.source)
            if args.config:
                configuration = json.loads(args.config.read_text(encoding='utf-8-sig'))
                if not isinstance(configuration, dict):
                    raise ValueError('Config must be a JSON object')
                configured = configuration.get('sources')
                if not isinstance(configured, list) or not all(isinstance(x, str) for x in configured):
                    raise ValueError('Config sources must be a list of source IDs')
                selected.extend(configured)
            if not selected:
                raise ValueError('Choose --source ID or --config examples/finance.json')
            value = collect(selected, args.db, args.force)
            emit(value)
            return 1 if any(row.get('error') for row in value) else 0
        elif args.command in ['search', 'export']:
            if not args.db.exists():
                raise ValueError('Database does not exist; run collect first')
            journal = Journal(args.db)
            try:
                rows = journal.search(args.source, args.query, args.limit)
            finally:
                journal.close()
            if args.command == 'export':
                args.output.parent.mkdir(parents=True, exist_ok=True)
                with args.output.open('w', encoding='utf-8') as target:
                    for row in rows:
                        target.write(json.dumps(row, ensure_ascii=False) + '\n')
                emit({'output': str(args.output), 'documents': len(rows), 'limit': args.limit})
            else:
                if not args.full:
                    rows = [{**row, 'body': row['body'][:300]} for row in rows]
                emit(rows)
        elif args.command == 'body':
            http = PublicHTTP()
            try:
                d = read_public_reuters(http, args.url)
                args.output.mkdir(parents=True, exist_ok=True)
                name = d.id.split(':')[-1] + '-' + d.version[:12] + '.json'
                target = args.output / name
                target.write_text(json.dumps({**d.model_dump(), 'version': d.version}, ensure_ascii=False, indent=2), encoding='utf-8')
                emit({'path': str(target), 'title': d.title, 'characters': len(d.body), 'status': d.content_status})
            finally:
                http.client.close()
        return 0
    except httpx.HTTPError as error:
        detail = 'HTTP_' + str(error.response.status_code) if hasattr(error, 'response') else type(error).__name__
        print('Public source request failed: ' + detail, file=sys.stderr)
        return 1
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        print('已取消本机输入。', file=sys.stderr)
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
