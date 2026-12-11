# ClassroomManager · 教师机房管理

面向**学校自有机房/机房实训室**的局域网课堂管理系统。教师端可以查看学生屏幕、锁定学生键鼠、远程操作鼠标、断开外网、关机/重启；学生端无界面，登录后自动启动。

> **使用边界**
>
> 仅限学校自有、由管理员统一部署、学生知情且用于教学管理的电脑。**不要**安装到个人电脑、教师办公机或任何未经授权的设备上。学生端不是隐蔽软件：任务计划程序、任务管理器里都能看到，管理员可随时卸载；本项目不实现进程隐藏、开机自启到系统服务、键盘记录、任意命令执行或自我复制。

![教师控制台](docs/teacher-console.png)

> 截图中的学生端使用程序生成的演示桌面，不含真实个人数据。

## 教学演示：实现与不实现

这套程序可以用于“远控软件为什么可怕”的安全认知课，但边界必须清楚：

![攻击链：实现与讲解边界](docs/threat-chain.png)

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 复制到 `ProgramData` | 已实现 | 正常安装部署，保留安装包 |
| 登录计划任务 | 已实现 | 最高权限、隐藏窗口、任务计划程序可见 |
| 任务失败重启 | 部分实现 | 不保证所有“结束进程”方式都触发 |
| 屏幕 / 鼠标 / 关机 / 断网 | 已实现 | 见功能列表 |
| 自删除 | 未实现 | 只讲原理与取证 |
| 抗终止看门狗 | 未实现 | 只讲原理与检测 |
| 进程/任务隐藏 | 未实现 | 管理员可见、可卸载 |
| 任意命令执行 | 未实现 | 固定动作白名单 |

配套文章：[远控软件为什么可怕——从持久化到自删除的教学演示](../../content/post/00-作品集/局域网远程屏幕监视系统/远控软件为什么可怕——教学演示与防御.md)。

只读检测脚本：[tools/detect_demo.ps1](tools/detect_demo.ps1)。它只列出计划任务、进程、连接、目录和默认路由，不执行清除。

## 功能

| 功能 | 说明 |
| --- | --- |
| 屏幕查看 | 选中学生后按需推流，15 FPS / JPEG 75 / 1280 宽，单帧约 60–90 KB |
| 锁定键鼠 | 低层钩子拦截物理键鼠，教师注入的鼠标事件仍可用；默认 10 分钟自动解锁 |
| 远程鼠标 | 在教师端画面上移动/左键/右键/滚轮，直接控制学生光标 |
| 断开外网 | 删除学生机 IPv4 默认路由，保留同一 /24 网段的教师控制 |
| 关机 / 重启 | 30 秒倒计时，可取消；关机前提示保存作业 |
| 多学生 | 左侧列表显示在线、锁定、断网、观看状态 |
| 无学生界面 | 学生端无窗口、无托盘；但任务计划程序/任务管理器可见 |
| 登录自启 | 安装为“用户登录时”计划任务，最高权限、隐藏窗口 |
| 操作审计 | 教师端每个动作写 `teacher-audit.log`，界面底部同步显示 |
| 令牌认证 | 教师端和学生端必须使用同一个共享令牌 |
| 安全网 | 断网/锁定在控制通道断开时自动恢复；关机可取消 |

## 为什么不是 Windows 服务

屏幕捕获和鼠标注入必须发生在**已登录用户的交互式会话**里。Windows 服务运行在 Session 0，看不到学生桌面，也不能把鼠标送到学生会话。因此安装脚本注册的是“用户登录时”的计划任务，而不是开机即运行的服务。

如果机房使用自动登录的公用学生账号，这个任务在开机登录后几秒就会启动，效果接近“开机自启”。如果必须做到“登录界面之前就运行”，需要额外写一个 Session 0 服务 + `CreateProcessAsUser` 的会话桥接，本项目没有提供。

## 架构

```
教师端 teacher.py
  ├─ ClassroomServer：监听 10062，令牌握手，多学生会话
  ├─ Session：每学生一个线程，收帧/心跳/ACK，统计数据
  └─ Tk 控制台：列表、预览、动作按钮、远程鼠标、审计

学生端 student.py（无窗口）
  ├─ 连接/重连、心跳
  ├─ 按需截屏：ImageGrab → BOX 缩放 → JPEG → 长度前缀帧
  ├─ 命令：view_start/stop、input_lock/unlock、mouse、net、power
  └─ winops.py：低层键鼠钩子、SendInput、路由、shutdown.exe
```

