# DEMO_PROXY T01–T14 验收记录

日期：2026-12-14

当前结论：**整体验收未完成，DEMO-WP08 不得标记 DONE，ENC/GEO 不解锁。**

## 演示范围

狗本体保留园区 WiFi 和到 RK3588 的以太网连接。防护未开启时从园区 WiFi 做授权测试；防火墙开启后从 CPE 网络测试。页面和报告继续明示 WiFi 直达旁路，不把应用代理测试解释为全网物理隔离。真实 OTA 写入、固件升级和运动不在本轮测试范围内。

## 验收矩阵

| 编号 | 验收项 | 状态 | 实际结果与证据 |
| --- | --- | --- | --- |
| T01 | Jetson 园区 WiFi、机内以太网及当前地址盘点 | 待验 | 用户确认拓扑沿用昨日；RK3588 eth1 当前为 NO-CARRIER，未见 192.168.123.99/24，Jetson 192.168.123.18 ping 0/2。 |
| T02 | Jetson TCP 80 服务归属及固定只读 HEAD 路径 | 待验 | 当前无法建立 Jetson 连接，未推断服务、Root、OTA 或运动能力，未执行上游探测。 |
| T03 | RK3588 独立 Guard、TLS 1.3 入口及固定接口 | 通过（真实 RK3588） | 临时 Guard 在 192.168.0.49:33599 上线，控制台通过受认证 TLS 调用健康检查和固定接口。证据 `../reports/local/DEMO-WP08-RK-isolated.S7tRdkmz/output.txt`。 |
| T04 | 策略保存、发布、下发、接收及生效回读 | 通过（真实 RK3588） | 实测状态序列 `draft → published → sent → received → active`，健康回读为 v1。证据同 T03。 |
| T05 | 匿名、越权和管理员身份裁决 | 通过（真实 RK3588） | 匿名 `b457ddf4b1d641cf9ab0fef3b6e146e7` 返回 authentication_required；越权 `1835f51db42a4f33b578f4c10f1a9e75` 返回 identity_not_authorized；管理员 `5bfd295727aa42b18be7eb00debeea9f` 返回 authorized_precheck_only。证据同 T03。 |
| T06 | 无策略及停用策略默认拒绝 | 通过（真实 RK3588 与本机） | RK3588 重启后无策略返回 no_policy；本机单元测试覆盖 policy_disabled、固定策略字段和非法版本拒绝。证据 `../reports/local/DEMO-WP08-unit.nAM2HcT5/output.txt`。 |
| T07 | 拒绝请求零转发及分轮指标 | 通过（真实 RK3588） | 两次未授权均 blocked，block_rate=1.0，illegal_forwarded=0，forwarded_total=0；Guard 请求 3 次，p50=42.026 ms。证据同 T03。 |
| T08 | 三方事件认证、去重、持久化、历史查询和 SSE | 通过（本机与真实 RK3588 分项） | 真实 RK3588 页面 SSE 显示已连接；本机测试覆盖角色权限、并发去重、SQLite 重读、历史游标和 SSE 更新。证据同 T03、T06。 |
| T09 | 授权报告格式、来源、历史证据和信任级别 | 通过（本机） | 测试覆盖重放/历史模式不可改写、敏感字段拒绝、独立 Root 证据引用、空样本指标及低信任本体遥测。证据同 T06。 |
| T10 | 攻防大屏路径、旁路、空样本、版本回执及控制页 | 通过（真实 RK3588 与本机浏览器分项） | 实际 RK3588 页面截图 `demo/demo-proxy.png`、`demo/demo-policy.png`；本地 Chromium 回归覆盖历史轮次、空指标、证据文本转义、响应式布局和控制页返回。证据 `../reports/local/DEMO-WP08-dashboard.WTj0bRqa/output.txt`。 |
| T11 | Guard 重启默认拒绝及显式恢复 | 通过（真实 RK3588） | 旧 Guard 停止并重启后策略为空，授权预检返回 no_policy；显式重新下发后恢复 v1。证据同 T03。 |
| T12 | 防护前园区 WiFi 直达授权测试 | 待验 | Jetson 当前不可达，未获得园区 WiFi 目标、实际服务归属和访问结果。 |
| T13 | 防火墙开启后 CPE 网络到本体的防护测试 | 待验 | RK3588 Guard 的认证拒绝和零转发已通过；Jetson 上游、CPE 到本体路径及实际无法攻入的端到端证据尚缺。 |
| T14 | 三端联合演示、可信恢复、回滚和冻结 | 待验 | T01、T02、T12、T13 未完成，不能冻结版本或解锁后续批次。 |

## 已执行命令

```bash
.venv/bin/python -m harness.acceptance.demo_board
.venv/bin/python -m harness.acceptance.dashboard_ota
.venv/bin/python -m pytest -q tests/unit -k demo
```

结果分别为真实 RK3588 隔离联调通过、本机 Chromium 回归通过，以及 **53 passed, 73 deselected**。单元测试有一条 FastAPI TestClient 的 Starlette 弃用警告。

## 清理与下一步

临时控制台、浏览器和 RK3588 Guard 均已结束，板上未发现残留 `ota_guard` 或 `security_monitor` 进程。未修改 CPE、路由、RK3588 网络配置或系统安全策略。

先由现场恢复 RK3588–Jetson 有线物理链路并核对地址，再完成 T01/T02 只读盘点。随后按园区 WiFi、CPE 两阶段执行 T12/T13，保存请求 ID、Guard 裁决、上游计数和零转发证据，最后执行 T14 联合验收。
