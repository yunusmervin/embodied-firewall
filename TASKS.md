# 任务状态账本

由任务卡生成。依赖全部完成时，TODO 卡转为 READY。ENC、GEO 需记录人工确认；真狗联调可按批准后置。
阶段验收门以 [PLANS.md](PLANS.md) 为准。

当前未完成任务所属阶段为 DEMO。完成 71/75，剩余 4。

TODO 1 · READY 0 · RUNNING 0 · TESTING 0 · DONE 71 · BLOCKED 2 · WAITING_USER 1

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
| [DEMO-WP01 网络及接口盘点](tasks/DEMO-proxy/DEMO-WP01.md) | DEMO | DONE | ROB-008 |
| [DEMO-WP02 OTA Guard](tasks/DEMO-proxy/DEMO-WP02.md) | DEMO | DONE | DEMO-WP01 |
| [DEMO-WP03 OTA 策略管理](tasks/DEMO-proxy/DEMO-WP03.md) | DEMO | DONE | DEMO-WP01 |
| [DEMO-WP04 本体安全监测](tasks/DEMO-proxy/DEMO-WP04.md) | DEMO | DONE | DEMO-WP01 |
| [DEMO-WP05 授权测试报告适配](tasks/DEMO-proxy/DEMO-WP05.md) | DEMO | DONE | DEMO-WP01 |
| [DEMO-WP06 统一安全事件中心](tasks/DEMO-proxy/DEMO-WP06.md) | DEMO | DONE | DEMO-WP01 |
| [DEMO-WP07 攻防大屏及 OTA 管理](tasks/DEMO-proxy/DEMO-WP07.md) | DEMO | DONE | DEMO-WP01 |
| [DEMO-WP08 真狗联调与验收](tasks/DEMO-proxy/DEMO-WP08.md) | DEMO | WAITING_USER | DEMO-WP01, DEMO-WP02, DEMO-WP03, DEMO-WP04, DEMO-WP05, DEMO-WP06, DEMO-WP07 |
| [ENC-001 多模态流与协议](tasks/ENC-data/ENC-001.md) | ENC | DONE | — |
| [ENC-002 AES-256-GCM 引擎](tasks/ENC-data/ENC-002.md) | ENC | DONE | ENC-001 |
| [ENC-003 密钥管理轮换及防重放](tasks/ENC-data/ENC-003.md) | ENC | DONE | ENC-002 |
| [ENC-004 双向加解密代理](tasks/ENC-data/ENC-004.md) | ENC | DONE | ENC-003 |
| [ENC-005 服务中心加解密](tasks/ENC-data/ENC-005.md) | ENC | DONE | ENC-003 |
| [ENC-006 多模态适配](tasks/ENC-data/ENC-006.md) | ENC | DONE | ENC-004, ENC-005 |
| [ENC-007 硬件加速验证](tasks/ENC-data/ENC-007.md) | ENC | BLOCKED | ENC-002 |
| [ENC-008 数据安全大屏及验收](tasks/ENC-data/ENC-008.md) | ENC | DONE | ENC-006 |
| [GEO-001 本体接口适配](tasks/GEO-fence/GEO-001.md) | GEO | BLOCKED | — |
| [GEO-002 地图导入管理](tasks/GEO-fence/GEO-002.md) | GEO | DONE | — |
| [GEO-003 实时坐标上报](tasks/GEO-fence/GEO-003.md) | GEO | DONE | — |
| [GEO-004 地图坐标转换](tasks/GEO-fence/GEO-004.md) | GEO | DONE | GEO-002 |
| [GEO-005 围栏绘制编辑](tasks/GEO-fence/GEO-005.md) | GEO | DONE | GEO-004 |
| [GEO-006 围栏 JSON 签名](tasks/GEO-fence/GEO-006.md) | GEO | DONE | GEO-005 |
| [GEO-007 策略下发生效](tasks/GEO-fence/GEO-007.md) | GEO | DONE | GEO-006 |
| [GEO-008 独立围栏判定](tasks/GEO-fence/GEO-008.md) | GEO | DONE | GEO-003, GEO-007 |
| [GEO-009 告警与安全撤离](tasks/GEO-fence/GEO-009.md) | GEO | DONE | GEO-008 |
| [GEO-010 围栏实时展示与审计](tasks/GEO-fence/GEO-010.md) | GEO | DONE | GEO-008, GEO-009 |
| [GEO-011 真狗围栏验收](tasks/GEO-fence/GEO-011.md) | GEO | TODO | GEO-001, GEO-010 |
