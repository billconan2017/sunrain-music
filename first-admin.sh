#!/bin/sh
# Only for an empty independent installation. No public port is needed for setup.
set -eu
cd "$(dirname "$0")"
docker compose up -d --no-build player
docker compose run --rm --no-deps --entrypoint python music -B -c '
from getpass import getpass
import json,urllib.request,urllib.error,time
base="http://player:4533"
for _ in range(30):
    try:
        urllib.request.urlopen(base+"/ping",timeout=2).close()
        break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit("播放器未启动，操作终止")
user=input("新管理员账号：").strip()
password=getpass("设置新管理员密码：")
if not user or not password or password!=getpass("再次输入密码："):
    raise SystemExit("输入不一致或为空，未创建账号")
req=urllib.request.Request(base+"/auth/createAdmin",json.dumps({"username":user,"password":password}).encode(),{"Content-Type":"application/json"})
try:
    with urllib.request.urlopen(req,timeout=6) as res:
        if json.load(res).get("isAdmin") is not True: raise SystemExit("未能初始化")
except urllib.error.HTTPError as exc:
    raise SystemExit("首次创建未完成，可能已有用户。HTTP "+str(exc.code))
print("首次管理员已建立。")
'
docker compose up -d --no-build music
