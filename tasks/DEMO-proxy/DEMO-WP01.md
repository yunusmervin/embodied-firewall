# DEMO-WP01 · 网络及接口盘点

```json
{
  "task_id": "DEMO-WP01",
  "title": "网络及接口盘点",
  "phase": "DEMO",
  "priority": "P0",
  "status": "DONE",
  "dependencies": [
    "ROB-008"
  ],
  "execution_target": "WSL、RK3588、Jetson",
  "objective": "核实路由、80 监听与服务归属、日志、控制和证据入口，记录不可观测项",
  "inputs": [
    "ROB-008",
    "PLANS.md"
  ],
  "implementation_steps": [
    "核实路由、80 监听与服务归属、日志、控制和证据入口，记录不可观测项"
  ],
  "deliverables": [
    "docs/architecture/demo-proxy.md",
    "网络及接口盘点测试证据"
  ],
  "acceptance_criteria": [
    "核实路由、80 监听与服务归属、日志、控制和证据入口，记录不可观测项"
  ],
  "test_commands": [
    "test -s docs/architecture/demo-proxy.md && harness/scripts/status.sh"
  ],
  "risk_level": "L0",
  "rollback_plan": "结束本次临时进程，保留原服务及历史记录。",
  "evidence": [
    "docs/architecture/demo-proxy.md"
  ],
  "result": "已完成当前可见环境盘点。用户确认 Jetson 离线，实际 WiFi 地址及 80 服务归属列入 T01/T02 待核。",
  "risk": "真实设备状态以验收观测为准"
}
```
