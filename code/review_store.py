# SPDX-License-Identifier: GPL-3.0-only
"""Track decisions in the catalog. Call under the library lock and DB transaction.

Keep the last observation of a path even if a scan no longer finds that file.
Only the first observation can pass automatically. A changed version always
requires a new decision unless the library itself verified a tag-only write.
"""
import json
import secrets
from contextlib import contextmanager
from dataclasses import dataclass

from review_core import FIELDS, blocking, screen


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
