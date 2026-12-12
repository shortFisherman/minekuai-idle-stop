<div align="center">

# 麦块计时卡管家

**退出游戏后自动关服，手动关服后也能查漏停费。**

[![CI](https://github.com/shortFisherman/minekuai-idle-stop/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shortFisherman/minekuai-idle-stop/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://github.com/shortFisherman/minekuai-idle-stop/blob/main/.github/workflows/ci.yml)
![Linux](https://img.shields.io/badge/Linux-systemd-334155?logo=linux&logoColor=white)
[![MIT](https://img.shields.io/badge/License-MIT-16836B)](LICENSE)

[工作原理](#工作原理) · [快速开始](#快速开始) · [计费巡检](#启用计费巡检) · [保活与备份](#保活与备份) · [运维指南](#运维指南)

</div>

在 Linux VPS 上管理麦块联机的 **Minecraft Java 版计时卡服**。照常在面板开服，玩完可以直接关电脑。账号模式按实例分别记录人数、计费和备份进度。

## 工作原理

| 你遇到的情况 | 程序如何处理 | 推荐配置 · 北京时间 |
| :--- | :--- | :--- |
| 最后一位玩家离开了 | 连续两次查到 0 人，复核后正常关服，确认停服再暂停计费 | 每小时查一次人数 |
| 已经关服，忘了点暂停计费 | 读取计时卡列表，发现停服仍计费时等待 5 分钟再复核 | 每天 05:00、17:00 |
| 新建或删除了实例 | 更新账号名单，新实例自动加入后续人数检查 | 随计费巡检刷新 |
| 很久没玩，想保留实例 | 按最后一次停费记录计算，短暂开计费，确认后立即暂停 | 可选，示例为 3 天 |
| 需要完整存档 | 在停服状态打包整服文件，校验新 ZIP 后替换旧档 | 每天 02:00 检查，间隔可调 |

### 两条停费路径

```mermaid
flowchart TD
    game["每小时 · 查询游戏人数"] --> zero{"连续两次为 0 人？"}
    zero -->|是| verify["核对计费周期和实时人数"]
    verify -->|同一周期且仍为 0 人| stop["请求正常关服"]
    stop -->|确认已停服| pause["暂停计费并读取结果"]
    zero -->|有人或无响应| reset["清空连续空服记录"]

    panel["05:00 / 17:00 · 核对全账号"] --> list["刷新名单并记录计费状态"]
    list -->|正在计费且面板显示停服| wait["等待 5 分钟"]
    wait --> check{"仍停服、同一计费周期且无任务占用？"}
    check -->|是，游戏服也无响应| pause
    check -->|状态变化或无法确认| skip["跳过本次操作"]

    classDef source fill:#e0ecff,stroke:#5682c2,color:#163768
    classDef action fill:#dcfce7,stroke:#34a577,color:#14532d
    classDef guard fill:#fff1d5,stroke:#c38b30,color:#754309
    class game,panel source
    class pause,stop action
    class verify,check,wait guard
```

> [!IMPORTANT]
> **无响应和 0 人是两种结果。** 游戏服无响应时，人数检查会清空空服记录。只有面板明确显示停服，计费巡检才会进入五分钟复核。游戏服仍有响应、正在启动、计费周期改变或有备份及保活任务占用时，巡检会跳过停费。

按上面的配置，持续在线的空服通常在最后一位玩家离开后约 **1～2 小时**关停。手动关服漏点暂停时，正常情况下要等到下一轮巡检，最长约 **12 小时加 5 分钟**。网络中断、授权失效或面板状态不明会延长等待时间。

<details>
<summary><strong>哪些操作会访问麦块面板？</strong></summary>

每小时的人数查询直接使用 Minecraft 状态协议。计费巡检对整个账号读取一次列表，已暂停且有缓存地址的实例无需逐台查询。新实例、地址缺失或正在计费的实例会补查详情。关服复核、保活和冷备份也会按需查询面板。

巡检复用现有授权。可选的 [自动续登脚本](optional/renew.py) 需要单独配置 Playwright、浏览器运行账号和本机凭据。登录页连接失败时，至少等 30 分钟再试一次。密码提交后超时，下一轮只检查已有会话。要求验证码或明确拒绝时停止自动重试。

</details>

## 快速开始

需要一台使用 **systemd** 的 Linux VPS，能访问麦块面板和游戏服。游戏服需要开启多人游戏列表中的状态查询。以下以 Ubuntu 24.04 为例。

### 1. 安装

```bash
sudo apt install git python3 python3-venv
git clone https://github.com/shortFisherman/minekuai-idle-stop.git
cd minekuai-idle-stop
sudo bash install.sh
sudoedit /etc/minekuai-stop/config.json
```

<details>
<summary>VPS 连不上 GitHub 或 PyPI</summary>

在能联网的电脑上下载仓库源码，在源码目录下载依赖。

```bash
python -m pip download --only-binary=:all: --platform any -r requirements.txt -d wheelhouse
```

将源码和 `wheelhouse` 一起上传到 VPS。在 VPS 的源码目录执行安装，再继续配置。

```bash
sudo env WHEEL_DIR="$PWD/wheelhouse" bash install.sh
sudoedit /etc/minekuai-stop/config.json
```

</details>

### 2. 配置实例

把 `/etc/minekuai-stop/config.json` 改成下面这样，即可按推荐的节奏监控账号下所有计时卡实例。

```json
{
  "scope": "account",
  "poll_seconds": 3600,
  "idle_samples": 2
}
```

只想管一台服时，按 [单实例配置示例](config.example.json) 填。实例 ID 是麦块控制台地址中 `/server/` 后的 8 位字符。联机地址和端口要填同一台服。

### 3. 授权、检查并启动

在浏览器登录麦块，打开开发者工具，在「应用 → Cookie → https://minekuai.com」中找到 `Admin-Token`。在 VPS 上运行下面第一条命令，按提示将 Cookie 的值粘贴到隐藏输入框。这个值相当于账号的登录凭据。

```bash
sudo /opt/minekuai-stop/venv/bin/python /opt/minekuai-stop/authorize.py
sudo /opt/minekuai-stop/venv/bin/python /opt/minekuai-stop/monitor.py --check
sudo systemctl enable --now minekuai-stop.service
```

`--check` 会显示实例的计费和人数检查结果。确认识别到了要监控的实例，再启用服务。VPS 重启后，监控也会自动启动。

### 启用计费巡检

账号模式下，完成上面的安装和授权后，再启用独立的巡检定时器。单实例配置只管理指定游戏服，不启用全账号巡检。

```bash
sudo systemctl enable --now minekuai-billing.timer
systemctl list-timers minekuai-billing.timer
```

每天北京时间 **05:00、17:00** 运行。两次复核之间会释放实例锁，其他实例仍可正常工作。电脑关机不影响 VPS。VPS 错过执行时间后，持久化定时器会在恢复时尝试补跑。

> [!TIP]
> `monitor.py --check` 只读取状态。要立即执行一次真实巡检，可运行 `sudo systemctl start minekuai-billing.service`。符合条件的已停服实例会被暂停计费。

## 保活与备份

| | 计时卡保活 | 整服冷备份 |
| :--- | :--- | :--- |
| 启用 | 在账号配置中加入 `"keepalive_days": 3`，重启监控 | 按 [冷备份指南](BACKUP.md) 安装 |
| 周期 | 1～6 天，根据实际停费记录重新计算 | 默认 7 天，填 `14` 改为两周，填 `0` 暂停新定时备份 |
| 执行 | 短暂开启计费，核对停服状态后立即暂停 | 先确认已停服，再由麦块打包，VPS 下载并校验 |
| 收尾 | 确认计费已暂停 | 每台保留 1 份，清理面板临时 ZIP 并核对停费 |

保活默认覆盖全部计时卡实例，可用 `keepalive_instances` 限定实例 ID。调整天数后，已有实例会在下次计划检查时采用新间隔。

冷备份按每台实例最近一次成功归档日期计算。遇到用户已经开启计费时会跳过。下载期间需要足够空间同时存放新旧两份 ZIP。支持分盘存放、手动备份和恢复，详见 [整服冷备份说明](BACKUP.md)。

## 运维指南

```bash
sudo systemctl status minekuai-stop.service
sudo /opt/minekuai-stop/venv/bin/python /opt/minekuai-stop/status.py
sudo journalctl -u minekuai-stop.service -u minekuai-billing.service -n 50 --no-pager
```

`status.py` 读取 VPS 本地记录。每台实例用 ID 末四位区分。查看计费状态时同时看 **核对时间**，避免把早上采集的结果当成当前状态。

| 字段 | 含义 |
| :--- | :--- |
| `billing_status` | `paused` 已暂停 · `active` 正在计费 · `unknown` 未确认 |
| `billing_checked_at` | 最近一次巡检读取计费列表的时间。首次巡检前为空 |
| `pending_billing` | 尚待确认的关服、保活或冷备份计费操作 |
| `backup_date` | 最近一份通过校验且文件仍在的归档日期 |

<details>
<summary><strong>常用操作与故障排查</strong></summary>

| 遇到的情况 | 怎么处理 |
| :--- | :--- |
| 新开了一台服，想立即加入监控 | 把启动前检查命令中的 `--check` 换成 `--refresh-instances` |
| 想先观察空服判断 | 启动服务前运行 `monitor.py --dry-run`，按 Ctrl+C 退出 |
| 暂时不想自动关服 | `sudo systemctl stop minekuai-stop.service`，恢复时将 `stop` 换成 `start`。已启动的独立巡检可用 `sudo systemctl stop minekuai-billing.service` 停止 |
| 麦块会话失效 | 检查计费状态和续登日志，必要时重新授权并重启监控 |
| 更新程序 | 在新源码目录重新运行安装脚本。已启用冷备份时加上 `--cold-backup`。重启监控并核对定时器 |

</details>

## 许可

使用 [MIT 许可证](LICENSE)。麦块接口的早期实现参考了 [minekuai-qqbot](https://github.com/LookO-666/minekuai-qqbot)。
