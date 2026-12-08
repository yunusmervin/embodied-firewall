# 具身防火墙

目标是在真实 RK3588 网关上实现 WSL 仿真机器狗和业务中心之间的身份鉴权、加密通信、指令控制和审计。当前仓库包含 G0 工程管理与环境验收工具。阶段进度见 [任务账本](TASKS.md)。

## 运行 G0 检查

需要 Linux 或 WSL、Bash、Git 及 Python 3.10 以上。从仓库根目录执行：

```bash
harness/scripts/preflight.sh
harness/scripts/status.sh
harness/scripts/run_task.sh --plan PRJ-004
harness/scripts/test_all.sh
```

- `preflight.sh` 输出本机环境基线，缺失的可选组件显示为缺失。提供已授权目标后可运行 `preflight.sh --rk-host ALIAS`，或附加 `--rk-user USER --rk-port PORT`。使用现有 SSH 配置、已验证主机密钥与非交互认证。
- `status.sh --write` 根据卡片刷新账本，`status.sh --graph` 输出完整依赖图。
- `run_task.sh TASK-ID` 执行已注册的本地验收命令。后续安装部署由对应任务接入，脚本不会执行卡片内任意文本。
- `test_all.sh` 执行当前阶段已接入的 G0 验收。
- `collect_evidence.sh LABEL COMMAND [ARG...]` 保存原始输出及退出码到本地忽略目录。共享证据前应脱敏。

入口脚本均支持 `--help`。部署、启动和停止演示的命令由 P5 实现。
