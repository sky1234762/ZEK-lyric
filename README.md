<div align="center">

<h1>ZEK lyric</h1>

<a href="https://archlinux.org"><img height="22" src="https://ziadoua.github.io/m3-Markdown-Badges/badges/Arch/arch2.svg" alt="Arch Linux" /></a>
  &nbsp;
  <a href="LICENSE"><img height="22" src="https://ziadoua.github.io/m3-Markdown-Badges/badges/LicenceGPLv3/licencegplv33.svg" alt="GPL-3.0" /></a>
</p>

<p><strong>让桌面歌词成为你的小组件</strong><br />
<sub>designed by Zer05ky-ZEK</sub></p>

![review](preview/lyric-preview1.png)

</div>

## 安装
所有依赖：

```sh
sudo pacman -S --needed python python-gobject python-cairo pango
```

解压后跑脚本：

```sh
./install.sh --check       # 检查
./install.sh               # 安装
./install.sh --enable      # 安装后直接启用
```

- 如何启用？
![settings](preview/lyric-preview2.png)
打开设置，找到桌面歌词后启用，在桌面使用组件编辑器添加一个放在你喜欢的位置

## 实现方法

- 监听 MPRIS 会话 D-Bus获取当前播放歌曲
- 找到歌曲后搜索本地 LRC → LRCLIB → 网易云（后续可能还会添加其他平台歌词搜索）
- 平滑换行、缩放与透明度变化（扫色动画还在开发中）
- 自定义单色或双色渐变
- 原文字号 20–96，译词字号 12–64，中文译词独立开关。
- 面板圆角、背景开关、可开启cava音频计背景。
- 可选未播放/暂停时自动隐藏，恢复播放自动显示；默认关闭自动隐藏，而且不影响取词

## 歌词和译词

自动本地查询 `~/Music/Lyrics/歌手 - 曲名.lrc`，其次 `~/Music/Lyrics/曲名.lrc`；本地译词可放在对应的 `.zh.lrc` 文件中。

LRCLIB 精确匹配失败后尝试结构化和自由关键词搜索，无同步歌词或服务失败时尝试网易云。先校验歌名、歌手、时长，再按歌曲 ID 获取 LRC。LRCLIB 已命中或明确标记纯音乐时不请求网易云。关闭在线选项同时停用两个来源。

联网会向 LRCLIB 发送曲名、歌手、专辑和时长；网易云后备搜索发送曲名和歌手。无需读取 SPlayer 账号、私有缓存或开启其外部 API。

译词来自网易云 `tlyric` 或本地 `.zh.lrc`，与原文独立保存、按时间戳匹配（300ms 容差）。没有译词不自动生成。LRCLIB 命中的原文没有独立译词时只显示原文；单个 LRC 内混写的双语文本无法可靠拆分。

解析支持普通/多时间戳 LRC、offset、同时间戳合并，以及去掉增强 LRC 词级时间标记后显示完整句子。歌词使用有数量上限的内存缓存，重启后台后重新读取（如果有切歌或重启后无法匹配的问题务必告诉我

## 运行架构

| 文件 | 职责 |
| --- | --- |
| `backend.py` | MPRIS 监听、播放锚点、逐曲加载、候选筛选和有界缓存 |
| `service.luau` | 后台心跳、快照读取、发布给所有组件 |
| `widget.luau` | 实例设置、状态订阅、时间轴、换行动画和可见性 |
| `lib/panel.luau` | 内容与频谱层组合、32 柱布局 |
| `lib/lyrics.luau` | LRC 时间轴、译词匹配、主题色解析 |
| `lib/gradient.luau` / `render_gradient.py` | 异步批量生成整行渐变文字图片 |
| `lib/spectrum.luau` / `spectrum.py` | CAVA 采集租约、32 频段解析、启停与平滑 |

渐变文字由 Pango 整行排版、Cairo 连续填充，只生成一张透明图片，没有条带拼接和扫色覆盖层。三倍分辨率保留字体边缘；长句省略。每组件内存最多缓存 16 行，磁盘最多缓存 64 张。缓存未就绪时显示正常单色文字。

CAVA 以约 30fps 采集 PipeWire 默认输出混音，所有只要是播放器都能监测；32 频段由低频向高频排列。暂停、关闭背景/可视化或隐藏时停止采集，恢复播放自动启动。组件删除后会自己清理 CAVA 子进程。

插件数据位于 `${XDG_STATE_HOME:-~/.local/state}/noctalia/plugins/data/zek/zek-lyric/`：

- `runtime-1.1.2/backend.log`：切歌轮次、歌词来源与错误，轮转限制大小。
- `runtime-1.1.2/snapshot.json`：当前播放状态、原文和译词。
- `runtime-1.1.2/control.json`：后台心跳及取词配置。
- `gradient-v2/`：整行渐变图片缓存。

## 更多

- 目前插件正在移植至其他项目中，这也是ZEKniri1.2.0的新功能，可进Q群`1128905094`关注开发进度
- QQ：`1846318834` QQ(备用): `3456599262`
- [bilibili/Zer05ky凌空-ZEK](https://space.bilibili.com/575667990/upload/video) 我的b站主页
- [bilibili/Zer05ky](https://space.bilibili.com/1168962291?spm_id_from=333.1387.follow.user_card.click) 我的直播间

