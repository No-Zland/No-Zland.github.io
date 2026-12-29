# 项目架构

## 数据流

```
content/post/*.md
      │
      ▼
build_blog.py  ──读取 src/*.css / src/*.js──▶  site/
                                                │
                                                ▼
                                    Hugo server / layouts
                                    staticDir = site/
                                                │
                                                ▼
                                             public/
```

- `content/post/`：Obsidian 笔记库，唯一内容源。
- `src/`：生成器使用的样式和脚本（日历、搜索、软导航、阅读目录、媒体查看、音乐、名言、防爬）。
- `music/`：播放列表、音频与 LRC 歌词；构建时复制到 `site/assets/music/`。
- `build_blog.py`：扫描笔记、渲染 Markdown、复制图片/PDF、生成 `site/` 与搜索索引。
- `layouts/index.html`：Hugo 首页模板，直接读取 `site/index.html`。
- `hugo.toml`：把 `site/` 设为静态目录，避免 Hugo 二次渲染内容。
- `site/`：生成器输出，Hugo 直接服务；GitHub Pages 也部署这个目录。
- `public/`：Hugo 预览/发布输出，首页渲染需要它，因此保留但不入库。
- `docs/previews/`：界面预览图，供 README 和项目说明使用。

## 页面层级

```
首页（名言警句 + 知识图谱：每个分类 / 标签是一个中心，文章挂在分类下，分类按父子关系连成 3D 网；点节点或标签直接进入）
  ├─ 知识库（技能点树：一行一个分支 / 一个技能点，点一行进对应页面）
  └─ 其他板块（时间线 / 项目卡片墙 / 书架 / 题库）
       └─ 分类页（子分类，或文章阅读页）
            └─ 阅读页（一篇文章一页；左侧目录 + 上一篇/下一篇）
```

板块是 **`content/post` 的顶层物理目录**，板块下的子目录就是分类。当前 21 个发布板块：

| 目录 | 对外标题 | 版式 |
| --- | --- | --- |
| `00-作品集` | 作品集 | `gallery` |
| `01-书架` | 书架 | `shelf` |
| `01-题库` | 题库 | `cards` |
| `02-复盘与杂谈` | 复盘与杂谈 | `timeline` |
| `03-基于 C++ 的 数据结构与算法学习` | C++ 数据结构与算法 | `skilltree` |
| `04-基于 C语言 的 单片机开发` | C 语言与单片机 | `cards` |
| `05-基于 OpenHarmony 的 SC-RK3568HA` | OpenHarmony 与 SC-RK3568HA | `cards` |
| `06-通信协议系统学习` | 通信协议系统学习 | `cards` |
| `07-数字电路` | 数字电路 | `cards` |
| `08-编译原理` | 编译原理 | `cards` |
| `09-网络安全` | 网络安全 | `cards` |
| `10-数据库` | 数据库 | `cards` |
| `11-计算机网络` | 计算机网络 | `cards` |
| `12-基于Android Studio的安卓应用开发` | Android 应用开发 | `cards` |
| `13-能源经济、统计建模` | 能源经济与统计建模 | `cards` |
| `14-Git` | Git | `cards` |
| `15-服务器` | 服务器 | `cards` |
| `16-Markdown语法` | Markdown 语法 | `cards` |
| `17-OS` | 操作系统 | `cards` |
| `OS` | OS 竞赛 | `cards` |
| `科研训练` | 科研训练 | `cards` |

`00-导航`（MOC/模板）进 `SKIP_DIRS` 不发布。`build_blog.py` 的 `SECTION_SPECS` 只负责标题、描述、颜色和板块页版式（`skilltree` / `timeline` / `gallery` / `shelf` / `cards` / `map`）：

```python
{
    "slug": "03-基于 C++ 的 数据结构与算法学习",
    "title": "C++ 数据结构与算法",
    "desc": "...",
    "color": "#2563eb",
    "layout": "skilltree",
}
```

匹配时会先用完整目录名，再用 `_slug_key()` 去掉数字序号后比较，所以目录从 `03-xxx` 改名成 `xxx` 仍能对上。顶层目录即使暂时没有文章也会保留在侧栏，并生成一个「还没有内容」的提示页。

新增板块时在 `content/post` 建顶层目录并同步 `SECTION_SPECS`；新增分类时直接在板块目录下建子目录。板块下没有分类时，板块首页本身就是阅读页。

## 阅读页

