# Sunrain 音乐 v0.4.2 · 曲库审核与发布

面向维护曲库的管理员。初次部署先按 [安装说明](README.md) 运行 `sh first-admin.sh`，在内部网络创建首位管理员。已有账号直接登录播放器。网页账号申请由管理员单独审批，申请获批者默认为普通用户。

## 到哪里操作

- 浏览器打开服务器根地址或 `/app/listen.html`，以管理员身份登录。在「管理」中选择「曲目审核」。审核、用户管理和整理都可以在播放页内操作，点「返回听歌」关闭面板。也可以从「刮削整理」上方的待审统计进入。
- 普通账号仅使用播放器，不能访问后台、试听待审曲目或提交审核。服务端逐次校验管理权限。若会话过期后返回播放器，请退出并重新登录管理员账号。
- [Android 0.3.1](https://github.com/billconan2017/sunrain-music/releases/tag/android-v0.3.1) 使用相同的播放账号。需要管理时在浏览器单独登录。公开版首次使用须填写服务器根地址。

## 哪些曲目需要审核

系统按文件路径记录最近一次扫描的版本，先检查标签，再对已通过审核的录音去重。首次发现的曲目符合下列条件时可自动通过，无需逐首点击。

- 曲名、歌手都有效。缺失、乱码、占位文字或无效内容会进入待审，例如以「未知歌手」代替歌手名。
- 专辑、专辑歌手和作曲可以为空，但存在明显乱码时需要修正。缺少封面或歌词不会单独阻止发布。
- 同一路径的文件或受管理副本在系统外发生版本变化时，即使新标签完整也须重新核对。系统完成核验的标签写入会同步保存新版本状态。

| 工作台状态 | 操作 | 播放端 |
| --- | --- | --- |
| 待审核 | 核对后确认入库，或填写原因退回 | 暂不发布 |
| 手工补录 | 手填并保存送审，返回待审核 | 暂不发布 |
| 已通过 | 可撤回并填写补录原因 | 去重后展示优选版本 |

整理页上方的待审核总数包含「待审核」和「手工补录」。工作台将这两类分开统计。已合并的重复版本不单独列出，原文件保留。

## 批量识别待审曲目

这个任务由管理员手动启动。它会修改原曲标签，**只在已开启[原文件写回](README.md)时提供**。默认只读模式仍可逐首审核。先备份原曲，等待扫描和其他整理任务结束。

1. 在「曲目审核」点「批量识别待审」。这里检查**全库待审曲目**，不受当前搜索或筛选影响。确认范围后点「确认原位写回」。此任务对应批量接口的 `pendingAuto: true`，与「刮削整理」中的常规批次分开。
2. **识别**　服务优先与本地已核对的录音比对指纹和时长，再结合已有署名、文件名及同目录命名规律判断。对有明确署名的长混音集保留整段的制作人信息。部分缺歌手的单曲可按曲名和时长查找唯一匹配。在线查询会发送必要的曲目信息，不上传音频。
3. **写回和发布**　任务只处理可写的 MP3 和 FLAC。乱码、已退回补录、已有手工草稿、署名冲突或证据不足的曲目会跳过。写入前再次核对文件及审核版本。通过核验的曲目才进入去重和发布流程。识别数包含被合并的重复录音，可能高于播放端新增歌曲数。
4. **补全**　对本批识别并选出的曲目尝试补齐缺少的专辑、署名、封面和歌词。已有封面和歌词会保留。外部资料缺失、版本不确定或服务不可用时，相关字段可能仍为空。播放页的「歌词不对」只隐藏指定版本，不能触发替换。
5. 在审核页查看当前阶段和进度。关闭页面后任务仍会继续。取消只停止后续处理，不能撤销已完成的写入。任务完成后刷新审核页，优先核对仍缺少曲名、歌手或有乱码的曲目。播放服务更新索引后才能看到新歌。

目录命名和时长匹配都可能误判。如果发现识别错误，在「已通过」中选中曲目，点「撤回并补录」，手工修正后重新确认。撤回只影响发布状态，恢复写入前的文件需使用自己的备份。

## 核对一首歌

1. 等扫描、声音比对和批量任务结束。按状态或问题筛选，也可搜索歌名、歌手、专辑和路径。手机上点曲目打开详情。
2. 核对文件名、时长、歌手和发行版本。试听最多读取文件开头 8 MiB，浏览器对格式的支持会影响播放。缺少封面时的插画不能作为版本依据。
3. 对照原值和候选值。点「查找候选」会使用当前曲名和歌手在线匹配，选择候选后只填入表格，保留已手改的字段。也可直接填写或点箭头采用原值。空白输入不会清除现有标签。
4. 确认无误后点「确认并入库」，再确认发布。默认模式将需要修改的标签写入整理副本。已存在的受管理副本可能被更新。启用原文件写回时会修改原文件。标签未变可直接确认。无法写入的格式如需改标签，应先在曲库外部处理并重新扫描。
5. 无法确定版本时点「退回补录」，写明原因。已发布曲目可用「撤回并补录」。转入手工补录后不提供自动匹配，点「保存并送审」仅保存草稿，仍需回到待审核确认。
6. 若提示记录或文件变化，请刷新后重新核对。审核结果保存在 `studio/catalog.sqlite3`。未提交的输入不要依赖刷新后恢复。

## 发布、撤回与整理

播放器只扫描 `studio/view` 中的展示目录。审核通过的录音才参加选优，也才可作为其他录音的封面或歌词来源。撤回时服务移除受管理的展示链接，保留原文件。播放服务更新索引前，搜索或旧歌单可能暂时保留旧标题。已经下载或缓冲的内容无法收回。

`/app/#/studio` 只处理已发布曲目，支持单曲标签编辑和批量补全。批量预览按所选目录统计，不受单曲搜索和筛选影响。操作前核对目标目录、可用空间和当前写入方式。开启写回前先备份原曲，具体见 [部署与升级说明](README.md)。

升级请保留 `playback` 和 `studio`，在 `music` 服务挂载 `./playback:/player-index:ro`，供只读核对旧链接。不要将原曲目录直接映射为播放器的 `/music`，否则曲目会绕过审核目录。

## 代码与测试

| 功能 | 入口 |
| --- | --- |
| 播放、曲目审核、账号审核 | `upstream/navidrome/ui/public/` 下的 `listen*`、`review.*`、`accounts.*` |
| 单曲及批量整理 | `upstream/navidrome/ui/src/studio/`、`service/batch.py` |
| 批量识别与资料核对 | `service/auto_batch.py`、`service/recognize.py`、`service/recognition_catalog.py`、`service/mix_identity.py` |
| 类型筛选和歌词核对、反馈 | `service/song_browser.py` |
| 权限和请求处理 | `service/server.py`、`service/admin_review.py`、`service/accounts.py` |
| 标签初筛、版本状态和发布 | `service/review_core.py`、`service/review_store.py`、`service/library.py` |
| Android 播放和车载使用 | [Android 操作及构建说明](android/BUILD.md) |

仓库中的[离线播放布局](prototypes/listen/index.html)和[模拟审核页](prototypes/review/index.html)仅用于本地演示。它们不会提交正式审核或改变实际曲库。

### 独立规则测试

使用 Python 3.12，以下两个测试模块只需要标准库。

```sh
cd service
python -B -m unittest -v test_review_core test_lyric_review
```

下例只演示内存中的独立规则。正式服务的自动初筛和状态流转以 `review_store.py` 和 `library.py` 为准。

```python
from review_core import Review, publication, screen

tags = {"title": "示例曲", "artist": ""}
assert "artist" in screen(tags)
entry = Review("example", "audio-v1", tags)
entry = entry.suggest("audio-v1", {"artist": "候选甲"})
rows = [{"id": "example", "audio_version": "audio-v1"}]
assert not publication(rows, {"example": entry})
entry = entry.reject("audio-v1").edit("audio-v1", {"artist": "已核实歌手"})
entry = entry.approve("audio-v1", confirmed_recording_id="example-studio")
assert publication(rows, {"example": entry}) == (entry,)
```

`publication` 只筛选要展示的记录。它不会删除重复文件。只有明确相同的录音编号才会分组，质量排序以编码类型、声道、码率、采样率及附加资料为启发式依据。相同歌名、相近时长或相似指纹不能单独证明是同一录音。

`review_lyrics` 接收已经取得授权的文本与相应录音编号、版本及毫秒时长。异步切歌时还须提供本次及当前请求编号。匹配不上的结果没有可展示的行。对 `synced` 使用已经应用过偏移的 `start_ms`，不要二次减去 offset。对 `plain` 展示静态文本。纯音乐由可靠资料或人工标记。时间轴通过只表示结构可用，还需确认内容与具体录音对应。

## 借鉴与许可

- [Meelo](https://github.com/Arthi-chaud/Meelo) 的歌曲版本与专辑发行关系。[MusicBrainz](https://musicbrainz.org/doc/Recording) 的录音、发行曲目和作品模型。
- [beets](https://github.com/beetbox/beets)、[beets-flask](https://github.com/metasauce/beets-flask) 与 [Picard](https://github.com/metabrainz/picard) 的候选预览和手工确认流程。
- [Feishin](https://github.com/jeffvli/feishin)、[Mizu](https://github.com/chaynik-kun/mizu) 与 [LDDC](https://github.com/chenmozhijin/LDDC) 的播放和歌词交互思路。[OpenSubsonic](https://opensubsonic.github.io/docs/responses/structuredlyrics/) 的结构化歌词规范。
- [Android 车载媒体服务](https://developer.android.com/training/cars/media/create-media-browser) 说明车机浏览与媒体会话的关系。

项目中的原型和测试为独立实现，未引入以上参考项目的源码、在线内容或图像。已有上游代码的版权和许可继续适用。详见 [第三方声明](THIRD_PARTY_NOTICES.md) 和仓库许可证。
