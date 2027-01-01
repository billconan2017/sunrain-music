# SPDX-License-Identifier: GPL-3.0-only
"""Private one-time provisioning and fail-closed, read-only library guard."""
import getpass
import hashlib
import json
import os
from pathlib import Path
import runpy
import secrets
import stat
import sys
import warnings

DATA = Path('/data')
CONFIG = Path('/config')
ROOTS = DATA / 'source-roots.json'
ACCOUNT = CONFIG / 'owner.json'


def roots():
    result = {}
    for sub in ('音频', '视频'):
        p = Path('/library') / sub
        s = p.stat(follow_symlinks=False)
        if not stat.S_ISDIR(s.st_mode) or not (os.statvfs(p).f_flag & os.ST_RDONLY):
            raise SystemExit('Each library must be a read-only directory')
        result[sub] = [s.st_dev, s.st_ino]
    if result['音频'][0] != result['视频'][0] or result['音频'] == result['视频']:
        raise SystemExit('Use distinct audio/video directories on the same filesystem')
    return result


def write_new(path, data):
    with path.open('x', encoding='utf-8') as f:
        json.dump(data, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())


def initialize(sources):
    from accounts import USERNAME, valid_new_password
    if ACCOUNT.exists() or (DATA/'full.sqlite').exists():
        raise SystemExit('Account or database exists. Setup only runs on an empty instance.')
    if ROOTS.exists() and json.loads(ROOTS.read_text()) != sources:
        raise SystemExit('Source identities differ from the saved configuration.')
    if not sys.stdin.isatty():
        raise SystemExit('Interactive terminal required. Use docker compose run --rm setup')
    user = input('管理员用户名 (3–32 字符) > ').strip()
    if not USERNAME.fullmatch(user):
        raise SystemExit('Invalid username')
    warnings.simplefilter('error', getpass.GetPassWarning)
    pw = getpass.getpass('管理员密码 (6–128 字符) > ')
    if not valid_new_password(pw):
        raise SystemExit('密码须为 6 至 128 个可打印字符，首尾不留空格。')
    if pw != getpass.getpass('确认密码 > '):
        raise SystemExit('两次输入的密码不一致。')
    salt = secrets.token_bytes(24)
    digest = hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, 400000).hex()
    if not ROOTS.exists():
        write_new(ROOTS, sources)
    write_new(ACCOUNT, dict(username=user, salt=salt.hex(), digest=digest))
    print('初始化完成。现在可以运行 docker compose up -d')


def main(task):
    os.umask(0o077)
    sources = roots()
    if task == 'setup':
        return initialize(sources)
    if not ROOTS.is_file() or json.loads(ROOTS.read_text()) != sources:
        raise SystemExit('Verify setup and the two read-only source mounts')
    os.environ['XB_ROOTS'] = json.dumps(sources)
    if task == 'inventory':
        import inventory, libdb, projected, reindex, studio, online
        inventory.index()
        db = libdb.connect()
        try:
            studio.setup(db)
            for stmt in reindex.SCHEMA:
                db.execute(stmt)
            projected.setup(db)
            online.setup(db)
            db.commit()
        finally:
            db.close()
    elif task == 'worker':
        import worker
        worker.main()
    elif task == 'web':
        os.environ['LAB_STUDIO'] = '1'
        runpy.run_module('fullserver', run_name='__main__')
    else:
        raise SystemExit('Expected setup, inventory, worker or web')


if __name__ == '__main__':
    main(sys.argv[1])

