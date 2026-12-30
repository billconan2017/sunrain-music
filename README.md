# Sunrain 音乐

> **曲库审核开发分支**　[开发指南和项目结构](LIBRARY_REVIEW.md) · [离线听歌布局](prototypes/listen/index.html) · [审核工作台演示](prototypes/review/index.html)
>
> 下载此分支后，在本地浏览器打开两个目录的 `index.html`。开发中的两个独立模块尚未连接正式曲库，下面的部署说明仍对应正式版。线上账号、曲库和授权信息不随演示分发。

个人音乐管理和播放系统。默认以只读方式接入已有音乐库，支持查找、去重、补齐封面和歌词。0.3.5 增加账号申请与审核，也可由管理员选择直接修改原文件。网页与 Android 端共用播放账号。

**简体中文 / English**　登录页和播放器顶栏可以切换界面语言。网页和安卓分别记住各自的选择。切换语言不会修改歌曲名、歌手、歌词或文件路径。

Self-hosted music player and library manager. Choose English on the login screen or in the player toolbar. The player shows the preferred version of each matched recording. Source folders are read-only by default. The tag editor saves verified copies to a separate folder unless you explicitly enable original file edits.

## 听歌与管理

- 听歌用 `/app/listen.html`。手机和电脑浏览器共用播放账号，支持发现音乐、收藏、最近播放的专辑、歌单、搜索、播放队列和滚动歌词。点击底部曲名进入歌词页。同步歌词可以点选跳转。播放队列保存在当前网页中。
- 管理用 `/app/#/studio`。有管理权限时可以从试听页的「刮削整理」打开新标签页。后台的批量整理任务可在关闭页面后继续运行。
- For listening, open `/app/listen.html`. For library management, open `/app/#/studio`. These pages share the same account. Opening the editor in another tab keeps playback running.

## 申请和管理账号

1. 初次部署时先按下方部署说明创建首位管理员。普通听众可在网页登录页点「申请账号」，或打开 `/app/listen.html#register`。只需提交用户名，长度为 3–32 个字符，以汉字、英文字母或数字开头，后面还可使用 `_`、`.` 和 `-`。
2. 管理员从播放器或后台菜单进入「账号审核」(`/app/accounts.html`)。确认申请人身份后，可拒绝申请，或设置 12–128 个字符的初始密码并批准。批准后创建普通用户。管理员须私下交付密码，系统不会自动发送通知。
3. 在审核页点「新建用户」可直接建号，点「管理用户」可查看和编辑已有账号。待审记录保存在 `studio/registrations.sqlite3`，只含申请编号、用户名和提交时间。审批或拒绝后移除相应申请。请将数据目录和备份保存在非公开位置。

Listeners can request an account by username at `/app/listen.html#register`. Administrators review requests at `/app/accounts.html`, set an initial password for approved listeners and share it privately. The same page links to user creation and management.

## 能做什么

- 识别误读为西文的 UTF-8、GB18030 和 Big5 歌名，结合文件名校对。网页和安卓的常用 JSON 歌曲接口共用显示修复。原始标签不变。修正显示不会重建 Navidrome 的搜索索引，已有库的搜索结果仍取决于播放服务已收录的标签。

- 本地扫库，跨目录识别重复录音，优先无损容器、声道、码率、采样率和标签完整性。用去除 ID3 后的完整内容摘要比对重复 MP3，再比对 Chromaprint 指纹、时长。对同名同歌手、时长略有差异的候选，额外检查整首的四个区间。无法确定的版本独立保留。
- 识别文件名、简繁体及部分编码问题，结合歌手、歌名和时长复核。主目录、待整理、车载音乐可分别预览，也可全库执行。对于版本冲突、串烧、关键资料不明的条目，程序会跳过网络补全。
- 默认将 MP3、FLAC 的新标签、封面与歌词写入独立副本，复读验证后才发布。未改动的歌曲和合并的副本使用文件链接展示。播放端只显示优选录音。WAV、APE 和部分异常文件只读。
- 网页端含批量整理、取消、进度与检索。安卓客户端支持搜索、专辑、播放列表、后台播放和媒体通知，构建说明见 [Android](android/BUILD.md)。

## 默认模式下的标签校正副本

如果原文件的标签已经损坏，可在管理员掌控的 `studio/imports/.tag-view/` 目录准备经过核对的 MP3 或 FLAC 副本。文件名为对应源版本的索引 ID 加小写扩展名。仅修改标签，音频必须相同。这个目录仅由管理员维护，服务校验路径、标识和时长，不能证明两份音频完全一致。

服务在刷新曲库时优先展示与当前版本对应的校正副本。以后刮削仍可正常运行，补全结果会保留已校正的标签。已有整理结果优先于旧原曲的校正文件。如要修正整理结果，需用当前整理文件的状态和原曲显示路径计算版本标识。移走校正副本后刷新曲库即可回退。默认不生成额外文件。

## Docker 部署