- 一次只显示一篇文章，完整显示，不再按长度或章节截断。
- 左侧「文章列表」列出当前分类的全部文章，可直接切换。
- 左侧「本篇目录」从当前文章的 h2/h3 生成，点击可跳转。
- 左侧「文章」卡片是独立的上一篇/下一篇组件，使用 `⏮` / `⏭` 符号。
- 打开带 `#doc-...` 的链接（例如搜索结果）会直接定位到对应文章。
- 目录、文章列表、翻页、音乐播放器、层级导航都是独立卡片，堆叠在 `.side-column` 中。

## 书架

- 数据源分两层：`content/post/01-书架/**/*.pdf` 是真实藏书；`assets/shelf/books.json` 保存人工标题、作者、分类、标签、简介、颜色和阅读状态。
- `tools/make_covers.py` 在 Windows 上调用 `Windows.Data.Pdf` 渲染 PDF 第一页，压缩成 `assets/shelf/covers/<hash>.webp`，并把尺寸与页数写进 `assets/shelf/covers.json`。
- `build_blog.py` 的 `load_shelf_data()` 每次构建时扫描 PDF 目录并合并上面两个 JSON；新增 PDF 没来得及做封面时自动退化为 CSS 文字封面，CI 不需要 Pillow 或 PowerShell。
- PDF 没有随仓库上传时（例如 GitHub Actions），仍然用 `books.json` 的元数据和 `covers.json` 的尺寸/页数渲染完整书架，详情里标记为「仅本地」；`available` 字段区分本机是否有原文件。
- `src/shelf.css` 负责木架、CSS 3D 书脊、悬停抽封面、封面墙和详情弹层；`src/shelf.js` 负责搜索、分类筛选、排序、收藏、书架/封面切换、`#book-<id>` 深链和软导航后的重新初始化。
- 收藏与视图偏好只保存在 localStorage（`shelf:favorites` / `shelf:view`）；PDF 默认只在本地仓库，详情里提供复制路径，不上传大文件。
- 版式参考了 [petargyurov/virtual-bookshelf](https://github.com/petargyurov/virtual-bookshelf) 的书脊抽出效果和 [wustep/bookshelf](https://github.com/wustep/bookshelf) 的书籍字段组织；实现是本仓库自己的 HTML/CSS/JS。

## 软导航与全局音乐

- `src/spa.js` 拦截同源站内链接，`fetch` 目标页后用 `DOMParser` 解析。
- 只替换 `main` 中的布局内容与 `.side-column` 里播放器以外的卡片；播放器 DOM 及 `<audio>` 节点保持原位，因此音乐不中断。
- 顶栏、搜索浮层、抽屉、日历、歌词、PDF/图片查看器都是公共组件，不随导航重建。
- 阅读页与首页名言提供 `window.BlogReading.init()` / `window.BlogQuotes.init()`，软导航后重新初始化。
- 支持 `pushState` 与 `popstate`，浏览器前进/后退也能保持播放器。
- 搜索索引使用根路径 `/assets/search-index.json`，搜索浮层在所有页面通用。
- 整页刷新或直接从外部进入时，`sessionStorage` 仍会恢复曲目、进度、模式和播放状态作为兜底。

## 在线写笔记

- `build_note_page()` 生成 `/写笔记/index.html`；`NOTE_SECTIONS` 在页面脚本中注入板块/分类选项。
- `src/note-editor.js` 负责本地草稿（`localStorage`）、Markdown 预览、导出/复制和 GitHub 发布。
- 发布使用 GitHub Contents API：先 GET 检查文件是否存在，再 PUT 创建/更新到 `content/post/<板块>/<分类>/<标题>.md`。
- Token 只放 `sessionStorage`，可选“记住本次会话”，不写入 `localStorage` 或仓库；提交后由 GitHub Actions 重建。
- 这是纯前端功能，没有服务端鉴权；token 权限应限制到单一仓库的 Contents。

## 亮度与笔记助手

- `src/brightness.js` 用固定黑色遮罩层调暗页面，滑杆值保存在 localStorage；遮罩 `pointer-events:none`，亮度控件 z-index 高于遮罩。
- `src/agent.js` 是纯前端检索助手：拉取 `assets/search-index.json`，按标题/分类/正文打分，返回摘要和原文链接。
- `src/agent.css` 提供 2D SVG 形象、悬浮动画、聊天面板和亮度控件样式；所有页面共用，软导航不重建。
- 没有外部 LLM 调用；如需生成式回答，应在服务器新增带密钥的服务端接口。

## 版权与防爬

- 每篇文章由 `doc_copyright()` 生成底部版权块，包含作者、CC BY-NC-SA 4.0 许可、原文 URL 和更新时间。
- `build_blog.py` 生成 `site/robots.txt`，对常见 AI 训练/批量抓取器设置 `Disallow: /`，并保护 PDF、音频和搜索索引。
- 页面 `<head>` 带 `noai, noimageai, noarchive` 提示；`src/anti-crawler.js` 对已声明爬虫 UA 隐藏正文，并在复制正文时自动追加出处。
- GitHub Pages 是纯静态托管，无法做真正的服务端鉴权或限流；上述机制是声明、版权提示和客户端层面的门槛，不能替代登录/服务端访问控制。

## 媒体与音乐

- 资料库页面已下线；PDF 不再批量复制到站点。只有 `assets/shelf/books.json` 里显式标记 `"online": true` 且 ≤10MB 的书，才会由 `copy_pdf()` 复制到 `site/assets/files/pdf/`。
- 其余书架 PDF 只留在本地，详情弹层提供路径复制；这是 GitHub Pages 体积限制下的取舍。
- 文章图片由 `src/media.js` 接管：点击打开全屏弹层，Esc / 点击背景关闭。
- 音乐播放器读取 `music/playlist.json`，构建时把 `music/` 复制到 `site/assets/music/`。
- 播放模式（顺序/随机/单曲循环）保存在 localStorage；悬浮歌词由 `.lrc` 时间轴驱动，拖动位置也保存在 localStorage。
- 播放器在每页都是独立卡片；软导航时 `<audio>` 节点不重建，整页刷新时用 `sessionStorage` 恢复曲目、进度和播放状态。
- 顺序播放到最后一首后会回到第一首，随机与单曲循环分别保持各自行为。
- 首页名言从 `content/post/01-书架/名人名言.md` 读取，每行格式 `- 句子｜作者`；`src/quotes.js` 用当前分钟 + 随机数抽取，按钮可立即换一句。

## 任务状态与管理员模式

- 任务只保存在浏览器 `localStorage` 的 `blogCalendarTasks.v1`，不需要服务器。
- 默认访客模式：任务列表、任务圆点、提醒全部隐藏；更新日历仍然公开。
- 首次使用设置管理员密码，密码用 PBKDF2-SHA256 + 随机盐哈希后保存在 localStorage。
- 密码只保护界面，不加密数据；localStorage 仍可被本机开发者工具读取。不要把高风险信息放进去。
- 管理员模式可导出/导入 JSON 备份；换设备需要手动导入，跨设备自动同步才需要服务器。
- 认证逻辑在 `src/calendar.js`，没有后端、没有账号系统、没有远程请求。

## 生成与预览

```bash
pip install -r requirements.txt
python build_blog.py
hugo server
```

- 仅重新生成站点：`python build_blog.py`
- 全量清理后重建：`python build_blog.py --clean`
- 预览地址：`http://localhost:1313/`

## GitHub Pages

- `.github/workflows/pages.yml` 在 push 到 `main` / `master` 时构建 `site/`，用官方 Pages Actions 发布。
- 仓库 Settings → Pages → Source 选择 **GitHub Actions**。
- 访问地址：`https://<用户名>.github.io/<仓库名>/`（若是 `<用户名>.github.io` 仓库则没有仓库名路径）。
- 所有站内链接都是相对路径，因此部署在子路径下也能工作。
- 大体积 PDF、PPTX、模型文件通过 `.gitignore` 排除，避免超过 GitHub 单文件 100MB / 仓库体积限制。

## GitHub 维护约定

- 不提交 `site/`、`public/`、`__pycache__/`、`.hugo_build.lock` 等生成物；见 `.gitignore`。
- 依赖写入 `requirements.txt`，不要依赖本机隐式安装。
- `.github/workflows/build.yml` 会在 push / pull request 时安装依赖并执行 `python build_blog.py --clean`，用来验证生成流程。
- `.github/workflows/pages.yml` 负责部署 GitHub Pages。
- 新功能放在 `src/`，不要把脚本散落在根目录。
- 预览图放在 `docs/previews/`，README 只引用必要图片。
- 源码入口保持为根目录 `build_blog.py`，方便 `python build_blog.py` 直接运行。
- 当前项目没有 `LICENSE` 文件；如果公开到 GitHub，请按需要补充许可证。
