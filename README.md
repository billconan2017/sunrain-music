# 曦宝music

面向个人音乐库的网页播放器和整理后台。首页按歌曲浏览，提供歌手、专辑、歌词、歌单和独立 MV 队列。管理员可以核对来源、确认歌词和封面候选。歌曲标签、收藏、播放记录及审核写入独立 SQLite 库，音视频目录始终只读。

这一版使用 Python 服务和原生网页界面，支持 Android 0.5.0 客户端协议。历史版本以 Navidrome 为播放服务，两个版本的账号与数据库不能直接混用。请以新目录独立试用，避免复用旧数据库、旧容器配置或旧项目名。保留旧部署和备份可用于回退。

## 从源码在可信局域网部署

需要 Linux 和 Docker Compose v2。音频和视频源各为一个已存在的独立目录，位于同一文件系统。暂时没有视频时请指定一个空目录。两个目录都应支持目标用户读取，且不要嵌套运行数据目录。Docker 需要看到稳定的源目录编号。

在项目根目录执行以下命令。用实际运行容器的普通用户准备可写目录，确保其 UID 和 GID 与配置一致。

```sh
mkdir -p state/data state/config
chmod 700 state/data state/config
cp -n .env.example .env
```

编辑 `.env`。将 `AUDIO_DIR` 与 `VIDEO_DIR` 指向宿主机的绝对路径，`PUID` 与 `PGID` 填入能读取媒体并写入这两个 state 目录的用户和组编号。未设置源目录时，Compose 使用不存在的占位路径并禁止自动创建目录，配置校验可通过，容器会拒绝启动。

默认仅允许本机通过 `http://127.0.0.1:8080/` 访问。如需用手机访问，将 `XIBAO_BIND` 设为服务器的具体局域网 IPv4 地址，按需修改 `XIBAO_PORT`。不要绑定所有网卡。默认使用 HTTP，仅适用于可信内网，避免在公网发布。

后台按负载主动让出资源，默认不设置 CPU 硬配额。需要固定处理器时，可在支持该功能的主机上启用 `worker` 下的 `cpuset` 并指定可用的 CPU 编号。

```sh
docker compose config --quiet
docker compose build web
docker compose run --rm setup
docker compose up -d
docker compose ps -a
```

首次初始化会要求设置管理员用户名和密码。账号没有默认密码，仅存储带盐的密码摘要。初始化完成后用 `http://<XIBAO_BIND>:<XIBAO_PORT>/` 登录。如果端口、域名或协议与配置不同，服务会拒绝访问。管理员可在曲库管理查看账号申请与整理进度。

## 工作方式和限制

1. 初始化会检查两个只读挂载并登记目录身份。清点任务首先读取目录、文件状态和附件关系。正常完成后该容器退出，网页进程和后台任务才启动。后续重启沿用现有清单。
2. 后台按文件名和上级目录先建立浏览索引，再以低优先级读取标签、封面与歌词。目录归类计数包含尚未深度读取的曲目。重复运行只会继续未完成的任务，不会自动移除已失效记录。大规模目录重排请先停服、备份，再用独立数据目录验证。
3. 选填的联网查询默认关闭。管理员可以在曲库管理中开启或暂停。查询会发送曲名、歌手、专辑等必要的元数据，不上传音视频、私人路径或登录信息。填入可公开的 `XIBAO_CONTACT` HTTPS 网址才会启用 MusicBrainz 候补查询。第三方服务可能限流，来源不明确的歌词或封面只进入候选。
4. 视频原格式直出，能否解码由浏览器或 Android 系统播放器决定。服务器不转码、不删除媒体，不通过指纹自动合并文件。
5. 需要备份时先运行 `docker compose stop`，再一起备份 `state/config`、`state/data` 和部署配置。妥善保管这些私有数据。应用不会替你备份原件。源目录位置或文件系统发生变化时，先确认原始挂载和数据一致，再决定如何重新建库。

## 本地验证

在 Python 3.12 的独立环境安装依赖后运行测试，测试使用合成数据，无需媒体文件或联网查询服务。

```sh
python -m pip install -r requirements.lock
PYTHONPATH=code python -B -m unittest discover -s tests
```

Docker 构建也会执行测试。服务入口为 `code/bootstrap.py`。后台任务在 `code/worker.py`。目录规则、派生索引及联网审核分别位于 `archive_metadata.py`、`reindex.py`、`online.py`。网页静态资源在 `code/ui`，无前端打包步骤。参考来源和许可证见 [第三方声明](THIRD_PARTY_NOTICES.md) 及 [GPL v3](LICENSE)。

