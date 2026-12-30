# SPDX-License-Identifier: GPL-3.0-only
"""Track decisions in the catalog. Call under the library lock and DB transaction.

Keep the last observation of a path even if a scan no longer finds that file.
Only the first observation can pass automatically. A changed version always
requires a new decision unless the library itself verified a tag-only write.
"""
import json
import secrets
from dataclasses import dataclass

from review_core import FIELDS, blocking, screen


@dataclass(frozen=True)
class Decision:
    status: str
    version: str
    reason: str
    draft: dict

    def describe(self, tags):
        issues = screen(tags)
        for key in FIELDS:
            if not tags.get(key):
                issues.setdefault(key, 'missing')
        return dict(reviewStatus=self.status, reviewVersion=self.version,
                    reviewReason=self.reason, reviewIssues=issues,
                    published=self.status == 'approved')


def _stamp(item):
    # The public ID deliberately excludes ctime. Approval must also notice
    # same-size writes with a restored mtime, and changes of the storage device.
    return json.dumps([item['id'], *item['_scanVersion'], item.get('_importVersion')])


class ReviewStore:
    def __init__(self, db):
        self.db = db
        self.db.execute("""CREATE TABLE IF NOT EXISTS track_reviews(
            path TEXT PRIMARY KEY, stamp TEXT NOT NULL, version TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('approved','pending','manual')),
            reason TEXT NOT NULL, draft TEXT NOT NULL)""")

    def save(self, item, status, reason='', draft=None):
        decision = Decision(status, secrets.token_hex(16), reason, dict(draft or {}))
        self.db.execute('INSERT OR REPLACE INTO track_reviews VALUES(?,?,?,?,?,?)',
                        (item['path'], _stamp(item), decision.version, status, reason,
                         json.dumps(decision.draft, ensure_ascii=False)))
        item['_review'] = decision
        return decision

    def scan(self, data):
        """Attach decisions before any matching. Return IDs with stale fingerprint caches."""
        previous = {path: (stamp, Decision(status, token, reason, json.loads(draft)))
                    for path, stamp, token, status, reason, draft in self.db.execute(
                        'SELECT path,stamp,version,status,reason,draft FROM track_reviews')}
        changed = set()
        for key, (item, _, _) in data.items():
            record = previous.get(item['path'])
            tags = item.get('_importTags', item)
            if not record:
                self.save(item, 'pending' if blocking(tags) else 'approved')
            elif record[0] != _stamp(item):
                changed.add(key)
                self.save(item, 'pending', '文件版本已变化，请重新核对')
            elif record[1].status == 'approved' and blocking(tags):
                self.save(item, 'pending', '标签需要重新核对')
            else:
                item['_review'] = record[1]
        return changed

    def check(self, item, version):
        current = self.db.execute('SELECT version,stamp FROM track_reviews WHERE path=?',
                                  (item['path'],)).fetchone()
        if not version or current != (version, _stamp(item)) or item['_review'].version != version:
            raise ValueError('审核记录已变化，请刷新后重试')


def validate_fields(fields, allowed):
    if fields is None:
        return {}
    if not isinstance(fields, dict) or set(fields) - set(allowed):
        raise ValueError('审核字段无效')
    changes = {}
    for name, value in fields.items():
        if (not isinstance(value, str) or len(value) > 512 or
                any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in value)):
            raise ValueError('审核字段格式无效')
        if value.strip():
            changes[name] = value.strip()
    return changes


def require_identity(tags):
    problems = blocking(tags)
    if 'title' in problems or 'artist' in problems:
        raise ValueError('请填写有效的曲名和歌手，去除乱码及占位文字')
    if problems:
        raise ValueError('请先修正专辑、专辑歌手或作曲字段中的乱码或广告')
