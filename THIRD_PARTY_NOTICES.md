# 曦宝music 第三方声明

本项目以 GNU General Public License v3 发布，见 [LICENSE](LICENSE)。软件依照该许可证提供，不附带担保。上游作者保留各自版权。

## 项目沿革

Sunrain Music（现名曦宝music）早期版本由贡献者在 2026 年 12 月 30 日修改了 [Navidrome v0.58.0 网页端](https://github.com/navidrome/navidrome/tree/9dbe0c183efce2eb040bade7c02a1bb7117972e2/ui)，涉及默认语言、登录页、播放器标题、个人设置、审核页面和整理路由。原作者为 Deluan 和 [Navidrome 贡献者](https://github.com/navidrome/navidrome/graphs/contributors)。保留[上游许可证](upstream/navidrome/LICENSE)。原版前端及其依赖声明可在本项目历史版本查阅。

本版以独立 Python 服务和网页播放器实现目录清点、标签识别、歌词校验和管理工作流。沿用早期审核逻辑和部分界面代码。设计参考 Navidrome 的 [目录扫描](https://github.com/navidrome/navidrome/blob/v0.58.0/scanner/phase_1_folders.go)、[失效曲目处理](https://github.com/navidrome/navidrome/blob/v0.58.0/scanner/phase_2_missing_tracks.go)、[歌词来源](https://github.com/navidrome/navidrome/blob/v0.58.0/core/lyrics.go) 和 [歌词时间轴](https://github.com/navidrome/navidrome/blob/v0.58.0/model/lyrics.go)。本版无需启动 Navidrome，也不内置它的 Go 服务。

标签整理的早期原型参考 xhongc 和贡献者的 [Music Tag Web](https://github.com/xhongc/music-tag-web/tree/186e7ff3e509d109d5b43d3fb1c1cf3942357d1e) 的工作流程。当前独立服务使用 Mutagen 读取音频标签。

## 依赖与图标

- [Mutagen](https://github.com/quodlibet/mutagen) 用于标签和音频信息读取，GPL-2.0-or-later。
- [Pillow](https://github.com/python-pillow/Pillow) 用于封面预览，HPND。
- [OpenCC 的 Python 实现](https://github.com/yichen0831/opencc-python) 使用 BYVoid 和 [OpenCC 贡献者](https://github.com/BYVoid/OpenCC) 的中文转换词典，Apache-2.0。
- [aiohttp](https://github.com/aio-libs/aiohttp) 用于提供网页服务，Apache-2.0。完整安装版本见 [requirements.lock](requirements.lock)，各依赖遵循分发包附带的许可证和版权声明。
- [Lucide](https://lucide.dev/) 及衍生自 [Feather](https://feathericons.com/) 的图标分别遵循 ISC 和 MIT 许可证。署名和许可证随 [icons.js](code/ui/icons.js) 保留。

## 外部服务

选配的联网功能会访问 [LRCLIB](https://lrclib.net/docs) 歌词接口、网易云音乐公开目录、[MusicBrainz](https://musicbrainz.org/doc/MusicBrainz_API) 和 [Cover Art Archive](https://musicbrainz.org/doc/Cover_Art_Archive/API)。本项目不附带曲库、歌词、封面、媒体文件或第三方账号。应用代码许可证不授予媒体内容再发布权。请遵守相应服务条款、来源许可和请求频率要求。

