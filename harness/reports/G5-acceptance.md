# G5 验收报告

| 项目 | 证据 |
| --- | --- |
| 本机、Go2 仿真与真实 RK3588 回归 | [TST-001](TST-001-regression.md) |
| 本机安全拒绝契约 | [TST-002](TST-002-rejection.md) |
| 真实板卡通信性能 | [TST-003](TST-003-summary.md) |
| 本机与真实板卡会话恢复 | [TST-004](TST-004-recovery.md) |
| 临时部署与清理 | [TST-005](TST-005-deployment.md) |
| 浏览器演示 | [TST-006](TST-006-demo.md) |

部署入口和操作步骤见 [P5 演示手册](../../docs/deployment/p5-lab.md)。交付包需准备项目依赖、仿真镜像、官方模型与独立的实验板卡凭据，入口见仓库 README。

验收范围为现有局域网内真实网关与 Go2 仿真。真实机器狗运动及物理隔离需要单独验收。部署覆盖临时会话，常驻部署尚未验收。接入真狗时更换 Robot Adapter 的设备控制接口，见 [部署拓扑](../../docs/architecture/topology.md)。

`harness/acceptance/check_delivery.sh` 已从源码包解压验证架构、任务账本、环境基线及部署脚本语法。交付包为 .run/embodied-firewall-mvp.tar.gz，源码包无 Git 元数据，在原工作区验证仓库检查。