协议与 `RemoteScreenMonitor` 相同：4 字节长度 + JSON 头 + 可选二进制负载；v3 增加了 `role=student`、`heartbeat`、`cmd`、`ack`、`state`。**协议没有“执行任意命令”的消息类型。**

## 快速开始

### 1. 教师端

要求 Windows 10/11、Python 3.9+、Pillow。

```powershell
cd projects\ClassroomManager
python -m pip install -r requirements.txt

# 生成一个随机令牌，教师端和学生端都用它
python -c "import secrets; print(secrets.token_urlsafe(18))"

python teacher.py --port 10062 --token "把上一步的令牌粘到这里"
```

教师端会监听 `0.0.0.0:10062`。Windows 防火墙需要放行入站 TCP 10062：

```powershell
New-NetFirewallRule -DisplayName "Classroom Teacher 10062" `
  -Direction Inbound -Protocol TCP -LocalPort 10062 -Action Allow -Profile Private
```

也可以复制 `config.teacher.example.json` 为 `config.teacher.json`，改 `port`/`token`/`audit_log` 后直接运行 `teacher.py`。

### 2. 学生端（在机房电脑上，管理员权限）

把 `student.py`、`protocol.py`、`winops.py` 放到同一目录，然后：

```powershell
# 管理员 PowerShell
.\install_student.ps1 -Server 192.168.1.10 -Port 10062 `
  -Token "同一个令牌" -StartNow
```

脚本会：

1. 复制程序到 `C:\ProgramData\ClassroomAgent\app`；
2. 写 `C:\ProgramData\ClassroomAgent\config.json`；
3. 注册计划任务 `ClassroomStudentAgent`：当前用户登录时启动，最高权限，隐藏窗口，失败自动重启；
4. 可选立即启动。

如果机房统一使用 `LAB\Student` 账号：

```powershell
.\install_student.ps1 -Server 192.168.1.10 -Token "..." -TaskUser "LAB\Student"
```

> 每台电脑都要部署一次。可以用 GPO/批处理/机房还原卡批量执行；令牌和教师端 IP 写在脚本参数里。

### 3. 学生端直接运行（调试）

```powershell
python student.py --server 192.168.1.10 --port 10062 --token "..." --name "PC-01"
```

调试时加 `--simulate`：锁定/关机/断网只写日志，不真正执行；截屏仍然是真实的。

## 课堂操作

1. 学生登录后，左侧列表出现主机名和 IP。
2. 选中学生 →「开始观看」。
3. 「锁定键鼠」：默认 10 分钟后自动解锁，下拉可选 5/10/30/60 分钟；再次点击解锁。
4. 「远程鼠标」：开启后，鼠标在预览画面上移动/点击/滚轮即可控制学生光标。学生物理键鼠被锁定时，教师注入事件仍然有效。
5. 「断开外网」：会二次确认。它删除默认路由，保留同 /24 网段；教师端不在同一网段时会拒绝执行并返回错误。
6. 「关机 / 重启」：二次确认，30 秒倒计时；期间点「取消关机」执行 `shutdown /a`。
7. 底部「操作审计」显示每个命令的 OK/FAIL，并追加到 `teacher-audit.log`。

### 安全网

- 锁定键鼠有 TTL，最长 60 分钟；教师端断开后学生端在会话清理时解锁。
- 断网后如果控制通道 120 秒没有消息，学生端自动恢复默认路由。
- 学生端退出/连接断开时也会尝试恢复网络。
- `Ctrl+Alt+Del` 是 Windows 安全注意序列，任何用户态钩子都拦不住，这是刻意保留的紧急出口。
- 关机/重启有 30 秒倒计时和取消按钮。

## 配置

学生端 `config.json`（`C:\ProgramData\ClassroomAgent\config.json`）：

```json
{
  "server": "192.168.1.10",
  "port": 10062,
  "token": "CHANGE-ME",
  "name": "",
  "simulate": false,
  "allow_input": true,
  "allow_power": true,
  "allow_network": true,
  "view_fps": 15,
  "view_quality": 75,
  "view_width": 1280,
  "region": null
}
```

- `allow_*` 是学校策略开关：例如只允许看屏幕，不允许关机，就把 `allow_power` 设为 `false`。
- `region` 可用于只共享某个区域（`[x, y, w, h]`），默认 `null` 表示整屏。
- 日志在 `%LOCALAPPDATA%\ClassroomAgent\agent.log`；断网状态在 `%LOCALAPPDATA%\ClassroomAgent\net_state.json`。

## 打包与批量部署

```powershell
.\build_student.ps1
# 产物 dist\ClassroomStudent.exe
```

