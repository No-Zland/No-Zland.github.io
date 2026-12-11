# RemoteScreenMonitor v2

局域网内的**授权屏幕共享**演示项目：一个 Windows 控制端实时查看另一台 Windows
电脑的屏幕，支持多客户端、实时调画质/帧率/分辨率、令牌认证、截图与连接统计。

> 仅用于学习、课程演示和自己设备的远程协助。使用前必须获得被监视设备使用者的
> 明确同意；不得用于隐蔽监控、偷窥或任何侵犯他人隐私的场景。

## 为什么重写

原始版本（服务端 `cv2.imshow` + 客户端 `ImageGrab` + 每帧临时文件）能跑通，但
协议、健壮性和可维护性都有明显问题。v2 保留“服务端主动发起、客户端推流”的
产品形态，重做了传输和界面：

| 方面 | 原版 | v2 |
| --- | --- | --- |
| 帧格式 | `size\n` + `ok` + JPEG + `ok`，每帧两次往返 | 4 字节长度前缀 + JSON 头 + JPEG，连续推流 |
| 接收 | `recv(1)` 逐字节读长度 | 缓冲流 + `recv_exact`，校验上限 |
| 客户端状态 | 无窗口、无提示 | 可见状态窗，可暂停/退出 |
| 服务端 | OpenCV 单窗口、单客户端 | Tk 多客户端、列表、实时参数、截图 |
| 图像处理 | 每帧写 `temp_*.jpg` 再删 | 内存 `BytesIO`，零临时文件 |
| 帧率统计 | 连接以来的累计平均 | 2 秒滑动窗口，反映当前帧率 |
| 认证 | 无 | 可选共享令牌（`hmac.compare_digest`） |
| 断线 | 直接退出 | 指数退避自动重连 |
| 依赖 | opencv、moviepy、requests… | 仅 Pillow |

## 功能

- 控制端主动选择客户端，点击「开始监视」后才开始推流
- 客户端列表（主机名、IP、在线状态），支持多客户端
- 实时调节：5–30 FPS、JPEG 质量 45–92、缩放宽度 800–原始、监视器选择
- 实时统计：FPS、单帧 KB、Mbps、编码耗时、累计帧数/流量
- 一键截图保存到 `captures/`
- 客户端可见状态窗：显示服务端地址、FPS、分辨率、已发送流量，可暂停/退出
- 可选共享令牌；不设令牌时只建议在可信局域网内使用
- 自动重连（1s → 10s 指数退避），服务端重启后客户端自动恢复
- 支持多显示器与 `--region x,y,w,h` 区域采集

## 结构

```
RemoteScreenMonitor/
├── protocol.py          # 帧格式、消息读写、校验、令牌比较
├── server.py            # 控制端：监听、会话线程、Tk 界面
├── client.py            # 客户端：截屏、编码、推流、状态窗
├── config.example.json  # 客户端配置模板
├── requirements.txt     # 运行依赖（Pillow）
├── requirements-dev.txt # 测试/打包/画图依赖
├── build_client.ps1     # PyInstaller 打包脚本
├── tests/test_protocol.py
└── tools/
    ├── benchmark.py     # 无 GUI 的端到端性能测试
    ├── demo_desktop.py  # 合成演示桌面（截图用，无隐私数据）
    ├── capture_window.py
    └── capture_gif.py
```

## 快速开始

要求 Windows 10/11、Python 3.9+。

```powershell
cd projects\RemoteScreenMonitor
python -m pip install -r requirements.txt

# 控制端（会自动监听 10061）
python server.py --port 10061

# 被监视端（另一台电脑，改成控制端的局域网 IP）
python client.py --server 192.168.1.100 --port 10061 --fps 15 --quality 75 --scale-width 1280
```

首次运行客户端时如果没有 `config.json`，会弹出一个连接设置窗口；也可以直接复制
`config.example.json` 为 `config.json` 并修改。

### 常用参数

服务端：

```text
--port 10061          监听端口
--bind 0.0.0.0        绑定地址（只允许本机可改为 127.0.0.1）
--token s3cret        启用共享令牌，客户端必须一致
--auto-watch          自动监视第一个连上的客户端（演示用）
--headless            不启动 GUI，配合 --duration 做自动化测试
```

客户端：

```text
--server HOST         控制端 IP
--port 10061
--token s3cret
--fps 15              1–60
--quality 75          JPEG 质量 10–95
--scale-width 1280    0 = 原始宽度
--monitor -1          -1 = 全部屏幕，0..n = 单个屏幕
--region x,y,w,h      只采集一个矩形区域
--name DESKTOP-A      显示在控制端的主机名
--headless            不显示状态窗（自动化/服务化场景）
--list-monitors       打印显示器列表
```

## 协议

每条消息：

```
+------------------+-------------------------+-------------------+
| header_len: u32  | header: JSON (UTF-8)    | payload: N bytes  |
| 4 bytes, BE      | header_len bytes        | payload_len bytes |
+------------------+-------------------------+-------------------+
```

帧头示例：

```json
{"type":"frame","payload_len":67432,"seq":128,"ts":1764567890123,
 "width":1280,"height":800,"monitor":-1,"quality":75,
 "capture_ms":41.2,"encode_ms":8.4}
```

消息类型：`hello`、`welcome`、`config`、`frame`、`stop`、`bye`、`error`。
上限：JSON 头 64 KiB，payload 8 MiB，单帧 4 MiB；接收端校验 JPEG 魔数
`FF D8`，尺寸必须在 1–16384 之间。

为什么不用 `size\n`：文本分隔符无法表达二进制安全边界，且原版每帧等两次
`ok`，在 Wi-Fi 上会把 RTT 乘进帧间隔。长度前缀让接收端一次 `recv_exact`
读完，发送端可以背靠背推帧。

## 打包

```powershell
python -m pip install -r requirements-dev.txt
powershell -ExecutionPolicy Bypass -File .\build_client.ps1
# 可选图标：
powershell -ExecutionPolicy Bypass -File .\build_client.ps1 -Icon .\icon.ico
```

产物在 `dist\RSMClient.exe`。把 `config.json` 放在 exe 同目录即可免输入。
`-w` 只隐藏控制台，客户端状态窗仍然可见——这是有意为之。

## 测试与性能

```powershell
python -m unittest discover -s tests -v
python tools\benchmark.py --seconds 5
```

`benchmark.py` 会启动一个临时监听端口和真实的客户端子进程，统计稳定窗口内的
FPS、单帧大小、Mbps、编码/截屏耗时。数字取决于屏幕分辨率、CPU 和桌面内容，
不是“理论值”。

## 安全边界

- 这是**明文 TCP**，令牌也只能防止误连，不能防止局域网抓包。跨不可信网络请用
  WireGuard / SSH 隧道 / TLS 反向代理，不要直接暴露 10061。
- 默认绑定 `0.0.0.0`，方便局域网使用；只在本机演示时用 `--bind 127.0.0.1`。
- 客户端窗口始终可见，且不提供开机自启、隐藏进程、键盘记录等功能。
- 控制端会记录客户端主机名、IP、连接时间；请仅在获得授权的设备上使用。

## 已知限制

- 仅 Windows（截屏和 DPI 处理依赖 Win32）；协议本身跨平台。
- 没有音频、键鼠控制、文件传输；这些是另一个量级的安全与合规问题。
- 1280 px / 15 FPS 在 2560×1600 桌面上约占用 8–10 Mbps；更高帧率受截屏与 JPEG
  编码限制，见 `benchmark.json`。
- 没有 TLS；公网使用必须自行加隧道。
