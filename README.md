# 个人博客 · 梁双宇（Shine Leong）

> 一个面向个人长期使用的知识库与展示站：把 Obsidian 笔记生成静态博客，公开端只读，管理员端可在线写作与同步任务。

- GitHub Pages：<https://no-zland.github.io/>
- 阿里云服务器：<http://47.93.173.214/>
- 作品介绍：[docs/作品介绍.md](docs/作品介绍.md)

## 项目摘要

这个项目把 `content/post` 中的个人笔记整理成“板块 → 分类 → 文章”的层级，用 Python 生成静态站点，再由 GitHub Pages 和阿里云 Nginx 双端发布。公开端负责阅读、搜索、书架、音乐和笔记助手；管理员端通过服务器登录后，可以在线写笔记、触发重建、同步任务。

当前内容规模：**374 篇文章、388 张站内图片、69 个生成页面**；顶层按 21 个板块组织——`00-作品集`、`01-书架`、`01-题库`、`02-复盘与杂谈`、`03-基于 C++ 的 数据结构与算法学习`、`04-基于 C语言 的 单片机开发`、`05-基于 OpenHarmony 的 SC-RK3568HA`、`06-通信协议系统学习`、`07-数字电路`、`08-编译原理`、`09-网络安全`、`10-数据库`、`11-计算机网络`、`12-基于Android Studio的安卓应用开发`、`13-能源经济、统计建模`、`14-Git`、`15-服务器`、`16-Markdown语法`、`17-OS`、`OS`、`科研训练`。`00-导航` 只放 MOC 与模板，不发布；`17-OS` 下的 71 篇操作系统笔记统一为 `【OS-XXX】` 知识点系列。站点采用单管理员设计：访客只读，写作和任务只对管理员开放。

### 当前状态

| 部分 | 状态 |
| --- | --- |
| 静态生成、板块/分类导航、一篇文章一页、目录/上下篇 | 已完成 |
| 软导航、跨页音乐、自动连播、搜索、PDF/图片、版权与防爬 | 已完成 |
| 管理员任务、亮度调节、2D 站内笔记助手 | 已完成 |
| 在线写笔记、服务器发布、任务 API、阿里云 Nginx + FastAPI + SQLite | 基础链路已完成并上线 |
| 管理员专用登录门、新版亮度滑杆同步到阿里云 | 正在完善（GitHub Pages 已生效，服务器待同步） |
| 域名 + HTTPS、生成式大模型助手、图片上传 | 后续计划 |

> 详细的功能来源、技术取舍与验证记录见 [docs/作品介绍.md](docs/作品介绍.md)；维护细节见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 页面层级

- 首页：名言警句 + 左侧板块导航 + 顶栏搜索 + 音乐播放器 + 3D 知识图谱（每个分类 / 标签自己是一个中心，文章挂在分类下面，整张网按板块上色；拖动旋转、滚轮缩放，点节点或名字直接进文章 / 分类页）
- C++ 数据结构与算法：技能点树，一行一个分支 / 一个技能点（文章），缩进与折线表示「分类 → 子分类 → 文章」，点一行进对应页面
- 板块页：单列展示该板块下的分类，左侧导航随层级展开
- 分类页：展示子分类，或进入文章阅读页
- 阅读页：一篇文章一页，完整显示不截断；左侧有文章列表、本篇目录和独立的上一篇/下一篇组件
- 书架：按分类立在木架上的 3D 书脊，悬停抽出封面，点击查看书目详情；可以搜索、筛选、排序、收藏，或切换成封面墙；文章图片点击放大
- 左侧抽屉：对外个人主页（头像 / GitHub / 哔哩哔哩 / 邮箱 / 更新日历与管理员任务）

## 功能特性

