---
created: 2026-12-22 21:45
updated: 2026-12-22 22:19
---
# APP 如何判断设备为手机或平板

## 一、概述

- **iOS：优先用 `UIDevice` / `userInterfaceIdiom` 判 iPad；机器型号字符串是备选**
- **Android：没有系统直接给“是不是平板”布尔值，常用 dp 尺寸 / 物理英寸 / 配置资源限定符判断，折叠屏、大屏手机会有边界问题**
- **跨端（Flutter、MAUI、Ionic）：框架封装好的设备类型 API**
- **Web：UA + 视口/屏幕尺寸，只能近似**

## 二、iOS（Swift / Objective‑C）

`UIDevice.current.userInterfaceIdiom` 是标准方式：

```
import UIKit
let isPad = UIDevice.current.userInterfaceIdiom == .pad
```

这个在 iPad（包括 iPadOS、多窗口、兼容模式）一般都可靠[GitHub](https://patch-diff.githubusercontent.com/anatoliyv/AssistantKit?f_link_type=f_linkinlinenote&flow_extra=eyJpbmxpbmVfZGlzcGxheV9wb3NpdGlvbiI6MCwiZG9jX3Bvc2l0aW9uIjowLCJkb2NfaWQiOiIyYTUzMTM0MDdmNjkwOGIwLWU2NWYyZjViNWJmNWY2NDEifQ%3D%3D)。

备选：读取 `uname` 获取硬件标识（如 `iPad14,5`），维护机型列表；缺点是新 iPad 出来就要更新列表。

注意：iPhone App 在 iPad 上以兼容模式运行时，`userInterfaceIdiom` 依然可能是 `.phone`。

## 三、Android

Android 没有一个直接 `isTablet()` 系统 API。

### 方式 1：Configuration 屏幕布局（传统）

```
val config = resources.configuration
val isTablet = (config.screenLayout and Configuration.SCREENLAYOUT_SIZE_MASK) >= Configuration.SCREENLAYOUT_SIZE_LARGE
```

含义：`large` / `xlarge` 通常是大屏设备；但现在很多大屏手机、折叠屏也会报 large，不能 100% 等于平板[Android De...](https://developer.android.google.cn/topic/architecture/views/resources/providing-resources-views?f_link_type=f_linkinlinenote&flow_extra=eyJpbmxpbmVfZGlzcGxheV9wb3NpdGlvbiI6MCwiZG9jX3Bvc2l0aW9uIjowLCJkb2NfaWQiOiJkMzMzNDRmYmMwZmRiNDRhLTYwODhkOTMwMGE5ZTY0ZWMifQ%3D%3D&hl=id)。

### 方式 2：计算物理屏幕尺寸（更贴近定义）

Android 兼容性文档一般把平板定义为物理对角线约 7～18 英寸；但厂商可自定义形态，折叠屏、可变形设备容易误判[Android Op...](https://source.android.google.cn/docs/compatibility/10/android-10-cdd?f_link_type=f_linkinlinenote&flow_extra=eyJpbmxpbmVfZGlzcGxheV9wb3NpdGlvbiI6MCwiZG9jX3Bvc2l0aW9uIjowLCJkb2NfaWQiOiI3OTRiN2NjMDdmNTNmN2E4LTQ2NWRkMzc1OWY2M2QzOTIifQ%3D%3D)。 思路：拿到 DisplayMetrics → 算物理宽高英寸 → 阈值判断。

### 方式 3：dp 尺寸判断

用最小宽度 `smallestWidth`（sw），比如 `>=600dp` 是业界很常用的经验阈值，适合 UI 布局区分，不是严格硬件判定。

### 方式 4：资源限定符

布局放在 `layout-sw600dp`，系统自动选；适合 UI，不是代码判断设备身份。

## 四、跨平台框架

- **Flutter**：`MediaQuery` 拿 `size` / `devicePixelRatio` 计算，或第三方 `device_info_plus` 读取设备信息；没有内置“平板”标志。
- **.NET MAUI**：`DeviceInfo.Current.Idiom == DeviceIdiom.Tablet`[Microsoft ...](https://learn.microsoft.com/zh-tw/dotnet/maui/platform-integration/device/information?f_link_type=f_linkinlinenote&flow_extra=eyJpbmxpbmVfZGlzcGxheV9wb3NpdGlvbiI6MCwiZG9jX3Bvc2l0aW9uIjowLCJkb2NfaWQiOiI0NGE3ZjhiYjc1N2FiODU4LTA3MmNmM2ViMjU5MThkNDMifQ%3D%3D&view=net-maui-10.0)。
- **Ionic / Capacitor**：`isPlatform('ipad')`、`isPlatform('tablet')` 等封装好的判断[Ionic Fram...](https://ionicframework.com/docs/react/platform?f_link_type=f_linkinlinenote&flow_extra=eyJpbmxpbmVfZGlzcGxheV9wb3NpdGlvbiI6MCwiZG9jX3Bvc2l0aW9uIjowLCJkb2NfaWQiOiIxM2FhY2Y4YmJmMmJjZDliLTJiMjlmNWYxZjlmYTkyMjMifQ%3D%3D)。

## 五、Web / H5

- `navigator.userAgent` 匹配 `iPad`（iOS）；但新版 Safari 可能 UA 伪装。
- 结合 `window.screen`、`window.innerWidth`、`devicePixelRatio` 估算尺寸。
- 局限：横屏、折叠屏、桌面浏览器会误判，只能做渐进增强，不要强校验。

## 六、常见坑

1. 折叠屏：展开很大，但本质是手机；单纯按尺寸会误判。
2. iPad 上跑 iPhone 应用：idiom 可能返回 phone。
3. Android 厂商定制：屏幕尺寸、dp、screenLayout 不一定完全对齐预期。
4. 模拟器：返回的值不一定和真实设备一致。

## 七、选型建议

- 只是布局适配：Android 用 `smallestWidth`、iOS 用 `userInterfaceIdiom`。
- 业务逻辑必须区分硬件形态：iOS 优先 `userInterfaceIdiom`；Android 组合「最小宽度 + 物理尺寸 + 设备型号白名单」，并接受边界误判风险。
- 统计/上报：尽量同时上报尺寸、idiom、机型，而不是只传一个布尔“是否平板”。