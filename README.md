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

## P1 本地工具链与仿真验收

```bash
uv venv --python /usr/bin/python3 .venv
uv pip install --python .venv/bin/python -r configs/dev-requirements.txt
harness/acceptance/check_toolchain.sh

docker build -f simulation/Dockerfile --target ros -t embodied-firewall/simulation:ros simulation
harness/acceptance/check_simulation.sh ros
docker build -f simulation/Dockerfile --target gazebo -t embodied-firewall/simulation:gazebo simulation
harness/acceptance/check_simulation.sh gazebo
harness/acceptance/check_simulation.sh model
harness/acceptance/check_simulation.sh controls
```

容器使用 ROS 2 Lyrical 与 Gazebo Jetty，不发布宿主端口。板卡运行时与双向网络诊断命令见 ENV-003、ENV-008 任务卡。临时运行时测试默认只监听板卡回环地址，双向诊断使用两端直接 TCP 连接。

## RViz 图形演示

在 Windows 的 WSLg 环境中，先按上一节构建 Gazebo 镜像，再运行：

```bash
simulation/gui/start.sh --play
```

RViz 显示 Unitree 官方 Go2 和仓库场景，后端 Gazebo 提供里程计与关节状态，**Unitree Go2 controls** 窗口提供 **Stand**、**Play demo**、**Stop** 和实时位置及速度。`--play` 在收到仿真状态后先演示一次站立、直行、转向和停止。省略该参数时可手动操作。关闭控制窗口会一起停止演示进程，后台容器也可用 `docker stop efw-gazebo-demo` 停止。

启动时校验并缓存官方模型。使用 `--gazebo` 可打开原 Gazebo 图形窗口，`--simple` 可切换简化四足模型。官方 Go2 验收命令为 `harness/acceptance/check_simulation.sh go2`。[模型来源及仿真范围](simulation/models/README.md)

## G2 真板闭环复测

准备已授权的 RK3588 SSH 主机和局域网入站规则，构建上一节 Gazebo 镜像，并安装项目虚拟环境中的依赖。运行：

```bash
.venv/bin/python -m pytest -q tests/unit tests/integration
harness/acceptance/check_hil.sh --rk-host HOST \
  --rk-identity ~/.ssh/embodied_firewall_rk3588
```

验收会启动回环 FastAPI、短时 ARM64 网关和官方 Go2 隔离容器，通过网关执行站立、状态、移动和停止，最后释放临时进程。中心到板卡的实验回连使用 TCP 48438，其他监听端口自动分配。P2 明文链路只用于受控实验。[协议](protocols/README.md) · [G2 验收](harness/reports/G2-acceptance.md)

## G3 安全闭环

向 G2 的真板复测命令添加 `--secure`，即可验证两段 TLS 1.3 mTLS、策略拒绝与审计。实验 CA、证书登记和部署边界见 [安全闭环手册](docs/deployment/secure-hil.md)。

## G4 管理中心

管理中心通过本机浏览器提供设备注册与禁用、公开证书轮换与撤销、网关策略发布及回滚、仿真命令与安全审计。操作员和管理员使用各自的令牌。复测命令、启动参数和证书责任范围见 [管理中心手册](docs/deployment/management-center.md)。
