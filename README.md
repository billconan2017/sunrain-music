# 曦宝music · Xibao Music

自托管音乐库，网页与 Android 共用播放账号。首页按歌名列出歌曲，支持按音乐类型筛选。点歌即播放并打开歌词页。管理员可在[曲目审核工作台](LIBRARY_REVIEW.md)批量识别待审曲目。系统先检查标签，再对通过审核的录音去重、发布。默认只读接入原曲库，标签修改保存到独立副本。管理员也可启用原文件写回。

**简体中文 / English**　登录页和播放器顶栏可以切换界面语言。网页和安卓分别记住各自的选择。切换语言不会修改歌曲名、歌手、歌词或文件路径。

Xibao Music is a self-hosted music player and library manager. Choose English on the login screen or in the player toolbar. The player shows the preferred version of each matched recording. Source folders are read-only by default. The tag editor saves verified copies to a separate folder unless you explicitly enable original file edits.

## 在启动播放器之前检查源目录

把音乐和视频分别放在源目录下的 `音频` 和 `视频` 内。下载暂存、历史文件和待核对资料都放在这两棵目录之外。运行 `python tools/source_inventory.py "/path/to/library"` 可独立检查音视频混放、空文件与硬链接。工具只读取文件信息，不启动应用。详见[源目录与 Navidrome 接入](docs/source-library.md)。

## 听歌与管理

打开服务器根地址进入 `/app/listen.html`，登录后从「全部歌曲」开始听歌。

- **选歌**　首页的黑胶唱片和「随心听」从自己的曲库挑选单曲。点击即可播放。「最近播放」按账号在当前浏览器记住最近 40 首歌的编号，换设备不会同步这份历史。
- **找歌**　选「类型」后可继续搜索、排序或翻页。分类参考已有标签、版本标记、专辑和目录名。分类可能有误，线索不足的曲目留在「未分类」。分类只用于浏览，不移动文件。专辑作为曲目信息展示。
- **读歌词**　转屏、缩放后自动回到当前行。手动翻看歌词时暂停跟随，点「回到当前歌词」即可继续。没有可用歌词时显示封面及可选的后续歌曲。切歌时清空旧歌词，迟到的请求不会覆盖新歌的内容。
- **播放**　点歌曲打开全屏播放页，查看歌手、专辑、版本、作曲和歌词。收起后点底部曲名可重新打开。播放队列只保留在当前页面。
- **校时**　点同步歌词可跳到对应位置。歌词整体过快或过慢时，每次可前后调整 0.5 秒，最多 30 秒。点偏移数值归零。网页按歌曲保存在当前浏览器中，不修改原文件。纯文本歌词不自动滚动。
- **处理错配**　服务器核对歌词中已有的歌名、歌手及同步时间轴。缺少署名的歌词仍可能错配。点「歌词不对」并确认后，当前版本的歌词将被隐藏，原文件保留。普通账号只影响本人，**管理员会影响全库听众**。此操作不会自动下载替代版本。

管理员在播放器中打开「管理」，以下页面在同一标签页内显示。音乐继续播放，点「返回听歌」即可回到原队列。普通账号没有管理菜单，直接打开管理页会返回播放器。管理页面和操作接口均由服务端核验权限。

| 入口 | 路径 | 用途 |
| --- | --- | --- |
| 曲目审核 | `/app/review.html` | 对比原标签和候选、试听、重新匹配、确认入库或退回手工补录 |
| 刮削整理 | `/app/#/studio` | 编辑已发布曲目、预览和执行批量整理。关闭页面后后台任务仍会继续 |
| 账号审核 | `/app/accounts.html` | 批准或拒绝申请，进入用户管理 |

首次扫描时，曲名和歌手有效、关键署名无乱码的曲目可自动通过。已记录的文件发生外部版本变化后需重新审核。「刮削整理」只处理已发布曲目。启用原文件写回后，可在「曲目审核」单独启动「批量识别待审」。任务跳过乱码、手工补录和已保存的补录草稿。详见[审核规则与操作](LIBRARY_REVIEW.md)。

### 自动补歌词

管理员在「管理 → 刮削整理 → 全库批量整理」中选择「自动补歌词」和「仅处理缺项」。如果只想补歌词，可以关闭标签和封面。预览不会下载或写入歌词。批量任务运行时可以查看本轮设置和已补数量，任务结束后才可更改下一轮设置。

