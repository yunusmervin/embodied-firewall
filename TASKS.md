# 任务状态账本

由任务卡生成。依赖全部完成时，TODO 卡在账本和调度视图中显示为 READY。
阶段验收门以 [PLANS.md](PLANS.md) 为准。

当前未完成任务所属阶段为 P6。完成 48/53，剩余 5。

TODO 3 · READY 1 · RUNNING 0 · TESTING 0 · DONE 48 · BLOCKED 0 · WAITING_USER 1

[阶段进度、测试、硬件与审批记录](docs/progress/current.md) · [完整依赖图](docs/architecture/task-dependencies.mmd)

| 任务 | 阶段 | 状态 | 依赖 |
| --- | --- | --- | --- |
| [PRJ-001 项目仓库初始化](tasks/P0-project/PRJ-001.md) | P0 | DONE | — |
| [PRJ-002 项目架构与开发规范](tasks/P0-project/PRJ-002.md) | P0 | DONE | PRJ-001 |
| [PRJ-003 自动化任务执行机制](tasks/P0-project/PRJ-003.md) | P0 | DONE | PRJ-002 |
| [PRJ-004 开发环境基线盘点](tasks/P0-project/PRJ-004.md) | P0 | DONE | PRJ-003 |
| [ENV-001 WSL 开发工具链](tasks/P1-environment/ENV-001.md) | P1 | DONE | PRJ-004 |
| [ENV-002 RK3588 硬件与系统摸底](tasks/P1-environment/ENV-002.md) | P1 | DONE | PRJ-004 |
| [ENV-003 RK3588 网关运行环境](tasks/P1-environment/ENV-003.md) | P1 | DONE | ENV-002 |
| [ENV-004 ROS2 环境部署](tasks/P1-environment/ENV-004.md) | P1 | DONE | ENV-001 |
| [ENV-005 Gazebo 仿真环境](tasks/P1-environment/ENV-005.md) | P1 | DONE | ENV-004 |
| [ENV-006 Go2 机器狗模型](tasks/P1-environment/ENV-006.md) | P1 | DONE | ENV-005 |
| [ENV-007 机器人仿真控制接口](tasks/P1-environment/ENV-007.md) | P1 | DONE | ENV-006 |
| [ENV-008 网络连通性回归验证](tasks/P1-environment/ENV-008.md) | P1 | DONE | ENV-001, ENV-003 |
| [HIL-001 统一通信协议](tasks/P2-hil/HIL-001.md) | P2 | DONE | ENV-007, ENV-008 |
| [HIL-002 Robot Adapter](tasks/P2-hil/HIL-002.md) | P2 | DONE | HIL-001 |
| [HIL-003 RK3588 网关通信服务](tasks/P2-hil/HIL-003.md) | P2 | DONE | HIL-001 |
| [HIL-004 业务中心基础服务](tasks/P2-hil/HIL-004.md) | P2 | DONE | HIL-001 |
| [HIL-005 端到端硬件在环验收](tasks/P2-hil/HIL-005.md) | P2 | DONE | HIL-002, HIL-003, HIL-004 |
| [SEC-001 威胁模型与安全架构](tasks/P3-security/SEC-001.md) | P3 | DONE | HIL-005 |
| [SEC-002 设备身份管理](tasks/P3-security/SEC-002.md) | P3 | DONE | SEC-001 |
| [SEC-003 PKI 证书体系](tasks/P3-security/SEC-003.md) | P3 | DONE | SEC-002 |
| [SEC-004 机器人侧 mTLS](tasks/P3-security/SEC-004.md) | P3 | DONE | SEC-003 |
| [SEC-005 业务中心侧 mTLS](tasks/P3-security/SEC-005.md) | P3 | DONE | SEC-003 |
| [SEC-006 安全指令代理](tasks/P3-security/SEC-006.md) | P3 | DONE | SEC-004, SEC-005 |
| [SEC-007 安全策略引擎](tasks/P3-security/SEC-007.md) | P3 | DONE | SEC-006 |
| [SEC-008 密钥与证书生命周期](tasks/P3-security/SEC-008.md) | P3 | DONE | SEC-004, SEC-005 |
| [SEC-009 RK3588 硬件密码能力](tasks/P3-security/SEC-009.md) | P3 | DONE | ENV-002, SEC-003 |
| [SEC-010 网络隔离与 VPN 扩展](tasks/P3-security/SEC-010.md) | P3 | DONE | SEC-007 |
| [SEC-011 安全审计与核心能力验收](tasks/P3-security/SEC-011.md) | P3 | DONE | SEC-006, SEC-007, SEC-008 |
| [CLD-001 设备管理服务](tasks/P4-cloud/CLD-001.md) | P4 | DONE | HIL-004, SEC-002 |
| [CLD-002 证书管理服务](tasks/P4-cloud/CLD-002.md) | P4 | DONE | SEC-008, CLD-001 |
| [CLD-003 安全策略管理服务](tasks/P4-cloud/CLD-003.md) | P4 | DONE | SEC-007, CLD-001 |
| [CLD-004 安全 Dashboard](tasks/P4-cloud/CLD-004.md) | P4 | DONE | CLD-001, CLD-002, CLD-003, SEC-011 |
| [CLD-005 管理中心集成验收](tasks/P4-cloud/CLD-005.md) | P4 | DONE | CLD-004 |
| [TST-001 自动化回归测试](tasks/P5-delivery/TST-001.md) | P5 | DONE | SEC-011, CLD-005 |
| [TST-002 安全对抗测试](tasks/P5-delivery/TST-002.md) | P5 | DONE | TST-001 |
| [TST-003 通信性能测试](tasks/P5-delivery/TST-003.md) | P5 | DONE | TST-001 |
| [TST-004 异常恢复测试](tasks/P5-delivery/TST-004.md) | P5 | DONE | TST-001 |
| [TST-005 自动化部署与运维](tasks/P5-delivery/TST-005.md) | P5 | DONE | TST-001 |
| [TST-006 最终 Demo 场景](tasks/P5-delivery/TST-006.md) | P5 | DONE | TST-002, TST-003, TST-004, TST-005 |
| [TST-007 项目交付与技术总结](tasks/P5-delivery/TST-007.md) | P5 | DONE | TST-006 |
| [ROB-001 真狗接入边界与接口清单](tasks/P6-go2-onboard/ROB-001.md) | P6 | DONE | TST-007 |
| [ROB-002 Go2 SDK 适配器与替身测试](tasks/P6-go2-onboard/ROB-002.md) | P6 | DONE | ROB-001 |
| [ROB-003 机载网关与 Jetson 专用链路](tasks/P6-go2-onboard/ROB-003.md) | P6 | DONE | ROB-001, ROB-002 |
| [ROB-004 真机模式 Dashboard 与审计](tasks/P6-go2-onboard/ROB-004.md) | P6 | DONE | ROB-003 |
| [ROB-005 RK3588 机载部署与回滚](tasks/P6-go2-onboard/ROB-005.md) | P6 | DONE | ROB-003 |
| [ROB-006 真狗只读联调](tasks/P6-go2-onboard/ROB-006.md) | P6 | DONE | ROB-005 |
| [ROB-007 真机安全控制验收](tasks/P6-go2-onboard/ROB-007.md) | P6 | DONE | ROB-004, ROB-006 |
| [ROB-008 真狗迁移交付与 G6 验收](tasks/P6-go2-onboard/ROB-008.md) | P6 | DONE | ROB-007 |
| [ROB-009 动作签名与园区业务权限隔离](tasks/P6-go2-onboard/ROB-009.md) | P6 | WAITING_USER | ROB-003, ROB-006 |
| [DSH-001 DSH 任务授权与小脑动作校验](tasks/P7-agent-control/DSH-001.md) | P7 | READY | ROB-008 |
| [DSH-002 Jetson 小脑与本体执行权限隔离](tasks/P7-agent-control/DSH-002.md) | P7 | TODO | DSH-001 |
| [DSH-003 真实 LLM 接入与任务审计展示](tasks/P7-agent-control/DSH-003.md) | P7 | TODO | DSH-002 |
| [DSH-004 小脑接入交付与 G7 验收](tasks/P7-agent-control/DSH-004.md) | P7 | TODO | DSH-003 |
