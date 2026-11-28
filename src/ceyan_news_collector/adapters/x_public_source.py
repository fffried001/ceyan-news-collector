"""Read JSON strings embedded in logged-out X HTML; never execute page scripts."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser

from .domain import Collection, Document, now


class _Scripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.scripts, self.parts = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.parts = []

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.parts is not None:
            self.scripts.append("".join(self.parts))
            self.parts = None


def _timelines(node, depth=0):
    if depth > 48:
        raise ValueError("x_public_data_too_deep")
    if isinstance(node, dict):
        timeline = node.get("timeline")
        if isinstance(timeline, dict) and isinstance(timeline.get("instructions"), list):
            yield timeline["instructions"]
        for value in node.values():
            yield from _timelines(value, depth + 1)
    elif isinstance(node, list):
        for value in node:
            yield from _timelines(value, depth + 1)


def profile_posts(html):
    parser = _Scripts()
    parser.feed(html)
    decoder = json.JSONDecoder()
    for script in parser.scripts:
        for match in re.finditer(r'\bkind\s*:\s*"Result\.Ok"\s*,\s*value\s*:\s*', script):
            try:
                payload, _ = decoder.raw_decode(script, match.end())
                data = json.loads(payload) if isinstance(payload, str) else None
            except (ValueError, TypeError, RecursionError):
                continue
            for instructions in _timelines(data):
                entries = []
                pinned = set()
                for instruction in instructions:
                    if not isinstance(instruction, dict):
                        raise ValueError("x_public_instruction_contract_changed")
                    if instruction.get("__typename") == "TimelinePinEntry":
                        entries.append(instruction.get("entry"))
                        if isinstance(instruction.get("entry"), dict):
                            pinned.add(instruction["entry"].get("entry_id"))
                    elif instruction.get("__typename") == "TimelineAddEntries":
                        entries.extend(instruction.get("entries", []))
                posts = []
                for entry in entries:
                    if not isinstance(entry, dict) or not str(entry.get("entry_id", "")).startswith("tweet-"):
                        continue
                    post = entry.get("content", {}).get("content", {}).get("tweet_results", {}).get("result", {})
                    if post.get("__typename") == "TweetWithVisibilityResults":
                        post = post.get("tweet", {})
                    if post.get("__typename") != "Tweet":
                        raise ValueError("x_public_post_unavailable")
                    if entry["entry_id"] != "tweet-" + str(post.get("rest_id", "")):
                        raise ValueError("x_public_entry_identity_mismatch")
                    posts.append({**post, "_public_pinned": entry["entry_id"] in pinned})
                return posts
    raise ValueError("x_public_profile_contract_changed")


class XPublicProfile:
    interval_seconds = 300
    max_posts = 20

    def __init__(self, http, account="Reuters"):
        if not re.fullmatch(r"[A-Za-z0-9_]{1,15}", account):
            raise ValueError("invalid_x_public_account")
        self.http, self.account = http, account
        self.id = "x_public_" + account.casefold()
        self.name = "X公开主页·@" + account
        self.independent_provider = {"reuters": "reuters", "reutersbiz": "reuters", "business": "bloomberg"}.get(account.casefold(), self.id)

    def collect(self, cursor=None):
        previous = None
        if cursor:
            try:
                previous = json.loads(cursor)
                if (not isinstance(previous, dict) or previous.get("account") != self.account.casefold()
                        or not isinstance(previous.get("window_ids"), list)
                        or not all(isinstance(x, str) and re.fullmatch(r"[0-9]{1,20}", x) for x in previous["window_ids"])):
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValueError("x_public_cursor_contract_changed") from None
        response = self.http.request("GET", "https://x.com/" + self.account)
        rows = profile_posts(response.content.decode("utf-8"))
        docs, seen, window_ids, rejected = [], set(), set(), 0
        for row in rows[:self.max_posts]:
            try:
                ident = str(row.get("rest_id", ""))
                if not re.fullmatch(r"[0-9]{1,20}", ident):
                    raise ValueError()
                author = row.get("core", {}).get("user_results", {}).get("result", {})
                author_core = author.get("core", {})
                if author_core.get("screen_name", "").casefold() != self.account.casefold():
                    raise ValueError()
                if row.get("reply_to_results") or row.get("legacy", {}).get("retweeted_status_result"):
                    raise ValueError()
                details = row.get("details", {})
                note = row.get("note_tweet", {}).get("note_tweet_results", {}).get("result", {})
                body = note.get("text") or details.get("full_text")
                if not isinstance(body, str) or not body.strip():
                    raise ValueError()
                stamp = details.get("created_at_ms")
                if isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or stamp <= 0:
                    raise ValueError()
                published = datetime.fromtimestamp(stamp / 1000, timezone.utc).isoformat()
                if ident in seen:
                    continue
                seen.add(ident)
                if not row.get("_public_pinned"):
                    window_ids.add(ident)
                partial = len(body) > 120000 or bool(row.get("note_tweet") and not note.get("text"))
                docs.append(Document(
                    id="x:" + ident, source_id=self.id, source_name="X · @" + self.account,
                    source_record_id=ident, title=body[:120], body=body[:120000],
                    url="https://x.com/" + self.account + "/status/" + ident,
                    published_at=published, publication_precision="second", collected_at=now(),
                    category="全球与市场", evidence_kind="opinion",
                    content_status="partial_text" if partial else "feed_text",
                    metadata={"upstream": "x", "discovered_via": "logged_out_public_profile",
                              "author_id": author.get("rest_id"), "author_handle": self.account,
                              "author_name": author_core.get("name"), "language": row.get("legacy", {}).get("lang"),
                              "edit_control": row.get("edit_control"),
                              "body_completeness": "partial_post" if partial else "public_post_text"},
                    limitations=["公开账户原帖，保留作者归属；报道内容仍需原始资料核验。",
                                 "免登录主页通常仅约5条原帖及置顶；不含完整历史、转发、回复、媒体或链接文章正文。"],
                ))
            except (AttributeError, TypeError, ValueError, OverflowError, OSError):
                rejected += 1
        docs.sort(key=lambda d: d.published_at or "", reverse=True)
        disjoint = bool(previous and previous["window_ids"] and window_ids
                        and not window_ids.intersection(previous["window_ids"]))
        errors = (["相邻公开主页窗口没有重叠，期间可能漏帖；不补造缺失记录。"] if disjoint else [])
        if rejected or len(rows) > self.max_posts:
            errors.append("部分帖子未通过身份/正文/时间核验，或超过单次20条上限。")
        if rows and not docs:
            raise ValueError("x_public_posts_failed_validation")
        return Collection(
            source_id=self.id, status="gap" if errors else "partial" if docs else "empty", documents=docs,
            coverage="指定@" + self.account + "免登录主页，每5分钟最多20条；通常约5条原帖，窗口可能陈旧，完整性未知。",
            error="；".join(errors) or None,
            cursor=json.dumps({"account": self.account.casefold(), "window_ids": sorted(window_ids)}, separators=(",", ":")) if docs else cursor,
        )