「曲目审核 → 批量识别待审」先核对录音和署名，再仅为本次识别通过的歌曲补齐缺失信息。匹配不确定、已有歌词或管理员标记为错配的版本不会被强行覆盖。也可以把同名的 `.lrc` 文件放在歌曲旁边。原位写入完成后服务会通知播放器刷新展示目录，播放器扫描结束后重新打开歌曲即可查看。只有带时间轴的歌词才会自动滚动。

Sign in at `/app/listen.html`. Filter songs by genre and select a song to open the lyrics view. Timing corrections are stored per song in your browser. Reporting incorrect lyrics hides that revision for your account, or for everyone if you are an administrator. Admin tools open inside the player tab. Automatic review requires original file edits and a separate confirmation.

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

[源码仓库](https://github.com/billconan2017/xibao-music)已更名。已发布的服务器镜像 v0.4.5 和 Android 0.3.2 安装包仍使用旧名称。下方的拉取地址、文件名、配置变量及 Android 包名均沿用原值，方便原有部署继续使用。要使用更名后的界面，请从当前源码构建。

适用 Linux x86-64。需要 Docker Compose v2。音乐管理服务和 Navidrome 后端通过项目私有网络连接。只向宿主机发布网页端口。拉取命令如下。

```sh
docker pull ghcr.io/billconan2017/sunrain-music:0.4.5
```

私有包需先用有读取权限的 GitHub 账号在本机登录 ghcr.io。请勿把凭据写入配置、Git 或命令历史。也可以在仓库根目录使用 `docker compose build music` 从源码构建。

1. 获取仓库，复制 `.env.example` 为 `.env`。填写 PUID、PGID 和三个音乐目录的路径。未使用的输入可保留为空目录。切勿将播放数据或整理目录作为输入。默认只在本机监听；手机需要访问时，改成可信内网地址。跨网使用须配置 HTTPS。
2. 按下方命令建立工作目录。让配置中指定的用户可写 playback 与 studio 及其子目录，并且可读取三个输入目录。不要给原曲库递归改权限。使用自定义路径时请自行先建立它们。
3. 仅在空白安装时执行下方的 `sh first-admin.sh`。脚本启动内部播放器，提示输入首位管理员账号并两次输入密码，建号后再启动网页服务。公开网页不提供首位管理员注册。已有账号请按下方升级步骤操作。

```sh
mkdir -p library/ready library/inbox library/car playback studio/view studio/tmp studio/imports studio/stage-v2
docker compose config -q
docker compose pull
sh first-admin.sh
```

登录 [本机播放器](http://127.0.0.1:4534/)，等待首次扫描和本地指纹比对结束。进入「曲目审核」处理问题曲目，再到「刮削整理」预览缺项，按需选择「批量执行」。副本会额外占用磁盘空间，已导入的项目在后续副本批次中跳过。在线匹配或补全会向第三方发送必要的曲名、歌手、专辑或时长等查询数据，不上传音频。外部服务可能没有匹配结果。

## 已有部署升级到 v0.4.5

1. 等待当前批次结束，备份 `.env`、`compose.yaml`、`playback` 和 `studio`。保留已有账号和审核数据，无需再次建管理员。
2. 对照 v0.4.5 的 `compose.yaml` 合并配置，保留现有输入目录、用户权限及写回设置。确认 `services.music.volumes` 中有一条 `./playback:/player-index:ro`，用于核对旧链接、分类和歌词。若自定义了播放数据目录，左侧路径应与 `player` 挂到 `/data` 的目录相同。不要将此挂载改成可写。
3. 在 `.env` 中设置 `SUNRAIN_VERSION=0.4.5`，然后在项目目录执行以下命令。

```sh
docker compose config -q
docker compose pull music
docker compose stop music
docker compose up -d --no-build music
```

4. 刷新已打开的页面，等待扫描完成。部分旧曲目可能因标签异常转入待审。核对「曲目审核」中的待审数量，再检查播放列表。播放端的搜索、收藏和歌单需要等待播放服务更新索引。

## 可选模式：写回原文件

**此模式会修改现有 MP3 和 FLAC 文件。** 审核确认时改动的标签、单曲保存与批量执行均会写回原文件。文件名和路径不变，取消任务或切回只读模式都不会撤销已完成的更改。首次使用前请备份原曲，并在小型测试目录验证。

1. 确认三个输入目录彼此独立，与 `studio`、`playback` 分开。旧的整理副本或校正副本不会自动合并到原曲。启用后，播放目录指向原曲，存在对应副本的曲目可能只能播放。请先核对并单独备份需要保留的整理结果。
2. 在 `.env` 设置 `SUNRAIN_INPLACE=true`。仅将 `compose.yaml` 中 `services.music.volumes` 下挂到 `/source/ready`、`/source/inbox` 和 `/source/car` 的三行从 `:ro` 改为 `:rw`。保留 `player` 的所有只读挂载及 `music` 的 `read_only: true`。确认运行用户有权在原曲目录创建并替换文件。
3. 执行 `docker compose config -q` 和 `docker compose up -d --no-build --force-recreate music`。刷新整理页，确认顶部已显示原文件修改提示。先点「仅预览」，检查范围和最大单曲大小。预览不会查询外部服务或写入歌曲。
4. 每次只处理一个待写入文件，源磁盘需预留最大单曲大小加 128 MB 的临时空间。程序在原目录生成临时文件，复核音频、标签和权限后替换原文件。没有变化、无法核验或存在硬链接的文件不会写回。已完成的歌曲可以再次编辑。

恢复默认模式时，等任务结束，将 `SUNRAIN_INPLACE` 设为 `false`，把上述三处改回 `:ro`，按步骤 3 重新创建 `music` 服务。

**Optional original file edits.** Back up the source library first. Set `SUNRAIN_INPLACE=true` in `.env` and change only the three `/source/` mounts under `services.music.volumes` to `:rw`. Keep the player’s source mounts read-only. Recreate the music service and refresh the editor. Preview before confirming edits. Allow the largest eligible file size plus 128 MB on the source drive. Canceling a batch does not roll back completed file replacements.

## 播放器的设计参考

网页端参考了 [Feishin](https://github.com/jeffvli/feishin) 的播放队列和同步歌词、[Apple Music Like Lyrics](https://github.com/amll-dev/applemusic-like-lyrics) 的歌词阅读体验。Android 端参考了 [Gramophone](https://github.com/FoedusProgramme/Gramophone) 的封面取色和 [Metrolist](https://github.com/MetrolistGroup/Metrolist/blob/main/docs/rendering.md) 的播放界面设计。这些交互在本项目中独立实现。实际使用的第三方组件见 [第三方说明](THIRD_PARTY_NOTICES.md)。

## Android 0.3.2

从独立的 [Android 0.3.2 发布页](https://github.com/billconan2017/xibao-music/releases/tag/android-v0.3.2) 下载公开版 APK。支持 Android 8.0 及以上，公开版不预填服务器地址。填写带协议和端口的服务器根地址，例如 `https://music.example.org`，用网页账号登录。需要新账号时先在网页申请。

从搜索框左侧选择音乐类型。手机点歌默认打开全屏播放页，有同步歌词时可点行跳转，缺歌词时显示封面。宽屏布局将封面与歌词或队列并排显示。点歌名可查看署名。安卓歌词校时仅对当前播放生效，切歌后归零。若旧会话缺少类型或反馈入口，请重新登录。Android Auto 浏览默认关闭，可在更多菜单中单独授权，尚未通过实车或车载模拟器验收。管理操作需用浏览器独立登录。详见 [Android 使用和构建说明](android/BUILD.md)。

服务器镜像不含 APK。如需提供站内下载，将公开版安装包放到 `studio/Sunrain-Music-0.3.2.apk`。任何人都可通过 `/android` 下载。若缺少 0.3.2，服务依次尝试同目录中的 0.3.1、0.3.0、0.2.1、0.2.0 安装包。请勿放入预填私人地址的自用版。

The standalone [Android 0.3.2 APK](https://github.com/billconan2017/xibao-music/releases/tag/android-v0.3.2) has no preset server address. Enter your server’s root URL and sign in with your web account.

## 开源项目与改动

曦宝music改造自 [Navidrome v0.58.0](https://github.com/navidrome/navidrome/tree/9dbe0c183efce2eb040bade7c02a1bb7117972e2/ui) 网页端，保留独立的上游播放服务。新增日出声波视觉主题、批量整理界面、音频比对、资料补全后台和 Android 客户端。整理流程参考了 [Music Tag Web](https://github.com/xhongc/music-tag-web)，发行版标签读写直接使用 [Mutagen](https://github.com/quodlibet/mutagen)，不包含早期原型的 Music Tag Web 代码。音频指纹采用 [Chromaprint](https://acoustid.org/chromaprint)。

详情见 [第三方软件与来源声明](THIRD_PARTY_NOTICES.md) 和 [GPLv3](LICENSE)。本项目由独立贡献者维护，与上游项目、资料服务商均无隶属关系。仅用于有权管理的媒体。