| 模块 | 说明 |
| --- | --- |
| 板块式导航 | 首页大板块 → 板块内分类 → 子分类 → 阅读页；每个层级左侧都有随当前路径展开的导航栏 |
| 名言警句 | 从书架里的《名人名言》随机抽取；每次打开不同，可点“换一句”立刻更换 |
| 阅读页 | 一篇文章一页，不再按长度截断；左侧文章列表可切换到当前分类的任意一篇，本篇目录跳章节，上一篇/下一篇是独立卡片 |
| 操作系统笔记 | `17-OS` 下 72 篇 `【OS-XXX】` 笔记：统一标题、所属章节/知识点编号、上一篇/下一篇；考试重点用 ★ 标注（标题和文件名也带 ★），`【OS-072】★考试题型与例题精讲` 按题型给出必背简答、计算与综合题例题（∵∴ 最简推导） |
| 书架 | 按分类排列的 CSS 3D 书脊木架、悬停抽封面、搜索 / 分类 / 排序 / 收藏、书目详情弹层、书架 / 封面墙双视图；封面由 `tools/make_covers.py` 取 PDF 首页生成 |
| 左侧抽屉主页 | 头像、简介、GitHub / B 站 / 邮箱（带 logo），不放个人简历 |
| 浅色 / 暗色主题 | 浅色以白为主、紫/青/绿/蓝辅助；暗色藏蓝为主、黑金/墨绿/暗紫辅助 |
| 中英切换 | 梁双宇 / Shine Leong，记忆用户偏好 |
| Obsidian 风格渲染 | 表格、公式、加粗、`==高亮==`、`~~删除~~`、`^上标^`、`~下标~`、任务列表、wiki 链接与图片嵌入 |
| 排版规范 | `h1`–`h4` 分级配色；代码块按语言语法高亮（Pygments），表格与图片默认居中；完整色板见 [docs/设计规范.md](docs/设计规范.md) |
| 头像 | 默认使用根目录 `头像.jpg`，缺失时回退为默认人形图标 |
| 更新日历 + 任务提醒 | 按文章修改日期统计更新热力；任务默认访客不可见，管理员登录后可增删、提醒、导出/导入 |
| 访客 / 管理员模式 | 任务清单默认隐藏；管理员模式用本地 PBKDF2 密码解锁，密码只保存在本机，不上传服务器 |
| 图片 / PDF | 文章图片点击后弹层放大；书架详情显示本地 PDF 页数、体积与路径，可复制后在电脑上打开 |
| 在线写笔记 | `/写笔记/` 本地自动保存草稿，Markdown 实时预览、导出/复制；服务器登录后直接发布，也可用 GitHub Token 备用发布 |
| 页面亮度 | 底部中央滑杆 60%–100%，遮罩式调暗、记忆偏好；点击太阳恢复 100% |
| 2D 笔记助手 | 右下角「小双」2D 形象，按关键词检索站内笔记，返回摘要和原文链接；不调用外部模型 |
| 音乐播放器 | 独立卡片，支持顺序、随机、单曲循环、可拖动进度条、播放歌单；切换页面时播放器节点不重建，音乐连续播放；顺序播完最后一首自动回到第一首 |
| 软导航 | 站内链接用 `fetch` 替换主内容与侧栏卡片，保留播放器、搜索、抽屉，避免整页刷新；支持前进/后退 |
| 顶栏搜索 | 搜索按钮放在首页按钮旁边；搜索浮层在所有页面可用，结果可跳到对应文章锚点 |
| 文章版权 | 每篇文章底部包含作者、CC BY-NC-SA 4.0 许可、原文链接和更新时间 |
| 防爬虫 | `robots.txt` 拒绝常见 AI/批量抓取器；页面带 `noai` / `noimageai` / `noarchive`；复制正文自动附加出处，图片禁止拖拽保存 |
| GitHub Pages | `.github/workflows/pages.yml` 在 push 后构建 `site/` 并部署 GitHub Pages |
| 动画与无障碍 | 入场/悬浮动画、`prefers-reduced-motion`、键盘 Esc、aria 标签 |

> 原先分散在 C++、Linux、汇编、高级编程中的实验报告已合并为「实验总结」分类下的一篇综合博客。

## 快速开始

### 依赖

- Python 3.9+，安装依赖：

```bash
pip install -r requirements.txt
```

- Hugo（extended，用于本地预览）：

```bash
hugo version
```

### 生成并预览

