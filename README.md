# Earphone EQ Customizer

一款面向 Windows 10/11 的**通用蓝牙耳机全局 10 段 EQ & 3D 声场调音台**，底层基于零延迟 [Equalizer APO](https://sourceforge.net/projects/equalizerapo/) 驱动引擎。

- 自动识别电脑上已配对/已连接的**任意蓝牙耳机**（直接以你的 Windows 蓝牙设备名称命名，如 `WH-1000XM3`、`AirPods Pro`、`Bose QC` 等，也可选支持 USB 耳机）。
- 基于 Windows 音频端点 **GUID (`Device: {guid}`)** 实现严格多设备隔离——中文名、特殊字符、Emoji 蓝牙名都能 100% 精准匹配，**不同耳机自动走各自专属调音，电脑外放扬声器零干扰**。
- 安装一次后**无需开机自启调音台窗口**，Equalizer APO 会随 Windows 音频服务自动在后台零延迟生效。

---

## 核心功能

- **真实蓝牙设备名动态识别**：无需硬编码型号，连上新耳机自动新建专属配置页。
- **双层无感自动切换**：底层音效随连接设备自动分流；调音台界面实时监听 Windows 默认播放设备，换耳机 1 秒多自动跟切。
- **10 段高精度工作室推子 + 实时频响曲线**：拖动实时变声、滚轮 ±0.5 dB 微调、双击归零；采用分频段独立 Q 值（31Hz 宽 Q 深潜 + 125/250Hz 窄刀去闷）。
- **零延迟 Mid/Side 3D 声场引擎**：内置 `关闭 / 自然立体 / 全景立体 / IMAX超宽` 四档，人声与超低音稳锁正中、乐器向两侧撑开，并附带 `10.5 kHz` 柔和去沙沙底噪滤波。
- **5 套通用预设 + 自定义预设保存**：
  1. `全能均衡通透版`
  2. `深夜毒人声版`
  3. `燃向电音 / 重低音版`
  4. `头戴降噪去闷版`
  5. `原声直通 (AB 对比)`
- **智能响度防爆音 + 音量补偿**：按真实音乐频谱能量自动计算安全余量，并配有 `音量补偿 － / ＋`。
- **一键绑定 / 免重启音频服务 / `-22 dB` 音效验真**。

---

## 安装与使用（推荐）

1. 前往 [Releases](../../releases) 下载并运行 **`EarphoneEQCustomizer-Setup-v1.0.0.exe`**（安装包已内置主程序与 `Equalizer APO 1.4.2` 组件）。
2. 安装完成后勾选打开 **Equalizer APO Device Selector**，在 `Playback devices` 中勾选你的蓝牙耳机（推荐选中该行 → 勾选 `Troubleshooting options` → 安装模式选 **`Install as SFX/EFX`**），点 **OK**。
3. 回到 **Earphone EQ Customizer**，点击右下角 **「重启音频服务」**（无需重启电脑），右上角变为绿灯 **「已连接 · 全局音效生效中」** 后即可点 **「音效验真 (-22dB)」** 验证并开始调音。
4. 调好预设后**可以直接关闭窗口**，以后每次开机连耳机自动生效。

> **小提示**：Equalizer APO `DeviceSelector.exe` 需要以 `C:\Program Files\EqualizerAPO` 为工作目录启动，请使用本软件内的「打开耳机绑定器」按钮或安装器完成页面启动，可避免 `no Qt platform plugin` 报错。

---

## 从源码构建

环境要求：Windows 10/11、Python 3.10+、`pyinstaller`、可选 [Inno Setup 6](https://jrsoftware.org/isinfo.php)（用于生成安装包）。

```powershell
# 1. 下载 EqualizerAPO-x64-1.4.2.exe 放到 redist\ 目录
# 2. 运行一键构建脚本
.\build.ps1
```

构建产物：
- 绿色单文件程序：`dist\EarphoneEQCustomizer.exe`
- Windows 完整安装包：`release\EarphoneEQCustomizer-Setup-v1.0.0.exe`

---

## 配置存储位置

- 用户预设与设备配置：`%LOCALAPPDATA%\EarphoneEQCustomizer\state.json`
- 实时生成的 Equalizer APO 规则：`C:\Program Files\EqualizerAPO\config\earphone_eq_customizer.txt`

---

## 致谢与许可

- 本项目基于 [MIT License](./LICENSE) 开源。
- 底层音频处理依赖开源组件 [Equalizer APO](https://sourceforge.net/projects/equalizerapo/)（GPLv2）。
