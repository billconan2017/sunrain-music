# Sunrain Music · 曲库审核与播放开发指南

这个分支从 `v0.3.5` 开始。目标是用自己的审核、整理和听歌界面维护家庭音乐库，复用现有播放接口和账号。新模块均与线上数据隔离。这里不包含个人曲库、歌词、账号、密钥或预设服务器。

## 如何看效果

下载本分支的源码并解压。浏览器直接打开下列文件即可，无需在群晖运行另一个项目。

- [听歌页面](prototypes/listen/index.html) 可以切换电脑、手机与车机布局。选择本人有权使用的本机音频，点击行即可试播。只在浏览器中使用临时文件地址。示例没有音频，也不上传文件。车机布局只演示交互，不代表 Android Auto 已接入。
- [审核工作台](prototypes/review/index.html) 使用虚构数据展示筛选、对照修改、退回和模拟重新识别。分数只用于演示。刷新后清空操作。
- [审核核心](service/review_core.py) 与 [歌词核验](service/lyric_review.py) 是可以单独调用和测试的 Python 模块。演示页暂未连接这些模块。现有正式服务也不会自动执行新逻辑。

## 修改位置

| 目标 | 从这里开始 | 注意事项 |
| --- | --- | --- |
| 听歌布局 | `prototypes/listen/` | 验证后接入 `upstream/navidrome/ui/public/listen*.js`。搜索、队列和进度与页面布局分开。 |
| 审核工作台 | `prototypes/review/` | 后续连接管理员接口。候选、人工输入与原始值分别保存。 |
| 扫描与识别 | `service/indexer.py`、`localtags.py`、`identify.py`、`enrichment.py` | 从原标签、本地文件、指纹和可信资料得到候选。保持写入器唯一。 |
| 审核与发布 | `service/review_core.py`、`library.py` | 先审再选优。批量、单曲、刷新和恢复任务共用一个发布入口。 |
| 署名与歌词 | `service/tagcore.py`、`lyric_review.py` | 曲名、歌手、专辑歌手与作曲分开处理。作品和发行信息需保留证据。 |
| 身份与权限 | `service/server.py`、`accounts.py` | 管理员由服务端确认。普通用户仅操作自己的资料和已发布曲目。 |
| 手机与车机 | `android/src/cn/sunrain/music/` | 共用播放器与媒体会话，另设简洁横屏布局。Android Auto 要单独实现媒体库浏览服务。 |

## 本地测试

使用 Python 3.12，以下两个测试模块只需要标准库。

```sh
cd service
python -B -m unittest -v test_review_core test_lyric_review
```

以下示例只在内存中运行。初筛结果不代表审核通过。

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

## 接入计划和验收

1. 为每份录音设置稳定曲目编号，另存音频修订号、标签修订号、录音版本、候选来源、操作者和审核原因。当前文件索引可能随标签写入而变化，不能将其直接当作永久编号。角色与审核状态来自可信数据库，禁止客户端自报审批结果。
2. 先用只读模式生成待审列表。乱码和空白字段进入复核，退回转人工补录。只有标签、文件或人工输入变化时才重新识别。缺专辑时允许已确认的曲名和歌手独立发布。无效的可选占位值可经确认清空。
3. 在独立样本库验证发布。按审核结果生成可播放清单，禁止直接把未审文件夹交给播放器。搜索、旧歌单、歌词、封面、串流和下载地址都要复验。撤审后普通用户不能通过已收藏的链接获取原件。
4. 通过服务端鉴权统一拦截管理页面及接口。网页只显示已确认的署名。录音室、演唱会、翻唱、混音分别管理。网页和 Android 共用同一份歌词时间轴。实测首播、拖动、切歌、锁屏、断网恢复和过期响应。
5. 在独立环境运行全量测试。核对写入前后的音频、权限、原标签备份和播放历史，验证回退。合并后再按版本发布，禁止让开发分支覆盖正式版镜像。

## 借鉴与许可

- [Meelo](https://github.com/Arthi-chaud/Meelo) 的歌曲版本与专辑发行关系。[MusicBrainz](https://musicbrainz.org/doc/Recording) 的录音、发行曲目和作品模型。
- [beets](https://github.com/beetbox/beets)、[beets-flask](https://github.com/metasauce/beets-flask) 与 [Picard](https://github.com/metabrainz/picard) 的候选预览和手工确认流程。
- [Feishin](https://github.com/jeffvli/feishin)、[Mizu](https://github.com/chaynik-kun/mizu) 与 [LDDC](https://github.com/chenmozhijin/LDDC) 的播放和歌词交互思路。[OpenSubsonic](https://opensubsonic.github.io/docs/responses/structuredlyrics/) 的结构化歌词规范。
- [Android 车载媒体服务](https://developer.android.com/training/cars/media/create-media-browser) 说明车机浏览与媒体会话的关系。

本分支新增原型和测试为独立实现，未引入以上参考项目的源码、在线内容或图像。已有上游代码的版权和许可继续适用。详见 [第三方声明](THIRD_PARTY_NOTICES.md) 和仓库许可证。
