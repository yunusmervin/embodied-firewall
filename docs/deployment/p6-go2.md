# Go2 真机部署与回滚

| 节点 | 启动入口 | 部署前核对 |
| --- | --- | --- |
| 业务中心 | `python -m cloud.backend.hil --robot-id go2-real` | TLS 1.3 服务证书及网关绑定登记，使用独立业务 API 凭据。准备可从 RK3588 到达的监听端口 |
| RK3588 | `python3 -m gateway.transport.service --robot-id go2-real --onboard-key <板上签名私钥> --jetson-signers <回执公钥信任文件>` | 使用独立网关证书。指定板内源地址 `--listen-ip 192.168.123.99`、目标 `--robot-ip 192.168.123.18` 和业务中心地址。策略只放行 `status` |
| Jetson | `python3 -m robot.go2_service --bind 192.168.123.18 --gateway 192.168.123.99` | 指定 `--tools` 为现场 GO2TOOLS 部署目录，`--interface eth0`，配置回执私钥 `--key`、板卡公钥信任文件 `--gateway-signers` 与可写 `--ledger` |

机内链路使用 OpenSSH Ed25519 消息签名。每台设备本地生成私钥（0600），通过固定 SSH 主机指纹的部署通道交换公钥。信任文件采用 OpenSSH allowed_signers 格式，动作签发者名称为 gateway，执行回执签发者为 jetson。业务中心凭据独立。沿用 Jetson 已安装的 GO2TOOLS，启动前核验状态与位姿工具以及 Python 环境。机内监听不绑定通配地址。首次部署使用临时工作目录和前台进程，不启用开机自启动。临时演示启动器通过已认证 SSH 测量 Jetson 相对 RK3588 的时钟偏移，并每 5 秒刷新会话内的请求验收时钟；不修改设备系统时间，也不放宽 6 秒截止窗口。固定部署应同步设备时钟或显式配置经核验的偏移。

前视源由 Jetson 在回环地址提供。经已核验主机密钥的 SSH 跳转建立 WSL 本地转发，将本地端口映射到 Jetson `127.0.0.1:8001`。在业务中心使用 `python -m robot.go2_camera --url http://127.0.0.1:<转发端口>/stream.mjpg --output <私有工作目录>/go2.jpg` 更新最新帧，并加 `--go2-camera-frame <同一文件>`。临时双模式启动器监视转发和采集进程，退出后每秒重建一次；页面保留管理员会话并自动重试 API 与摄像头请求。画面接口通过现有 Dashboard 身份验证。关闭采集后旧帧在三秒后失效。

验收从 `harness/acceptance/check_go2_deploy.sh` 的工作区预检开始。实机检查业务中心直连 TLS、Jetson 监听、状态回传和相机帧。通过业务侧探测专用执行端口，并分别核实原有 Go2 服务和 DDS 的隔离。运动预留给独立授权和现场验收。

回滚时先停止业务中心的真机入口和相机采集，再退出 RK3588 网关、Jetson 执行进程及临时转发，核查对应监听均已关闭。删除本次专用工作目录中的密钥、证书、数据库和相机缓存。可通过 `deployment/lab.sh screen` 恢复原有仿真演示。

## 现场监督移动验收

直接调用底层 go2_live 模块时默认只读。仅受监督的真机验收会话显式选择 `go2_live --posture --motion`。该入口为业务中心、RK3588 和 Jetson 同时打开固定动作白名单，管理员可操作前进或后退 0.5 米、原地左右转 15° 和停止。验收前核实遥控接管、物理急停及原有入口的访问隔离。启动新版会话不会自动执行动作。

停止请求与移动回执独立处理。Jetson 的状态、位姿、姿态和固定运动共用同一执行锁，网关也在固定运动期间暂停后台只读采样，避免排队请求超过签名截止时间；活动运动期间停止仍走独立取消路径。每次固定运动先确认站立静止，再调用 SDK StopMove 并检查应答，随后重新读取新鲜状态与状态标记，最后仅调用一次 GO2TOOLS 相对运动；停滞或未知结果不会自动重试。空闲时停止直接调用 SDK；中断活动动作时先设置 GO2TOOLS 取消标志，再请求 SDK 停止。链路中断也触发机内停止请求。动作成功要求 GO2TOOLS 返回最终状态和停止应答，并单独读到静止。签名回执及 Jetson、RK3588 日志保留预停止确认、实际状态标记、有限位移/角度测量和最终静止状态，供三端请求 ID 对照。确认现场安全、遥测静止后，管理员可通过已授权的 resume_motion 接口恢复，Dashboard 无自动复位。

