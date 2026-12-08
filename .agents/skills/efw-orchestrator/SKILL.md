---
name: efw-orchestrator
description: Schedule, implement, test, and accept embodied-firewall work from its dependency-ordered task cards, including G0 through G5 and RK3588 evidence. Use for development or resumption of this project.
---

# 具身防火墙任务调度

1. 从仓库根目录阅读 AGENTS.md、PROJECT.md、PLANS.md、TASKS.md，查看 Git 状态。运行 `harness/scripts/status.sh` 以任务卡为准获取当前状态。
2. 选择 READY 任务，读取任务卡、验证输入、环境和权限。用 `harness/scripts/run_task.sh --plan TASK-ID` 查阅可执行命令。对需要安装、部署或硬件状态变化的操作按 AGENTS.md 和当前环境审批机制执行。
3. 将卡片标记为 RUNNING，交付代码或实际环境成果，进入 TESTING 后执行卡片里的验收命令。失败时诊断并最多连续自动修复 3 轮。
4. 将本机、仿真、真实 RK3588 证据分开保存。使用 `harness/scripts/collect_evidence.sh LABEL COMMAND ARG...` 收集本地原始输出，筛除敏感信息后再纳入版本库。只有验收通过且有实际证据时才标记 DONE。
5. 修改卡片元数据，执行 `harness/scripts/status.sh --write` 同步账本。记录完成项、运行中的任务、剩余项、阻塞和下一步。在阶段门保存独立验收报告。
6. 缺少用户输入或审批时将受影响的任务标记 WAITING_USER，独立任务继续执行。G0 提交用户验收后从当前状态进入 P1。
