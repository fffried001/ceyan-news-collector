"""Opt-in official X timelines, within the existing single news collector.

Configuration is service-local environment only; no credential copying or
browser login. Public posts are attributed opinions, never verified disclosures.
Contract checked against https://docs.x.com/x-api/users/get-posts on 2026-10-24.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

import httpx

from .domain import Collection, Document, now
from .sources import UnconfiguredSource


def configured(http):
    token = os.getenv('CEYAN_X_BEARER_TOKEN', '').strip()
    accounts = list(dict.fromkeys(x.strip() for x in os.getenv('CEYAN_X_USER_IDS', '').split(',') if x.strip()))
    if os.getenv('CEYAN_X_ENABLED') != '1' or not token or not accounts:
        return UnconfiguredSource('x', 'X公开账户', '官方接口适配已登记；需要配置访问凭据、公开账户ID和启用开关。未接通，不使用Cookie或替代源。')
    if len(accounts) > 10 or any(not re.fullmatch(r'[0-9]{1,19}', x) for x in accounts):
        return UnconfiguredSource('x', 'X公开账户', 'X账户配置无效：仅接受1至10个公开账户数字ID。')
    return XTimelines(http, token, accounts)


class XTimelines:
    id = 'x'
    name = 'X公开账户'
    interval_seconds = 3600

    def __init__(self, http, token, accounts, pages=2):
        self.http, self._token, self.accounts, self.pages = http, token, accounts, pages

    def collect(self, cursor=None):
        try:
            state = json.loads(cursor) if cursor else {}
            if not isinstance(state, dict) or set(state)-set(self.accounts):
                raise ValueError()
        except (TypeError, ValueError):
            return Collection(source_id=self.id,status='gap',coverage='账户范围已改变或游标无效；需明确重新设定读取窗口',cursor=cursor)
        documents, errors = [], []
        at = datetime.now(timezone.utc)
        for account in self.accounts:
            previous = state.get(account, {})
            if not isinstance(previous, dict):
                errors.append('游标格式无效');continue
            work = dict(previous)
            if not work.get('end_time'):
                work['end_time'] = (at-timedelta(seconds=30)).isoformat().replace('+00:00','Z')
                if not work.get('since_id'):
                    work['start_time'] = (at-timedelta(days=7)).isoformat().replace('+00:00','Z')
            batch = []
            try:
                for _ in range(self.pages):
                    params = {'max_results':50,'exclude':'retweets',
                              'post.fields':'created_at,text,note_post,lang,edit_controls',
                              **{k:work[k] for k in ('since_id','start_time','end_time') if work.get(k)}}
                    if work.get('next_token'):params['pagination_token']=work['next_token']
                    response = self.http.request('GET',f'https://api.x.com/2/users/{account}/tweets',
                        headers={'Authorization':'Bearer '+self._token},params=params)
                    data=response.json()
                    if data.get('errors') or not isinstance(data.get('meta'),dict) or not isinstance(data.get('data',[]),list):
                        raise ValueError('response_contract')
                    for row in data.get('data',[]):
                        ident=str(row.get('id',''))
                        if not re.fullmatch(r'[0-9]{1,19}',ident):raise ValueError('post_identity')
                        body=(row.get('note_post') or {}).get('text') or row.get('text')
                        stamp=row.get('created_at')
                        if not isinstance(body,str) or not body.strip() or not stamp or datetime.fromisoformat(stamp.replace('Z','+00:00')).tzinfo is None:
                            raise ValueError('post_content_or_time')
                        batch.append(Document(id='x:'+ident,source_id=self.id,source_name=self.name,
                            source_record_id=ident,title=body[:120],body=body,url=f'https://x.com/i/status/{ident}',
                            published_at=stamp,publication_precision='second',collected_at=now(),
                            category='全球与市场',evidence_kind='opinion',content_status='feed_text',
                            metadata={'author_id':account,'language':row.get('lang'),'edit_controls':row.get('edit_controls')},
                            limitations=['公开账户帖子，未独立核实；不等于公司公告。','未抓取链接目标、图片、视频或完整对话；不宣称全历史。']))
                        work['newest_id']=str(max(int(work.get('newest_id','0')),int(ident)))
                    work['next_token']=data['meta'].get('next_token')
                    if not work['next_token']:
                        work={'since_id':work.get('newest_id',work.get('since_id'))}
                        break
                state[account]=work
                documents.extend(batch)
            except httpx.HTTPStatusError as exc:
                errors.append('X接口HTTP '+str(exc.response.status_code)+'；保留上次游标，未自动切换来源')
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                errors.append('X读取或合同校验失败；未记录凭据或响应正文，保留上次游标')
        pending=any(x.get('next_token') for x in state.values())
        return Collection(source_id=self.id,status='gap' if errors or pending else 'partial' if documents else 'empty',
            documents=documents,cursor=json.dumps(state,separators=(',',':')),
            coverage='指定公开账户，初次最多回看7天，每账号每轮最多2页、每页50条；分页未完成则下轮续读。',
            error='；'.join(errors) if errors else '分页尚未读完' if pending else None)
