<div align="center">

# 麦块计时卡管家

**为麦块联机的 Minecraft Java 版计时卡服自动关服、暂停计费。**

[![CI](https://github.com/shortFisherman/minekuai-idle-stop/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shortFisherman/minekuai-idle-stop/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://github.com/shortFisherman/minekuai-idle-stop/blob/main/.github/workflows/ci.yml)
![Linux](https://img.shields.io/badge/Linux-systemd-334155?logo=linux&logoColor=white)
[![MIT](https://img.shields.io/badge/License-MIT-16836B)](LICENSE)

[停费规则](#停费规则) · [快速开始](#快速开始) · [保活与备份](#保活与备份) · [查看运行状态](#查看运行状态) · [常见问题](#常见问题)

</div>

把管家装在一台常开的 Linux VPS 上，平时照常在麦块面板开服。关掉自己的电脑后，VPS 仍会检查游戏服。账号模式可以同时管理多台实例，每台单独判断。

## 停费规则

**关服和暂停计费是两个操作。** 即使游戏服已经关了，计时卡也可能还在扣费。

| 离开时的情况 | 管家会做什么 | 通常还要等多久 |
| :--- | :--- | :--- |
| 玩家都走了，游戏服还开着 | 连续两次查到 0 人，复核后正常关服，确认停服再暂停计费 | 约 1～2 小时 |
| 手动关了服，忘了暂停计费 | 每天 05:00、17:00 查面板，发现停服仍扣费就等 5 分钟再确认 | 到下一次巡检，再加 5 分钟 |
| 已关服，也已暂停计费 | 跳过停费操作，下次开服后自动继续监控 | 无需通知管家 |

以上按下方账号配置和北京时间计算，假设网络和授权正常。**只开启人数监控无法处理第二种情况**，还需要启用计费巡检。

### 忘了关服时，为什么要等一两个小时？

假设每小时整点查询，最后一位玩家在 **20:10** 离开。

| 时间 | 检查结果 | 动作 |
| :--- | :--- | :--- |
| 21:00 | 游戏服返回 0 人 | 记第 1 次，继续运行 |
| 22:00 | 再次返回 0 人 | 核对游戏服仍在运行、计费周期未变，再查一次人数 |
| 复核通过后 | 仍为 0 人 | 正常关服 → 确认停服 → 暂停计费 → 确认停费 |

> [!IMPORTANT]
> **0 人**表示游戏服明确回复了人数。**无响应**也可能是网络故障。只要有一次查到有人或没收到回复，连续空服次数就会清零。

### 手动关服后，管家怎么知道还在扣费？

假设你在 **20:10** 手动关服，忘了暂停计费。人数查询收不到回复，管家会等到次日 **05:00** 查看麦块面板。如果面板显示已停服但仍在计费，管家会在 **05:05** 再查一次。

只有面板仍显示停服、计费周期未变、游戏服无响应，且没有备份或保活等任务占用时，管家才会暂停计费。如果你在这 5 分钟里重新开服，复核发现后就会跳过。

<details>
<summary><strong>哪些操作会访问麦块面板？</strong></summary>

每小时的人数查询直接使用 Minecraft 状态协议。计费巡检对整个账号读取一次列表，已暂停且有缓存地址的实例无需逐台查询。新实例、地址缺失或正在计费的实例会补查详情。关服复核、保活和冷备份也会按需查询面板。

巡检复用现有授权。可选的 [自动续登脚本](optional/renew.py) 需要单独配置 Playwright、浏览器运行账号和本机凭据。登录页连接失败时，至少等 30 分钟再试一次。密码提交后超时，下一轮只检查已有会话。要求验证码或明确拒绝时停止自动重试。

</details>

## 快速开始

需要一台使用 **systemd** 的 Linux VPS，能访问麦块面板和游戏服。游戏服需要开启多人游戏列表中的状态查询。以下以 Ubuntu 24.04 为例。按账号模式完成四步即可启用两种停费功能。保活和冷备份需要另外开启。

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

### 2. 选择管理范围

**管理整个账号**　用以下内容替换 `/etc/minekuai-stop/config.json`。每隔 3600 秒查询一次游戏服，连续 2 次返回 0 人才进入关服复核。每天两次的计费巡检也会刷新实例名单。

```json
{
  "scope": "account",
  "poll_seconds": 3600,
  "idle_samples": 2
}
```

**只管理一台**　按 [单实例配置示例](config.example.json) 填。实例 ID 是麦块控制台地址中 `/server/` 后的 8 位字符。联机地址和端口要填同一台服。第 4 步只启动人数监控，跳过账号巡检。

### 3. 授权并核对实例

在浏览器登录麦块，打开开发者工具，在「应用 → Cookie → https://minekuai.com」中找到 `Admin-Token`。在 VPS 上运行下面第一条命令，按提示将 Cookie 的值粘贴到隐藏输入框。这个值相当于账号的登录凭据。

```bash
sudo /opt/minekuai-stop/venv/bin/python /opt/minekuai-stop/authorize.py
sudo /opt/minekuai-stop/venv/bin/python /opt/minekuai-stop/monitor.py --check
```

`--check` 只读取状态。确认实例名单正确，再继续下一步。账号模式下可这样读结果：

| 字段 | 含义 |
| :--- | :--- |
| `billing_active` | `true` 正在计费，`false` 已暂停 |
| `online_players` | `0` 表示确认无人，`null` 表示没有人数结果。已暂停计费时会跳过人数查询 |

### 4. 启用自动停费

**启动人数监控。** 从这一步起，符合条件的空服会被自动关闭并暂停计费。

```bash
sudo systemctl enable --now minekuai-stop.service
systemctl is-active minekuai-stop.service
```

**账号模式再执行下面两行**，处理手动关服后忘记暂停计费的情况。

```bash
sudo systemctl enable --now minekuai-billing.timer
systemctl list-timers --all minekuai-billing.timer
```

第一组返回 `active`，第二组列出下次执行时间，说明监控已启动、巡检已排期。两者都会随 VPS 重启恢复。定时器按北京时间触发，命令输出可能使用 VPS 本地时区。

## 保活与备份

> [!IMPORTANT]
> 两项功能都会临时开启计费并消耗计时卡时长，均无需启动游戏服。

### 每 3 天保活一次

将账号配置改为下方内容，再执行 `sudo systemctl restart minekuai-stop.service`。每台实例暂停计费满 3 天后，管家会短暂开启计费，确认停服后立即暂停，并核对结果。

```json
{
  "scope": "account",
  "poll_seconds": 3600,
  "idle_samples": 2,
  "keepalive_days": 3
}
```

保活间隔可选 1～6 天。保活默认覆盖全部计时卡实例，可用 `keepalive_instances` 限定实例 ID。调整天数后，已有实例会在下次计划检查时采用新间隔。

### 每两周备份一次整服

按[冷备份指南](BACKUP.md)单独安装。每天 02:00 在 VPS 本地检查是否到期。默认每 7 天备份一次，改为 `14` 即每两周一次，`0` 暂停定时备份，仍可手动执行。

冷备份按每台实例最近一次成功归档日期计算。遇到用户已经开启计费时会跳过。对到期且已暂停计费的实例，管家会临时开启计费，确认停服后在面板打包整个服务器目录。VPS 下载并校验 ZIP，清理本次面板临时包并确认停费。**每台只保留 1 份**，新包校验通过才替换旧包，下载时需留出新旧两份的空间。

## 查看运行状态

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

本地摘要中的 `events` 列出近 48 小时确认的自动关服、暂停计费、备份、保活和会话续期事件。`[]` 表示没有记录到这些事件，`null` 表示无法读取。

## 可选日报

只用自动停费、三天保活和备份时，无需配置代码托管平台。需要在外部读取运行摘要时，可单独安装[日报组件](optional/reporting/README.md)。

- **GitHub 直连（默认）**。VPS 直接写入单独的 GitHub 私库，无需 Gitee 或同步工作流。
- **Gitee 中转**。VPS 访问 GitHub 不稳定时，先写入 Gitee 私库，再由 GitHub Actions 定时读取。同步可能延迟，查看时请核对采集时间。

主安装脚本不会启用日报或自动续期。[续期服务模板](optional/minekuai-session-renew.service)和[定时器](optional/minekuai-session-renew.timer)供已单独部署 `optional/renew.py` 的用户参考，依赖独立的浏览器环境和登录配置，不能仅复制两个单元就启用。

## 常见问题

需要查看面板此刻的计费状态时，重新运行第 3 步的 `--check`。需要立即执行账号巡检时，运行 `sudo systemctl start minekuai-billing.service`，符合条件的实例会被**实际暂停计费**。

| 遇到的情况 | 怎么处理 |
| :--- | :--- |
| 新开了一台服，想立即加入监控 | 把启动前检查命令中的 `--check` 换成 `--refresh-instances` |
| 想先观察空服判断 | 启动服务前运行 `sudo /opt/minekuai-stop/venv/bin/python /opt/minekuai-stop/monitor.py --dry-run`，按 Ctrl+C 退出 |
| 暂时不想自动关服 | `sudo systemctl stop minekuai-stop.service`，恢复时将 `stop` 换成 `start`。已启动的独立巡检可用 `sudo systemctl stop minekuai-billing.timer minekuai-billing.service` 停止 |
| 麦块会话失效 | 检查计费状态和续登日志，必要时重新授权并重启监控 |
| 更新程序 | 在新源码目录重新运行安装脚本。已启用冷备份时加上 `--cold-backup`。重启监控并核对定时器 |

## 许可

使用 [MIT 许可证](LICENSE)。麦块接口的早期实现参考了 [minekuai-qqbot](https://github.com/LookO-666/minekuai-qqbot)。
