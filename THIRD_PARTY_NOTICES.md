# Sunrain Music 第三方软件与来源声明

Sunrain Music 由独立贡献者维护。感谢以下项目的作者和贡献者。各组件的版权归相应权利人所有，项目名称、商标和图标用于标识来源，不代表上游认可或支持本项目。

## Navidrome 与网页播放器

**修改声明 · 2026 年 12 月 30 日**　Sunrain Music 贡献者修改了 [Navidrome v0.58.0](https://github.com/navidrome/navidrome/releases/tag/v0.58.0) 的网页前端。上游为 Deluan 及 [Navidrome 贡献者](https://github.com/navidrome/navidrome/graphs/contributors)，基线为提交 [`9dbe0c183efce2eb040bade7c02a1bb7117972e2`](https://github.com/navidrome/navidrome/tree/9dbe0c183efce2eb040bade7c02a1bb7117972e2/ui)。修改版前端按 **GNU General Public License 第 3 版** 发布，保留[上游许可证全文](upstream/navidrome/LICENSE)。软件按该许可证第 15 至 17 条所述条件提供，无担保。

| 位置 | Sunrain Music 所做的改动 |
| --- | --- |
| [网页源码](upstream/navidrome/ui/src/) | 调整默认语言、登录页、播放器标题和个人设置标题，增加管理员菜单和整理路由 |
| [整理页面](upstream/navidrome/ui/src/studio/) | 增加曲库筛选、单曲标签编辑、候选查询、批量预览和任务管理 |
| [入口模板](upstream/navidrome/ui/index.html) 与 [Vite 配置](upstream/navidrome/ui/vite.config.js) | 调整页面和渐进式网页应用的名称、描述及构建配置 |
| [Workbox 准备脚本](prepare-ui.mjs) | 用 Node.js 将构建所需的 Workbox 文件复制到网页静态资源目录 |

播放后端由独立的 [Navidrome 容器](https://hub.docker.com/r/deluan/navidrome) 提供。部署配置引用上游镜像，Go 服务端的[对应源码](https://github.com/navidrome/navidrome/tree/9dbe0c183efce2eb040bade7c02a1bb7117972e2)及其依赖声明由上游维护。

## 标签与本地音频处理

本项目的整理工作流程参考了 xhongc 和贡献者维护的 [Music Tag Web](https://github.com/xhongc/music-tag-web/tree/dev_1.0)。早期原型曾使用该项目 `dev_1.0` 分支提交 `186e7ff3e509d109d5b43d3fb1c1cf3942357d1e` 的标签模块。公开发行版由 [Sunrain Music 标签服务](service/tagcore.py) 直接调用 Mutagen，通过[独立查询模块](service/enrichment.py)匹配候选，不分发 Music Tag Web 的代码、资源或容器。此处的项目致谢不授予对其内容的额外使用权。

| 组件 | 用途与许可 |
| --- | --- |
| [Mutagen 1.47.0](https://pypi.org/project/mutagen/1.47.0/) | 音频元数据读写。Mutagen 贡献者，GPL-2.0-or-later |
| [opencc-python-reimplemented 0.1.7](https://pypi.org/project/opencc-python-reimplemented/0.1.7/) | 中文繁简匹配。[yichen0831 的 Python 实现](https://github.com/yichen0831/opencc-python)使用 BYVoid 和 [OpenCC 贡献者](https://github.com/BYVoid/OpenCC)的词典，Apache-2.0 |
| [Pillow 13.0.0](https://pypi.org/project/Pillow/13.0.0/) | 封面图像解码、缩放与重编码。Pillow 及 PIL 贡献者，MIT-CMU。随包图像库保留各自许可 |
| [aiohttp 3.14.5](https://pypi.org/project/aiohttp/3.14.5/) | HTTP 服务与代理。aiohttp 贡献者，Apache-2.0 AND MIT |
| [Chromaprint](https://github.com/acoustid/chromaprint) | 本地音频指纹。通过子进程调用 Debian 的 [libchromaprint-tools](https://packages.debian.org/bookworm/libchromaprint-tools) 所提供的 `fpcalc`。Lukáš Lalinský 及贡献者的 [1.5.1 版许可说明](https://github.com/acoustid/chromaprint/blob/v1.5.1/LICENSE.md) 将项目自身代码列为 MIT，包含 FFmpeg 代码的整体按 LGPL 2.1 处理。Debian 的构建、补丁和动态库分别适用各包的版权与许可说明 |

Python 包及其依赖版本见 [requirements.lock](requirements.lock)。具体版权声明见安装包的 `.dist-info` 目录。Debian 软件包的版权与许可分别保存在镜像的 `/usr/share/doc/<包名>/copyright` 和 `/usr/share/common-licenses/`。

## 前端依赖与图标

完整的前端依赖关系及版本见 [package-lock.json](upstream/navidrome/ui/package-lock.json)。网页构建会使用 React、React Admin、Material UI、Navidrome Music Player 和 Workbox 等软件。依赖包自带的许可、署名和 NOTICE 文件分别适用于各自的内容。

图标通过 [React Icons 5.5.0](https://github.com/react-icons/react-icons/tree/v5.5.0) 或 Material UI 引用。图标经转换为 React 组件后在界面中按需缩放、着色。下表列出图稿来源和对应许可。

| 图标或图标集 | 作者及来源 | 许可 |
| --- | --- | --- |
| Magnifying glass | [Lorc，Game-icons.net](https://game-icons.net/1x1/lorc/magnifying-glass.html) | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| Circle Play | [Fonticons, Inc.，Font Awesome Free 6](https://fontawesome.com/license/free) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Last.fm | [IcoMoon Free](https://github.com/Keyamoon/IcoMoon-Free) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Sync | [Microsoft，VS Code Codicons](https://github.com/microsoft/vscode-codicons) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Material Design Icons、Remix Icon 4.2.0、Grommet Icons | [Google](https://github.com/google/material-design-icons)、[Remix Design](https://github.com/Remix-Design/RemixIcon/tree/v4.2.0)、[Grommet](https://github.com/grommet/grommet-icons) | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| Ionicons 4、Feather、Boxicons、Bootstrap Icons | [Ionic](https://ionicons.com/)、[Cole Bemis](https://feathericons.com/)、[Aniket Suvarna](https://github.com/atisawd/boxicons)、[Bootstrap 作者](https://github.com/twbs/icons) | MIT，见下文 |

### MIT 许可与主要署名

以下声明适用于相应的 MIT 许可部分。各发行包如附有其他版权声明，请一并保留。

- React / React DOM — Copyright (c) Facebook, Inc. and its affiliates.
- React Admin / `ra-*` — Copyright (c) 2016-present, Francois Zaninotto, Marmelab.
- Material UI — Copyright (c) 2014 Call-Em-All.
- [Navidrome Music Player](https://github.com/navidrome/react-music-player) 4.25.1 — Copyright (c) 2017-2021 Jinke.Li.
- [Workbox](https://github.com/GoogleChrome/workbox) 7.3.0 — Copyright 2018 Google LLC.
- React Icons — Copyright 2018 kamijin_fanta.
- Ionicons — Copyright (c) 2015-present Ionic.
- Feather — Copyright (c) 2013-2023 Cole Bemis.
- Boxicons — Copyright (c) 2015-2021 Aniket Suvarna.
- Bootstrap Icons — Copyright (c) 2019-2024 The Bootstrap Authors.
- Popper.js — Copyright 2016 Federico Zivolo.
- is-mobile — Copyright (c) 2013 Julian Gruber.
- Chromaprint — Copyright (C) 2010-2016 Lukas Lalinsky.

> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

## 获取对应源码

在 [Sunrain Music 源码仓库](https://github.com/billconan2017/sunrain-music) 选择与镜像版本匹配的标签或提交，即可取得修改后的前端、后台、依赖锁文件及构建脚本。镜像中的前端源码和依赖许可可供离线查阅。Debian 组件可用 [debian-source.sh](scripts/debian-source.sh) 按镜像内的软件包版本获取对应源码，包括 [Chromaprint 源码包](https://packages.debian.org/source/bookworm/chromaprint) 与相关依赖。

## 外部数据服务

元数据查询使用 [MusicBrainz](https://musicbrainz.org/doc/MusicBrainz_API) 和 [iTunes Search](https://performance-partners.apple.com/search-api)。封面查询使用 [Cover Art Archive](https://musicbrainz.org/doc/Cover_Art_Archive/API) 和 [TheAudioDB](https://www.theaudiodb.com/free_music_api)。文字歌词查询使用 [LRCLIB](https://lrclib.net/docs)。这些服务各有使用条件和请求限制。软件许可证不授予对歌曲、封面、歌词或第三方数据库内容的使用或再分发权。请仅处理有权使用的媒体和资料。
