# G0 开发环境基线

采集日期为 2026-12-08。仓库初始状态只有 overall_solution.txt。初始化后的任务书 SHA-256 仍为 `1efa9d51dcd77678733a64aaeb8793a850d7e2e595a3ef82a83b9eeee35abe0a`。

## WSL 实测

| 项目 | 结果 |
| --- | --- |
| 主机与 WSL | Windows 10.0.26300.9974，WSL 3.0.5.0，WSLg 1.0.79 |
| Linux | Ubuntu 26.04.1 LTS，x86_64，内核 6.18.58.1-microsoft-standard-WSL2 |
| 资源 | 内存 15 GiB，交换空间 4 GiB，工作区 ext4，可用空间约 803 GiB |
| 工具链 | Git 2.53.0，Python 3.14.4，pip 25.1.1，uv 0.13.8，GCC/G++ 15.2.0，GNU Make 4.4.1 |
| 通信与网络 | OpenSSL 3.5.5，OpenSSH 客户端 10.2p1，nftables 1.1.6，eth0 UP，1 条 IPv4 默认路由 |
| 开发缺失项 | CMake、Ninja 未找到。Python 有 venv 模块，缺少 ensurepip、pytest、FastAPI |
| 仿真缺失项 | 未找到 ros2、colcon、gz、ign、gazebo 或 /opt/ros 下的 ROS 安装，Python 未找到 rclpy |
| 按需工具 | 未找到 OpenVPN |

本机预检退出码为 0，表示盘点完成。组件缺失项保留给 P1 和后续开发。官方兼容表推荐 Ubuntu 26.04 对应 ROS 2 Lyrical 与 Gazebo Jetty，计划在原 WSL 发行版上验证该组合。Go2 模型兼容性待 ENV-006 验证。[Gazebo 官方 ROS 兼容表](https://gazebosim.org/docs/latest/ros_installation/)

## G0 时的 RK3588 实测

公钥授权后已完成 ENV-002 远程盘点。当前状态见 [RK3588 能力报告](rk3588-capabilities.md)。以下保留 G0 初次检查结果。

| 项目 | 结果 |
| --- | --- |
| WSL → 板卡 TCP 22 | 连接成功，实测 SSH 横幅为 OpenSSH_8.8 |
| SSH 主机身份 | ED25519 指纹与板卡本地输出一致。已验证主机密钥保存在 Git 忽略的本地配置中 |
| SSH 账户认证 | `root` 非交互认证退出 255。已提供项目公钥，待板卡账户授权 |
| 远程系统、内存、架构、BSP、密码驱动、RNG 和 TEE | UNKNOWN，待通过 SSH 登录后探测 |
| 板卡 → WSL 与 HIL | 待 ENV-008 和 HIL-005 验证 |

未更改 Windows、WSL、CPE 或板卡的网络配置。项目专用私钥位于 WSL 用户的 `~/.ssh/`。仓库保存 [脱敏环境输出](../../harness/reports/G0-environment.txt)。本地原始记录保留在 Git 忽略的 `harness/reports/local/`。

## 复测命令

```bash
harness/scripts/preflight.sh
harness/scripts/preflight.sh --rk-host HOST --rk-user root --rk-port 22 \
  --rk-identity ~/.ssh/embodied_firewall_rk3588
```

主机密钥通过可信来源核对后才用于 SSH。探测只读系统和设备信息，节点存在性仅作线索，密码加速和硬件密钥保护需要独立验收。
