# Sunrain 音乐

个人音乐管理和播放系统。把已有音乐库以只读方式接入，查找、去重、补齐封面和歌词。网页与 Android 端共用播放账号。

**简体中文 / English**　登录页和播放器顶栏可以切换界面语言。网页和安卓分别记住各自的选择。歌曲名、歌手、歌词和原始文件路径保持不变。

Self-hosted music player and library manager. Choose English on the login screen or in the player toolbar. Switching the interface language keeps track metadata and lyrics in their original language. Source folders are mounted read-only. The player shows a preferred copy of each matched recording. Enrichment writes verified copies to a separate folder.

## 听歌与管理

- 听歌用 `/app/listen.html`。手机和电脑浏览器共用播放账号，支持发现音乐、收藏、最近播放的专辑、歌单、搜索、播放队列和滚动歌词。点击底部曲名进入歌词页。同步歌词可以点选跳转。播放队列保存在当前网页中。
- 管理用 `/app/#/studio`。有管理权限时可以从试听页的「刮削整理」打开新标签页。后台的批量整理任务可在关闭页面后继续运行。
- For listening, open `/app/listen.html`. For library management, open `/app/#/studio`. These pages share the same account. Opening the editor in another tab keeps playback running.

## 能做什么

- 识别误读为西文的 UTF-8、GB18030 和 Big5 歌名，结合文件名校对。网页和安卓的常用 JSON 歌曲接口共用显示修复。原始标签不变。修正显示不会重建 Navidrome 的搜索索引，已有库的搜索结果仍取决于播放服务已收录的标签。

- 本地扫库，跨目录识别重复录音，优先无损容器、声道、码率、采样率和标签完整性。用去除 ID3 后的完整内容摘要比对重复 MP3，再比对 Chromaprint 指纹、时长。对同名同歌手、时长略有差异的候选，额外检查整首的四个区间。无法确定的版本独立保留。
- 识别文件名、简繁体及部分编码问题，结合歌手、歌名和时长复核。主目录、待整理、车载音乐可分别预览，也可全库执行。对于版本冲突、串烧、关键资料不明的条目，程序会跳过网络补全。
- 将 MP3、FLAC 的新标签、封面与歌词写入独立副本，复读验证后才发布。未改动的歌曲和合并的副本使用文件链接展示。软件不会删除输入目录的原件。播放端只显示优选录音。WAV、APE 和部分异常文件只读。
- 网页端含批量整理、取消、进度与检索。安卓客户端支持搜索、专辑、播放列表、后台播放和媒体通知，构建说明见 [Android](android/BUILD.md)。

## 可选的标签校正副本

如果原文件的标签已经损坏，可在管理员掌控的 `studio/imports/.tag-view/` 目录准备经过核对的 MP3 或 FLAC 副本。文件名为对应源版本的索引 ID 加小写扩展名。仅修改标签，音频必须相同。这个目录仅由管理员维护，服务校验路径、标识和时长，不能证明两份音频完全一致。

服务在刷新曲库时优先展示与当前版本对应的校正副本。以后刮削仍可正常运行，补全结果会保留已校正的标签。已有整理结果优先于旧原曲的校正文件。如要修正整理结果，需用当前整理文件的状态和原曲显示路径计算版本标识。移走校正副本后刷新曲库即可回退。默认不生成额外文件。

## Docker 部署

适用 Linux x86-64。需要 Docker Compose v2。音乐管理服务和 Navidrome 后端通过项目私有网络连接。只向宿主机发布网页端口。拉取命令如下。

```sh
docker pull ghcr.io/billconan2017/sunrain-music:0.3.4
```

私有包需先用有读取权限的 GitHub 账号在本机登录 ghcr.io。请勿把凭据写入配置、Git 或命令历史。也可以在仓库根目录使用 `docker compose build music` 从源码构建。

1. 获取仓库，复制 `.env.example` 为 `.env`。填写 PUID、PGID 和三个音乐目录的路径。未使用的输入可保留为空目录。切勿将播放数据或整理目录作为输入。默认只在本机监听；手机需要访问时，改成可信内网地址。跨网使用须配置 HTTPS。
2. 按下方命令建立工作目录。让配置中指定的用户可写 playback 与 studio 及其子目录，并且可读取三个输入目录。不要给原曲库递归改权限。使用自定义路径时请自行先建立它们。
3. 首次部署使用脚本在内部网络创建首位管理员；有账号的部署可直接运行 `docker compose up -d --no-build`。备份请同时保存 playback、studio 和 .env。

```sh
mkdir -p library/ready library/inbox library/car playback studio/view studio/tmp studio/imports studio/stage-v2
docker compose config -q
docker compose pull
sh first-admin.sh
```

网页默认入口为 http://127.0.0.1:4534/app/ 。点击「刮削整理」，先预览缺项，再选择「批量执行」。副本额外占用磁盘空间，成功的项目会在后续批次中跳过。音频指纹运算在本机执行，首次扫库期间需要等待。在线补全向第三方发送必要的曲名、歌手、专辑和时长等查询数据；不上传音频。外部目录缺失或受限时不保证所有资料都能补齐。默认不使用大模型或个人 API 密钥。

安卓安装包可按 [Android 说明](android/BUILD.md)单独构建。把已签名的客户端放到 `studio/Sunrain-Music-0.2.1.apk` 后可在服务器的 `/android` 下载。安装后输入服务器根地址，用网页账号登录。不要将私人服务器地址编入对外发布的客户端。

## 开源项目与改动

Sunrain 音乐改造自 [Navidrome v0.58.0](https://github.com/navidrome/navidrome/tree/9dbe0c183efce2eb040bade7c02a1bb7117972e2/ui) 网页端，保留独立的上游播放服务。新增日出声波视觉主题、批量整理界面、音频比对、资料补全后台和 Android 客户端。整理流程参考了 [Music Tag Web](https://github.com/xhongc/music-tag-web)，发行版标签读写直接使用 [Mutagen](https://github.com/quodlibet/mutagen)，不包含早期原型的 Music Tag Web 代码。音频指纹采用 [Chromaprint](https://acoustid.org/chromaprint)。

详情见 [第三方软件与来源声明](THIRD_PARTY_NOTICES.md) 和 [GPLv3](LICENSE)。本项目由独立贡献者维护，与上游项目、资料服务商均无隶属关系。仅用于有权管理的媒体。