```bash
# 1. 从 content/post 生成静态站点到 site/
python build_blog.py

# 2. 用 Hugo 服务 site/（默认 http://localhost:1313/）
hugo server
```

> 笔记有改动后，重新运行 `python build_blog.py` 即可；如果预览页仍显示旧样式/脚本，重启一下 `hugo server`。
> 需要全量清理旧输出时使用 `python build_blog.py --clean`（会删除并重建 `site/`）。

### 自动发布（改完就自动上线）

不想每次都手动构建 + 提交 + 推送的话，开一个监听进程就行：

```bash
python autopublish.py          # 常驻监听，Ctrl+C 停
python autopublish.py --once   # 只跑一轮
python autopublish.py --dry-run
python autopublish.py --no-build   # 跳过本地构建校验
python autopublish.py --no-push    # 只提交不推送
```

Windows 上直接双击 `autopublish.bat` 也可以。

工作方式：

- 盯着 `content/post`、`src/`、`layouts/`、`assets/shelf/`、`build_blog.py`、`hugo.toml`，每次轮询 2 秒
- 最后一次改动后**静置 8 秒**才动手，避免 Obsidian 自动保存时反复触发
- 先跑 `python build_blog.py --clean` 做一次构建校验，构建报错就**不提交**，把错误写进 `autopublish.log`
- 构建通过 → `git add -A` → 用 `auto: N 个文件 · 时间` 提交 → 推送
- 推送失败（断网）不会丢改动：提交留在本地，后台每 5 分钟重试一次；也可以随时 `python autopublish.py --once` 手动补推
- GitHub Actions 的 `pages.yml` 在收到 push 后 build + 部署，所以推上去就等于上线

开机自启（可选，Windows 当前用户，不需要管理员）：

```powershell
schtasks /create /tn "Blog Autopublish" /tr "pythonw \"D:\My Personal Blogs\autopublish.py\"" /sc onlogon
```

## 项目结构

```
d:\My Personal Blogs\
├── build_blog.py          # 静态站点生成器（入口）
├── src/                   # 生成器使用的样式与脚本
│   ├── calendar.css / calendar.js
│   ├── search.css / search.js
│   ├── reading.css / reading-mode.js
│   ├── media.css / media.js
│   ├── music.css / music.js
│   ├── note.css / note-editor.js
│   ├── agent.css / agent.js / brightness.js
│   ├── shelf.css / shelf.js
│   ├── quotes.js
│   ├── anti-crawler.js
│   └── spa.js
├── music/                 # 播放列表、音频与 LRC 歌词
│   ├── playlist.json
│   └── README.md
├── server/                # 阿里云 FastAPI + SQLite 后端
│   ├── app/main.py
│   ├── requirements.txt
│   ├── blog-api.service
│   └── nginx-blog.conf
├── docs/
│   ├── ARCHITECTURE.md    # 架构、生成流程与维护约定
│   ├── 设计规范.md         # 配色 / 排版 / 组件规范（亮暗两套色板）
│   └── previews/          # 界面预览图
├── content/post/          # Obsidian 笔记库（数据源）
│   ├── 00-导航/           # MOC、模板、总舵（不发布到站点）
│   ├── 00-作品集/         # 项目与证书墙
│   ├── 01-书架/           # 电子书、教材与读书笔记
│   ├── 01-题库/           # C/C++ 练习与 OJ 题解
│   ├── 02-复盘与杂谈/     # 竞赛复盘、随笔与人文社科
│   ├── 03-基于 C++ 的 数据结构与算法学习/  # 技能点树
│   ├── 04-基于 C语言 的 单片机开发/ ... 12-基于Android Studio的安卓应用开发/
│   ├── 13-能源经济、统计建模/  14-Git/  15-服务器/  16-Markdown语法/
│   ├── 17-OS/             # 72 篇【OS-XXX】操作系统笔记 + 索引 + 考试例题精讲
│   ├── OS/                # OS 竞赛提交要求、评分标准与队伍信息
│   └── 科研训练/          # 科研方法、文献阅读与训练记录
├── assets/shelf/          # 书架：books.json / covers.json / covers/*.webp
├── tools/
│   ├── make_covers.py     # 从 PDF 第一页生成书架封面（Windows）
│   └── pdfcover.ps1       # WinRT PDF 渲染脚本
├── layouts/index.html     # Hugo 首页模板：直接读取 site/index.html
├── hugo.toml              # Hugo 配置（服务 site/ 为静态站点）
├── requirements.txt       # Python 依赖
├── .gitignore             # 忽略生成物、缓存、大文件与本地临时文件
├── .github/workflows/
│   ├── build.yml          # 构建校验
│   └── pages.yml          # GitHub Pages 部署
├── 头像.jpg               # 站点头像（可选，缺失时用默认图标）
├── site/                  # 生成产物（Hugo 直接服务，不入库）
│   ├── index.html
│   ├── assets/style.css / app.js / search-index.json / shelf/ / files/ / music/
│   ├── 01-书架/index.html   # 木架书脊 + 封面墙 + 书目详情
│   ├── <板块>/index.html    # 15 个板块页
│   └── <分类>/index.html
├── public/                # Hugo 预览 / 发布输出（首页渲染需要，不入库）
└── README.md
```