把 `dist\ClassroomStudent.exe` 放在 `install_student.ps1` 同目录，安装脚本会优先使用 exe（不再依赖学生机装 Python）。`-w` 只隐藏控制台，程序本身也没有 Tk 窗口。

批量建议：

- 机房还原卡：把安装脚本 + exe 放进母盘，首次开机执行一次；
- 域环境：用 GPO 启动脚本或 SCCM 推送；
- 非域环境：教师机共享目录 + 管理员逐台运行；
- 每台机器用同一个令牌，令牌泄露就换令牌并重新下发。

## 安全与合规

- 共享令牌是**明文 TCP**，只能防误连，不能防同网段抓包。请把教师端和学生端放在同一个受控 VLAN；需要跨网时用 WireGuard/SSH 隧道。
- 教师端 `token` 为空会拒绝启动；学生端 token 错误会被拒绝。
- 没有 TLS、没有教师账号体系；谁能拿到教师端配置，谁就能发指令。教师机要设置登录密码并锁屏。
- 所有动作有审计日志，但日志本身也可能被管理员删除；需要更强审计时把 `teacher-audit.log` 实时转发到日志服务器。
- 不实现：进程隐藏、服务伪装、键盘记录、文件窃取、任意命令执行、开机自启到 Session 0、绕过任务管理器/杀毒软件。
- 学生端不是防卸载/防杀进程的：学生结束任务后，教师端会显示离线。需要更强管控请用域策略/机房还原卡，而不是给程序加“保护壳”。
- 少数使用 Raw Input 或反作弊驱动的程序可能不响应注入鼠标；这是目标程序的安全策略，不是本项目要绕过的东西。
- 部署前应取得学校/机房管理方授权，并向学生说明“机房电脑会被教师端管理”。这是教学管理工具，不是监控软件。

## 测试

```powershell
cd projects\ClassroomManager
python -m unittest discover -s tests -v

# 真实学生进程 + 假教师端；所有危险动作走 --simulate
python tools\simulate_classroom.py
```

当前结果：**31 个单元测试通过**；模拟端到端覆盖握手、推流、锁定/解锁、关机/取消、断网/恢复，且不会真的锁键鼠、改路由或关机。

## 已知限制

- 只支持 Windows；学生端必须在已登录的交互式会话中运行。
- 教师端一次只预览一个学生；没有九宫格缩略图/广播屏幕。
- 没有键盘远程输入、文件分发、音频、考试锁屏、进程白名单。
- 断网依赖“教师端与学生端同一 /24 网段”；跨网段会拒绝执行。
- 屏幕推流是 JPEG，15 FPS 左右；更高帧率需要换 DXGI/硬件编码。
- 没有 TLS 和教师账号体系，适合受控机房局域网，不适合公网。

## 文件

```text
ClassroomManager/
├── protocol.py            # 长度前缀 + JSON 头 + 帧校验
├── winops.py              # 键鼠钩子、SendInput、路由、关机
├── student.py             # 无界面学生端
├── teacher.py             # 教师控制台
├── install_student.ps1    # 登录自启计划任务
├── uninstall_student.ps1
├── restore_network.ps1    # 崩溃后恢复默认路由
├── build_student.ps1
├── config.*.example.json
├── docs/
│   ├── teacher-console.png
│   └── threat-chain.png
├── tests/
│   ├── test_protocol.py
│   └── test_winops.py
└── tools/
    ├── simulate_classroom.py
    ├── detect_demo.ps1
    └── make_threat_diagram.py
```

## 排障

| 现象 | 检查 |
| --- | --- |
| 学生端不出现 | 计划任务是否运行；`%LOCALAPPDATA%\ClassroomAgent\agent.log`；令牌/端口/IP |
| 连接被拒绝 | 教师端防火墙入站 10062；`bind` 是否为 0.0.0.0；学生端是否连错网段 |
| 能看屏幕但不能锁键鼠 | 学生端是否以最高权限运行；是否在交互式会话；`agent.log` 里 `SetWindowsHookEx` 错误 |
| 断网后学生失联 | 教师端不在同一 /24；用 `restore_network.ps1` 恢复；重新部署时改同网段 |
| 关机没反应 | 计划任务权限、`allow_power`、Windows 策略；`shutdown.exe` 是否被禁用 |
| 远程鼠标只动不点 | 学生端被锁定时注入事件应带 INJECTED 标志；检查钩子回调是否把注入事件也吞了 |
| 预览黑屏 | 学生机锁屏/UAC 安全桌面；`ImageGrab` 无法捕获安全桌面，这是系统边界 |
