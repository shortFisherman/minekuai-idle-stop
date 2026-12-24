# 可选日报

本组件把本地状态整理为私有仓库根目录的 `status.json`，供有权限的读者或定时任务使用。它不创建聊天任务，也不发送消息。停用日报不影响主程序。以下命令在完成主程序安装的 Linux 主机上执行，使用 systemd、Python 3.12、Git 和 OpenSSH。时间均为北京时间。

| 方式 | VPS 写入 | 其他要求 |
| --- | --- | --- |
| [GitHub 直连](github.example.conf)（默认） | GitHub 私库，SSH 443 | 无需 Actions |
| [Gitee 中转](gitee.example.conf) | Gitee 私库，SSH 22 | GitHub 私库运行定时同步 |

## 1. 准备仓库和密钥

创建专用**私有**仓库，用 README 初始化 `main` 分支。直连只需 GitHub，中转需两个私库。请确认仓库可见性，脚本通过 Git SSH 上传，无法识别仓库是否公开。不要把运行数据、密钥或本机配置放在本项目中。摘要保留实例末四位、时间、计费、备份和服务状态，仍有隐私风险。

在项目根目录执行以下命令。安装会更新同名服务和脚本，旧部署请先备份并暂停日报定时器。已有密钥时复用或另选文件，勿覆盖。

```bash
sudo bash optional/reporting/install.sh
sudo ssh-keygen -t ed25519 -N '' -f /etc/minekuai-report/write-key
sudo cat /etc/minekuai-report/write-key.pub
```

- 直连时把公钥添加到目标 GitHub 私库的 Deploy keys，允许写入。
- 中转时 Gitee 部署公钥只能读取。建议为单独的日报账号添加个人公钥，仅授予它目标仓库的写权限。个人密钥可访问该账号有权访问的其他仓库。

选一份配置模板，把 `OWNER/REPOSITORY` 改为 **VPS 写入目标**的仓库路径，不带域名和 `.git`。中转时将下方文件名换成 `gitee.example.conf`。

```bash
sudo install -m 600 optional/reporting/github.example.conf /etc/minekuai-report/report.conf
sudoedit /etc/minekuai-report/report.conf
sudoedit /etc/minekuai-report/known_hosts
```

在 known_hosts 中填入经独立核实的主机公钥。直连的主机字段为 `[ssh.github.com]:443`，中转为 `gitee.com`。可用 `ssh-keyscan -t ed25519 -p 443 ssh.github.com` 或 `ssh-keyscan -t ed25519 gitee.com` 采集候选行，先用 `ssh-keygen -lf 文件名` 对照平台公布的指纹，确认一致后再使用。私钥留在 VPS。

## 2. 验证后启用

```bash
sudo systemctl start minekuai-report.service
sudo systemctl start minekuai-report-publish.service
sudo journalctl -u minekuai-report-publish.service -n 15 --no-pager
```

确认目标私库根目录出现 `status.json`，检查 `availability` 为 `available` 且 `summary.read_at` 为本次采集时间。验证后再运行：

```bash
sudo systemctl enable --now minekuai-report.timer minekuai-report-publish.timer
```

采集每 15 分钟运行，上传拒绝超过 40 分钟的本地快照。00:45、02:30、05:30 推送，04:00、08:00、12:00 按上次成功时间补传。每日事件窗口最多回看 48 小时。直连到此完成。

## 3. 仅 Gitee 中转需要

在独立的 GitHub **日报私库**中配置，勿放入本项目的工作流目录。

1. 为 GitHub Actions 单独生成一对 SSH 密钥。公钥添加到 Gitee 日报仓库的只读部署公钥。私钥完整内容存为 GitHub Actions 仓库 Secret `GITEE_READ_KEY`，不可复用 VPS 写入密钥。
2. 设置 Actions 仓库变量 `GITEE_REPOSITORY` 为 Gitee 的 `OWNER/REPOSITORY`。核对模板中固定的 Gitee 主机公钥，若平台更换密钥，核实后更新。
3. 将 [check_summary.py](check_summary.py) 复制到该 GitHub 私库根目录，将 [gitee-sync.yml](gitee-sync.yml) 复制为 `.github/workflows/gitee-sync.yml`。确认允许工作流写入 main。首次无需创建空 JSON 文件。
4. 待 Gitee 有当日有效摘要后，在 Actions 手动运行一次，核对两个私库的 `status.json`。计划同步时间为 00:57、02:41、04:17、05:39、08:13、12:13。排队可能延迟，请按实际采集时间判断数据时效。

当日已同步且没有更新时跳过。首次或新增数据须为当天六小时内的摘要。失败时保留原文件。GitHub 下载的 Gitee 仓库仅用来提取摘要，不执行其中的脚本。

## 切换与停用

```bash
sudo systemctl disable --now minekuai-report-publish.timer minekuai-report.timer
```

等当前上传结束。切换时先停用旧中转工作流，避免两个写入方竞争。更换 report.conf、write-key 和 known_hosts，再按上文验证和启用。成功记录按平台和仓库分开保存。永久停用时撤销相关密钥和 Secret。不要停用主程序、计费或备份定时器。
