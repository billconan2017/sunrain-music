# Sunrain 音乐 Android 0.2.1

包名 `cn.sunrain.music`，内部版本号 4，支持 Android 8.0 及以上手机。应用使用原生 Java 界面。日出声波图标位于 `res/drawable/logo.xml`，配色、登录页插画和缺省封面位于 `src/cn/sunrain/music/Skin.java`。

## 切换语言 / Language

首次打开默认使用简体中文。登录页点「English」，曲库或播放页点顶部的「EN」。切回时点「简体中文」或「中文」。曲库右上角的更多菜单也提供语言选项。偏好保存在本机，退出账号后仍会保留。切换不会重启播放服务，也不翻译歌名、歌手、专辑名和歌词。桌面应用名称及系统自行绘制的媒体控件会受 Android 语言设置影响。浏览器中的整理页独立设置语言。

The app starts in Simplified Chinese. Choose **English** on the sign-in screen or **EN** in the library or player. Choose **简体中文** or **中文** to switch back. This preference stays on your device after you sign out. Your music metadata and lyrics remain in their original language.

## 使用

1. 打开应用，在「音乐服务器」中填写带协议和端口的服务器根地址。用网页端的账号和密码登录。建议使用 HTTPS。HTTP 会明文传输密码和播放凭据，仅适用于可信内网。
2. 选择歌曲、专辑、收藏或随机页。歌曲与专辑每页显示 60 项，点列表底部的「加载更多」翻页。播放队列取选曲时已加载的列表。点播放器上方的「播放队列」可查看或切换歌曲。
3. 点封面显示服务器已有的歌词，点「封面」切回。支持顺序播放、单曲循环、前后首、暂停、原音频进度拖动和后台媒体通知。原音频准备失败时请求同一服务器转成 MP3，兼容模式不支持拖动。点右上角停止键结束后台播放。
4. 点「整理」在浏览器打开 `/app/#/studio`，浏览器需要独立登录管理员账号。右上角菜单可以刷新、退出或更换服务器。

## 登录与隐私

应用通过 `POST /auth/login` 获取登录信息，再调用服务器的 Subsonic 接口。应用不保存密码。勾选「保持登录」后，应用使用 Android Keystore 密钥加密保存服务器地址、用户名和播放凭据，退出登录后清除。不勾选时仅在当前会话内使用。锁屏媒体信息的显示受系统隐私设置控制。

应用不请求读取手机文件、录音或定位的权限。它使用网络、后台媒体播放及防止播放时休眠所需的权限。无第三方统计和外部音源。

## 构建

准备 PowerShell 7.4 及以上版本、JDK 17、Android SDK Platform 36 和 Build Tools 35.0.0。设置 `JAVA_HOME`、`ANDROID_HOME` 及 `SUNRAIN_ANDROID_SIGNING`，后者指向源码目录外的私有签名目录。也可以用 `-Jdk`、`-Sdk` 和 `-Signing` 指定这些路径。

在本目录运行以下命令。首次创建自己的签名时才加 `-NewSigningKey`，并使用空的私有目录。更新已有应用请始终沿用原签名，并提高 `AndroidManifest.xml` 的 `versionCode`。

```powershell
# 使用现有签名编译公开版，首次安装不预填服务器。
./build.ps1

# 可选的自用版，会将指定地址写入 APK。
./build.ps1 -DefaultServer 'https://music.example.org'
```

| 文件 | 用途 |
| --- | --- |
| `build/Sunrain-Music-0.2.1.apk` | 公开版，未内置服务器地址 |
| `build/Sunrain-Music-0.2.1-local.apk` | 自用版，内置编译时指定的地址，请勿公开 |

签名目录中包含密码文件与私钥，应安全备份并限制访问。源码归档时排除整个 `build/` 目录，其中可能含有自用版地址、中间代码和历史 APK。发布前核对包名、签名和 SHA-256。

## 检查

构建脚本会检查 DEX 类、默认地址、APK 文件清单、文件对齐和签名。另可设置 `GSON_JAR` 或用 `-Gson` 指向本机的 Gson 2.10 JAR，运行 `./check.ps1`。本地模拟检查覆盖登录、地址与参数编码、搜索、分页、曲库读取、音频地址、歌词和失败处理，不发出网络请求。另会核对中英文字段、数字单复数、格式参数和语言切换按钮。测试代码与 Gson 不进入 APK。

真机验收应另行覆盖安装、升级、登录、中英文来回切换、重启后语言偏好、通知操作、列表翻页、横竖屏显示、队列切换、播放与拖动、锁屏控制、耳机断开、退出登录和整理入口。