适用 Linux x86-64。需要 Docker Compose v2。音乐管理服务和 Navidrome 后端通过项目私有网络连接。只向宿主机发布网页端口。拉取命令如下。

```sh
docker pull ghcr.io/billconan2017/sunrain-music:0.3.5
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

网页默认入口为 http://127.0.0.1:4534/app/ 。点击「刮削整理」，先预览缺项，再选择「批量执行」。默认模式下，副本额外占用磁盘空间，成功的项目会在后续批次中跳过。音频指纹运算在本机执行，首次扫库期间需要等待。在线补全向第三方发送必要的曲名、歌手、专辑和时长等查询数据，不上传音频。外部目录缺失或受限时不保证所有资料都能补齐。默认不使用大模型或个人 API 密钥。

已有部署升级时，先等当前批次结束，备份配置、`playback` 和 `studio`。若 `.env` 已固定镜像版本，更新为 `SUNRAIN_VERSION=0.3.5`。保留现有目录映射和账号，执行 `docker compose pull music` 和 `docker compose up -d --no-build music`，再刷新已打开的网页。

## 可选模式：写回原文件

**此模式会修改现有 MP3 和 FLAC 文件。** 单曲保存与批量执行前均需确认。文件名和路径不变，取消任务或切回只读模式都不会撤销已完成的更改。首次使用前请备份原曲，并在小型测试目录验证。

1. 确认三个输入目录彼此独立，与 `studio`、`playback` 分开。旧的整理副本或校正副本不会自动合并到原曲。启用后，播放目录指向原曲，存在对应副本的曲目可能只能播放。请先核对并单独备份需要保留的整理结果。
2. 在 `.env` 设置 `SUNRAIN_INPLACE=true`。仅将 `compose.yaml` 中 `services.music.volumes` 下挂到 `/source/ready`、`/source/inbox` 和 `/source/car` 的三行从 `:ro` 改为 `:rw`。保留 `player` 的所有只读挂载及 `music` 的 `read_only: true`。确认运行用户有权在原曲目录创建并替换文件。
3. 执行 `docker compose config -q` 和 `docker compose up -d --no-build --force-recreate music`。刷新整理页，确认顶部已显示原文件修改提示。先点「仅预览」，检查范围和最大单曲大小。预览不会查询外部服务或写入歌曲。
4. 每次只处理一个待写入文件，源磁盘需预留最大单曲大小加 128 MB 的临时空间。程序在原目录生成临时文件，复核音频、标签和权限后替换原文件。没有变化、无法核验或存在硬链接的文件不会写回。已完成的歌曲可以再次编辑。

恢复默认模式时，等任务结束，将 `SUNRAIN_INPLACE` 设为 `false`，把上述三处改回 `:ro`，按步骤 3 重新创建 `music` 服务。

**Optional original file edits.** Back up the source library first. Set `SUNRAIN_INPLACE=true` in `.env` and change only the three `/source/` mounts under `services.music.volumes` to `:rw`. Keep the player’s source mounts read-only. Recreate the music service and refresh the editor. Preview before confirming edits. Allow the largest eligible file size plus 128 MB on the source drive. Canceling a batch does not roll back completed file replacements.

## Android 0.2.1

从独立的 [Android 0.2.1 发布页](https://github.com/billconan2017/sunrain-music/releases/tag/android-v0.2.1) 下载公开版 APK。公开版不预填服务器地址。安装后填写带协议和端口的服务器根地址，例如 `https://music.example.org`，用网页账号登录。需要申请账号时，请先打开网页登录页。

也可按 [Android 构建说明](android/BUILD.md)自行构建。服务器镜像不含 APK。如需提供站内下载，将公开版安装包放到 `studio/Sunrain-Music-0.2.1.apk`。任何人都可通过 `/android` 下载该文件。若缺少 0.2.1，服务会尝试提供目录中的 0.2.0。请勿放入预填私人地址的自用版本。

The standalone [Android 0.2.1 APK](https://github.com/billconan2017/sunrain-music/releases/tag/android-v0.2.1) has no preset server address. Enter your server’s root URL and sign in with your web account.

## 开源项目与改动

Sunrain 音乐改造自 [Navidrome v0.58.0](https://github.com/navidrome/navidrome/tree/9dbe0c183efce2eb040bade7c02a1bb7117972e2/ui) 网页端，保留独立的上游播放服务。新增日出声波视觉主题、批量整理界面、音频比对、资料补全后台和 Android 客户端。整理流程参考了 [Music Tag Web](https://github.com/xhongc/music-tag-web)，发行版标签读写直接使用 [Mutagen](https://github.com/quodlibet/mutagen)，不包含早期原型的 Music Tag Web 代码。音频指纹采用 [Chromaprint](https://acoustid.org/chromaprint)。

详情见 [第三方软件与来源声明](THIRD_PARTY_NOTICES.md) 和 [GPLv3](LICENSE)。本项目由独立贡献者维护，与上游项目、资料服务商均无隶属关系。仅用于有权管理的媒体。
