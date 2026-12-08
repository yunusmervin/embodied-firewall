# G1 环境验收报告

P1 八项任务已通过各自验收。累计完成 12/40 张任务卡，提交 G1 验收。

| 验收范围 | 实测结果 |
| --- | --- |
| WSL 工具链 | CMake 编译及运行 C 程序成功，Python 回归通过 |
| 真实 RK3588 | SSH 盘点成功，ARM64 Python 临时 asyncio TCP 服务与 SQLite 往返通过 |
| 仿真 | ROS 2 Lyrical Talker/Listener，Gazebo Jetty 双向桥接，简化四足模型关节及位移，站立、速度、停止和状态测试通过 |
| 双向 TCP | WSL 到 RK3588 与 RK3588 到 WSL 均通过独立 TCP 连接验证，回连 WSL 使用固定端口 48438 |
| 持久入站规则 | 用户授权后创建，仅对 192.168.0.49 到 WSL TCP 48438 生效。PersistentStore 和 ActiveStore 均已核验 |

G1 使用简化四足模型。完整 Go2、正式网关服务、mTLS 握手与硬件密码加速留待后续验收。P2 的 HIL-001 已满足依赖。

[网络证据](ENV-008-network.txt) · [真板服务证据](ENV-003-runtime.txt) · [仿真控制验收](ENV-007-controls.txt)