## 实现要点

- **渲染**：`build_blog.py` 用 `python-markdown` + `pymdownx`（`mark`/`tilde`/`caret`/`tasklist`/`arithmatex`）复刻 Obsidian 语法；开启 `nl2br` 让单个换行等于换行（与 Obsidian 默认行为一致）；`normalize_math` 把 `\(..\)` / `\[..\]` 统一成 `$..$` / `$$..$$` 并给块公式补空行；`fix_tables` 合并被空行打断的表格。MathJax 3 已自托管在 `site/assets/mathjax/`（`src/mathjax/tex-svg.js` 构建时复制），不再依赖 CDN。
- **板块导航**：`content/post` 的**顶层目录就是板块**（当前 15 个目录，完整列表与版式见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)；`00-导航` 只在本地用，进 `SKIP_DIRS`），板块下的子目录就是分类；即使某个顶层目录暂时没有文章也会留在侧栏，并生成一个「还没有内容」的提示页。首页把全部文章画成一张 3D 知识图谱（canvas：**每个分类 / 标签是一个中心**，文章节点挂在所属分类下面，分类之间按父子关系连成一张 3D 网，颜色按板块区分；拖动旋转可见真实纵深，滚轮缩放，悬停显示标题，**点节点或名字直接进入**文章 / 分类页）；「C++ 数据结构与算法」板块页用同一套目录数据渲染成技能点树（`build_skill_tree`，纯 HTML + CSS，一行一个节点）。
- **层级侧栏**：`src/search.css` 与生成器共同输出左侧导航；进入板块、分类、子分类时自动展开当前路径，并高亮当前节点。
- **阅读页**：`src/reading-mode.js` 一次只显示一篇文章，左侧生成文章列表、当前文章目录，并提供独立的上一篇/下一篇卡片；不再按长度切分文章。
- **书架**：`load_shelf_data()` 每次构建扫描 `content/post/01-书架` 的真实 PDF，再叠加 `assets/shelf/books.json` 的人工信息；`src/shelf.css` / `src/shelf.js` 用 CSS 3D 书脊、木架、悬停封面、详情弹层、搜索筛选收藏和书架/封面墙双视图实现「真书架」，封面由 `tools/make_covers.py` 从 PDF 首页生成。设计参考了 [petargyurov/virtual-bookshelf](https://github.com/petargyurov/virtual-bookshelf) 与 [wustep/bookshelf](https://github.com/wustep/bookshelf)。
- **软导航**：`src/spa.js` 拦截站内链接，拉取目标页后只替换 `main` 与侧栏卡片，播放器的 `<audio>` 节点始终保留；搜索浮层、抽屉、日历等公共组件不重建。
- **全局音乐**：播放器在每页都存在；软导航时不会中断，整页刷新时用 `sessionStorage` 恢复曲目、进度和播放状态。
- **在线写笔记**：`src/note-editor.js` 管理本地草稿、管理员登录门、服务器发布和 GitHub 备用发布；`src/note.css` 提供编辑器样式；页面由 `build_note_page()` 生成，未登录时只显示管理员专用登录门。
- **目录简介/创立时间**：简介取子目录名或前几篇文章标题；创立时间取目录下最早文件修改时间。
- **Hugo 集成**：`hugo.toml` 把 `site/` 设为 `staticDir`，`contentDir` 指向空目录避免二次渲染，`layouts/index.html` 用 `readFile` 输出生成好的首页。

## 任务数据与管理员模式

- 任务默认保存在浏览器 `localStorage`，不需要服务器；管理员可在本地密码之外，再登录服务器使用“同步到服务器 / 从服务器恢复”做跨设备备份。
- 默认访客模式：任务列表、任务圆点和提醒都隐藏，只展示博客更新日历。
- 管理员模式：首次点击“设置管理员密码”，之后用密码登录；密码用 PBKDF2-SHA256 加盐哈希保存，只存在本机。
- 这是**界面保护**，不是数据加密：能打开浏览器开发者工具的人仍可读取 localStorage。请把它当作“防误看/防误改”，不要把高度敏感信息放进去。
- 管理员模式提供“导出备份 / 导入备份”，建议定期导出 JSON；忘记密码只能清站点数据或导入备份。
- 服务器同步需要先在 `/写笔记/` 登录；服务器任务 API 只接受已登录请求。

## 在线写笔记

- 入口：左侧导航「在线写笔记」，或直接访问 `/写笔记/`。
- 草稿默认自动保存在当前浏览器的 `localStorage`，支持多份草稿、标题/板块/分类、Markdown 实时预览、导出 `.md` 和复制。
- **服务器发布（推荐）**：`/写笔记/` 默认显示「管理员专用」登录门；登录后才显示编辑器，直接调用 `/api/notes` 写入容器内 `content/post`，并自动重新构建站点。
- **访客只读**：未登录时编辑器、草稿、发布按钮都不显示；GitHub Pages 上只显示“请到阿里云服务器登录”的提示。
- **GitHub 备用发布**：登录服务器后仍可用 GitHub fine-grained token（仅授权本仓库 `Contents: Read and write`）作为备用。
- GitHub Token 默认只放在当前标签页的 `sessionStorage`；勾选“记住本次会话”才会保留到该标签页关闭。
- 发布后 GitHub Actions 或服务器构建完成后，文章才会出现在站点上。
- 没有 HTTPS 时不要在公共网络输入后台密码或高权限 token。

## 亮度与笔记助手

- 页面底部中央的亮度滑杆用黑色遮罩调暗页面，默认 85%，范围 60%–100%，保存在 localStorage；点击太阳图标恢复 100%。
- 右下角「小双」是纯前端 2D 笔记助手：点击后输入关键词，检索 `/assets/search-index.json`，返回相关文章摘要和原文链接。
- 助手不调用外部大模型，不会编造内容；只做站内笔记检索。如果以后要接 DeepSeek/OpenAI，可在服务器加 `/api/agent` 并配置密钥。
- 助手、亮度层、搜索浮层、音乐播放器都是公共组件，软导航时不会重建。

## 名言警句

- 句子放在 [content/post/01-书架/名人名言.md](content/post/01-书架/名人名言.md)，每行一条，格式：
  `- 句子｜作者`
- 首页从这份文件随机抽取，每次打开都不同；也可以点“换一句”立即更换。
- 文件本身也在书架里（`01-书架/名人名言.md`），方便阅读和继续追加。

## 书架与音乐

- 藏书放在 `content/post/01-书架/`（可以继续分子目录，如 `数字电路/`）。构建时会扫描所有 PDF，不会因为新文件没登记而漏掉。
- 人工信息放在 `assets/shelf/books.json`：标题、作者、分类、标签、简介、书脊颜色、阅读状态。没写的字段会退回文件名和子目录名。
- 生成封面（Windows）：

  ```bash
  python tools/make_covers.py
  ```

  脚本用 `Windows.Data.Pdf` 渲染 PDF 第一页，压缩成 `assets/shelf/covers/*.webp`，并写 `covers.json`（尺寸 / 页数）。封面属于仓库资产，CI 构建时直接复用，不依赖 Pillow 或 PowerShell。
- 新增 PDF 后即使忘了跑封面脚本，页面也会用 CSS 文字封面兜底，不会报错。
- 书架页支持搜索、分类筛选、按书名 / 体积 / 加入时间排序、收藏、书架 / 封面墙切换和 `#book-<id>` 深链；收藏与视图偏好存在浏览器 localStorage。
- PDF 默认只在本地保留，详情弹层可复制文件路径；确实要公开的 PDF 才在 `books.json` 里设 `"online": true`，且单文件应 ≤10MB。
- 即使 PDF 不在仓库里（例如 GitHub Actions 构建），书架仍会用 `books.json` 与 `covers.json` 渲染完整书目、封面、页数和体积，只是详情标记为「仅本地」。
- 文章里的图片点击会打开大图弹层，Esc 或点击背景关闭。
- 音乐播放列表在 `music/playlist.json`，音频和 `.lrc` 放 `music/`；支持顺序、随机、单曲循环。
- 播放器按钮全部使用符号；进度条可拖动；`≡` 打开播放歌单，`♪` 打开可拖动的悬浮歌词。
- 默认播放 `music/playlist.json` 中的本地歌曲，没有歌词文件；要显示歌词，放同名 `.lrc` 并填写 `lyrics`。

## 阿里云后端

- 在线访问：<http://47.93.173.214/>
- 服务器：`root@47.93.173.214`（Ubuntu 22.04，Nginx 80）
- 静态站点：`/opt/blog/src/site`
- API：FastAPI + SQLite，`127.0.0.1:8001`，由 Nginx `/api/` 反向代理
- systemd：`blog-api.service`
- 后台密码和会话密钥在 `/opt/blog/.env`（root:blog 640），不提交仓库
- 登录入口：服务器上的 `/写笔记/` → “服务器发布”
- 任务同步：管理员模式 → “同步到服务器 / 从服务器恢复”
- 当前只有 IP，没有 HTTPS；后台密码和笔记会明文经过公网，建议尽快加备案域名与证书
- 最新版管理员专用登录门和加粗亮度滑杆已在 GitHub Pages 生效；阿里云实例因 SSH 22 暂时关闭，服务器端待同步

详细部署步骤见 [server/README.md](server/README.md)。

## GitHub Pages

1. 推送到 GitHub 仓库（`main` 或 `master`）。
2. 仓库 **Settings → Pages → Build and deployment → Source** 选择 **GitHub Actions**。
3. push 后 `.github/workflows/pages.yml` 会执行 `python build_blog.py --clean`，把 `site/` 发布到 Pages。
4. 访问地址通常是 `https://<用户名>.github.io/<仓库名>/`；如果是 `<用户名>.github.io` 仓库，则是 `https://<用户名>.github.io/`。

当前部署：<https://no-zland.github.io/>

> `site/` 和 `public/` 都是生成物，不入库；`public/` 仅用于本地 Hugo 首页渲染，Pages 部署的是 `site/`。

## 预览

![首页板块与名言警句](docs/previews/home.png)

![知识图谱（暗色）](docs/previews/home-dark.png)

![板块页与层级导航](docs/previews/section.png)

![知识库技能点树](docs/previews/skilltree.png)

![在线写笔记](docs/previews/note.png)

![服务器发布模式](docs/previews/note-server.png)

![管理员专用登录门](docs/previews/note-gate.png)

![2D 笔记助手](docs/previews/agent.png)

![阿里云服务器首页](docs/previews/server-home.png)

![阅读页目录与上下篇](docs/previews/reading-mode.png)

![书架：木架书脊与分类](docs/previews/shelf.png)

![书架：封面墙视图](docs/previews/shelf-grid.png)

## 更多实现细节

架构与 GitHub 维护约定见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。
配色、标题层级、代码高亮与排版规则见 [docs/设计规范.md](docs/设计规范.md)。
各功能的完整实现说明见笔记：[个人博客实现笔记](content/post/项目经历/个人博客/个人博客实现笔记.md)。
