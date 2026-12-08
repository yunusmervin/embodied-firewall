# 当前阶段进度

- 已依照用户继续指令从 G0 进入 P1。[G0 验收报告](../../harness/reports/G0-acceptance.md)
- ENV-001 至 ENV-007 已完成，累计完成 12/40 张卡。WSL 工具链完成编译和 Python 测试。真实 RK3588 通过临时 asyncio 服务与 SQLite 往返检查，板上 OpenSSL 仅验证 TLS 1.3 上下文可创建。[WSL 工具链证据](../../harness/reports/ENV-001-toolchain.txt) · [板卡运行时证据](../../harness/reports/ENV-003-runtime.txt)
- WSL Docker 隔离容器通过 ROS 2 Lyrical Talker/Listener 和 Gazebo Jetty 双向桥接。项目原创简化四足模型实测关节角和里程计变化。站立、速度、停止、状态、越界拒绝与速度超时停止均通过 Gazebo 集成测试。[ROS 证据](../../harness/reports/ENV-004-ros.txt) · [Gazebo 证据](../../harness/reports/ENV-005-gazebo.txt) · [模型证据](../../harness/reports/ENV-006-model.txt) · [控制接口证据](../../harness/reports/ENV-007-controls.txt)
- ENV-008 已通过双向 TCP 实测。用户授权的持久规则仅允许板卡访问 WSL TCP 48438，持久策略与生效策略均已核验。[网络证据](../../harness/reports/ENV-008-network.txt)
- P1 全部通过，提交 G1。HIL-001 已满足依赖，正式网关、mTLS 与硬件加速按后续任务验证。[G1 验收报告](../../harness/reports/G1-acceptance.md)

- G1 后续仿真演示已切换至 Unitree 官方 Go2。仓库场景中验证了 12 关节状态、站立、运动、转向及停止。简化模型仍可用于快速回归。[Go2 验收证据](../../harness/reports/ENV-006-official-go2.txt)

## G2

- 已完成协议、Robot Adapter、ARM64 网关传输、FastAPI 中心和真板 HIL 验收，累计 17/40 张卡完成。四个请求 ID 经三端日志自动核对。
- 官方 Go2 的站立、查询、移动和停止均经过真实 RK3588，实测位移 0.225 m，停止后的前向速度 0.002 m/s。
- 13 项本机回归通过。当前为 G2 交付节点，G2 之后的首张任务为 SEC-001。[G2 验收报告](../../harness/reports/G2-acceptance.md)

## G3

- P3 的 11 项完成，累计 28/40 项。两段 TLS 1.3 mTLS、身份、策略与审计均进入真板闭环。超出策略的移动请求在 RK3588 拒绝。
- 20 项本机回归与 4 项子测试通过。板卡密码接口实测与独立命名空间隔离证据已归档。
- 提交 G3 验收。板载 OpenSSL 维护状态、硬件加速、TEE 密钥保护及真实双网口验收仍有后续工作。P4 设备管理已满足依赖。[G3 验收报告](../../harness/reports/G3-acceptance.md)

## G4

- P4 五项均已验收，累计完成 33/40 项。管理中心提供角色权限、设备状态、证书生命周期、策略版本和审计。
- Chromium 实际操作通过真板回执完成设备启停、证书轮换与撤销、策略发布与回滚。Go2 实测前进 0.225 m，5 个请求跨三端关联。23 项本机测试及 4 项子测试通过。
- 提交 G4 验收。当前控制一台配置了网关路由的仿真设备；其他库存设备可登记并显示离线。P5 的 TST-001 已满足依赖。[G4 验收报告](../../harness/reports/G4-acceptance.md)
- 用户决定保持现有 WSL + RK3588 + Docker Go2 网络拓扑，暂不为仿真容器配置独立的 CPE 地址。真狗接入时替换机器人控制适配器并进行独立硬件验收；见[部署拓扑](../architecture/topology.md)。

## G5

- P5 七项已归档。真实 RK3588 验证了性能、会话恢复、两轮临时部署清理及浏览器演示。源码包已解压检查，提交 [G5 验收](../../harness/reports/G5-acceptance.md)。

- 交付后更新了管理员大屏、后台 RViz 和透明 SVG。最近一次会话日志记录真实 Go2 遥测和页面成功读取 RViz 帧。补充大屏启动入口及打包检查。
