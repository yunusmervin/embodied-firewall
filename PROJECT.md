# 具身防火墙

项目交付目标是在真实 RK3588 上运行网关，为 WSL 上的仿真机器狗和业务中心建立可部署、可测试、可演示的可信控制闭环。MVP 包含身份注册、双向鉴权、链路加密、身份策略、指令代理、状态监控和审计。APT 智能检测留待后续项目。

## 部署与接口

| 节点 | 位置 | 职责 |
| --- | --- | --- |
| Robot Simulator | WSL 独立进程 | Robot Adapter 将统一协议映射至仿真 ROS 2 Topic 或 Service，采集状态，并在失联或执行超时时停止仿真动作 |
| Embodied Firewall Gateway | RK3588 ARM64 | 验证上下游身份，维护会话与心跳，校验指令与策略，关联请求与审计 |
| Cloud Center | WSL 独立进程 | 管理设备、证书、策略和事件，经已建立的网关会话下发指令并接收状态 |

部署拓扑、通信方向和验证范围见 [架构说明](docs/architecture/topology.md)。WSL 的实测版本和软件选型依据见 [环境基线](docs/development/environment-baseline.md)。

计划采用 Python asyncio、FastAPI、SQLite、轻量 Web 界面和 OpenSSL TLS 1.3。仿真版本以当前宿主系统兼容性及模型测试为准。nftables 和 VPN 由隔离任务评估。网关硬件密码能力依实测结果确认。

真机部署采用 RK3588 机载网关与 Jetson 本体执行服务。P6 已验收端云直控。防火墙最终将内置于机器狗芯片中。现阶段继续使用 RK3588 机载网关验证身份认证、策略执行和审计功能。芯片集成尚未实施。详见 [Go2 部署与信任边界](docs/architecture/go2-onboard.md)。

当前增量演示采用 [DEMO_PROXY](docs/architecture/demo-proxy.md) 同网应用代理。Jetson 保留 WiFi，直连访问不经过 OTA Guard。原机内控制拓扑为 G6 历史部署，当前可用性以现场证据为准。