在已配置实验室环境的 WSL 仓库根目录启动管理员实机演示。使用已核实的 Jetson 主机指纹及现场 SDK 目录，密码由终端提示输入。

```bash
source configs/lab.env.example
.venv/bin/python -m harness.acceptance.go2_live --posture --motion --local-app-uid 65534 \
  --board "$EFW_RK_HOST" --board-identity "$EFW_RK_IDENTITY" \
  --board-known-hosts configs/local/rk3588_known_hosts \
  --jetson-fingerprint "$JETSON_FINGERPRINT" --tools "$JETSON_GO2TOOLS_DIR"
```

先核对管理员、上联 TLS、真狗摄像头和独立遥测；再核对已批准动作的请求 ID、网关决策和执行结果。默认会同时启动仿真和真机。在已登录的大屏中，通过「设备与仿真」下拉框切换，两套会话分别维护策略、指令、审计和令牌。选择仿真可查看 RViz，选择真机可查看前视摄像头。刷新保留当前场景。仿真网关通过临时 SSH 回环转发连接业务中心（默认端口 48439），两端仍验证 TLS 证书。关闭演示窗口会结束两套会话。仅使用真机时追加 `--no-with-simulation`，仅使用仿真时运行 `deployment/lab.sh screen`。

## 普通应用与密钥管理

第二个演示调用者在 RK3588 本地以非特权 UID 运行 examples/go2_local_app.py。Unix 套接字通过 SO_PEERCRED 确定调用者，策略主体为 uid-<UID>，默认示例仅授权 status。以登记 UID 执行 `python3 go2_local_app.py status` 查看状态，`python3 go2_local_app.py verify_forward` 核对越权拒绝。演示所用 nobody UID 为共享身份；正式部署须为应用分配独立 UID。Jetson 本地普通进程的 DDS 权限仍需单独限制。

动作签名覆盖调用者、设备、动作、固定运动参数、截止时间及请求编号。回执签名覆盖请求摘要与执行结果。两种签名使用不同的 SSH 签名命名空间。依赖两端 ssh-keygen 支持 -Y sign/verify。临时会话分别生成两把新密钥，旧会话退出后撤下旧信任文件；旧签名不能在新会话验过。使用固定密钥部署时，先暂停业务签发并等待在途请求结束，在各节点生成替换密钥，用 `ssh-keygen -lf <公钥文件>` 核对指纹，经可信部署通道替换对端信任文件并重启。撤销时停用对应入口并删除旧公钥信任条目；先以状态查询验证，再开放动作。回滚须保留控制停用状态，直至目标版本完成授权验证。

在 Jetson 上，正式隔离需为执行服务分配独立受限账户，将控制 DDS 的真实网络通道限定给该服务，同时为有需要的相机、定位等服务保留明确的只读访问。仅设置 SDK 二进制文件权限不能阻止其他客户端构造 DDS 消息。按业务负责人确认的允许清单逐项迁移旧运动入口，核对普通账户、同用户进程和容器的网络权限，并从代表性园区客户端复测每项获准业务。

### Windows 桌面自动选择模式

双击桌面上的 `Dashboard.cmd`，或在 WSL 项目根目录执行 `deployment/dashboard.sh`。保持启动窗口打开。重复启动会定位已有页面，关闭页面后重新启动会再次检测网络。

1. 经 RK3588 检查 Jetson SSH 主机指纹。可达时按提示输入 Jetson 密码，直接回车可跳过。桌面和 WSL 入口默认开启真狗姿态和移动控制，启动不会自动执行动作。
2. 真狗状态、摄像头和仿真就绪后，可用设备下拉框切换真狗和 RViz。
3. 真狗启动失败时使用 RK3588 加仿真。板端也不可用时，使用 WSL 本机网关和 Docker 仿真。两种仿真都需要本机 Docker、预置镜像和 Go2 资源。本机模式的日志目录以 `local-sim-` 开头，不作为硬件验收证据。

### 受监督的控制会话

在现场确认操作人、场地和停止手段后，直接运行 `~/Dashboard.sh` 启动控制会话。已打开的会话会复用，切换启动模式前先结束旧会话。只读模式使用 `~/Dashboard.sh view`。新控制会话重建临时策略，初始勾选第一排八项。下发后以网关确认的策略为准。未授权动作仍可提交，界面标注「策略拦截」，网关返回实际裁决。设备未就绪、会话权限和保护停止独立于策略检查。
