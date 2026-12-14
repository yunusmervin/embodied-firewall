# Dashboard 功能验收 · 2026-12-14

本机临时私有库、模拟定位与样本，Chromium 加载实际静态资源，登录和基础看板使用夹具，演练请求进入真实 FastAPI 路由。未连接设备或启用常驻服务。

- ENC-008 八路格式样本完成 AES-256-GCM 编解码，8/8 重放被拒，验证轮换、撤销、权限与审计。覆盖率分母为测试流，不代表现场业务流量。性能、并发压测和板端能力后置。
- GEO-002 验证 P5 地图导入、注释、长度、元数据和重启恢复。原点为左下角，像素从左上向右下，角度逆时针。仅灰度 250–255 可通行。
- GEO-003 模拟源签名上报，验证序号、地图、质量、时间、姿态、障碍与重复拒绝。浏览器可重新获取会话内轨迹，真实定位链路与频率待现场核实。
- 首轮 3 项单测和 Chromium 验收通过。
- GEO-004 四组旋转及负原点往返通过，零分辨率拒绝。累计 7 项单测，浏览器通过。
- GEO-005 草稿绘制、撤离点、缓冲与时限校验，自交及障碍拒绝。8 passed，Chromium 通过。
- GEO-006 Ed25519 签名，旧版、换图、过期与内容替换拒绝。9 passed，Chromium 通过。
- GEO-007 模拟网关校验，事务发布、接收和生效回执、重启验签恢复、变更后禁止旧签名发布。10 passed，Chromium 通过。
- GEO-008 离线距离、缓冲、连续两帧去抖、重复帧、地图和超时异常。12 passed，Chromium 通过。
- GEO-009 仿真三次告警、趴下、人工确认、断云 A*、动态障碍重规划、无路保持、超时与急停。17 passed，Chromium 通过。
- GEO-010 地图轨迹、倒计时、撤离路线、重规划回执、急停与事件中心去重。18 passed，Chromium 通过。

## 最终回归

- `.venv/bin/python -m pytest -q tests/unit` 共 225 项通过，含 20 项本次演练测试。Starlette TestClient 有一条依赖弃用警告。调度测试的临时 TODO 卡已隔离真实证据路径，ENC-001 至 006 原始输出核对后转为可移植摘要。
- `.venv/bin/python -m harness.acceptance.dashboard_security` 通过。最终版本使用真实离线 Dashboard 后端和临时私有库，Chromium 请求由 TestClient 接收。补测了刷新后载入、签名 JSON 下载。
- `.venv/bin/python -m harness.acceptance.dashboard_ota` 与 `.venv/bin/python -m harness.acceptance.dashboard_selection` 通过，使用本机 API 夹具。
- 独立临时 Uvicorn 回环服务实测 Chromium 登录、八路验证、签名发布、触发越界、确认与自动撤离至「已撤离」。[运行截图](security-lab.png)。测试服务及浏览器已退出。
- [操作说明和仿真限制](../../docs/deployment/security-lab.md) · [现场计划](GEO-011-plan.md)

## 2026-12-14 正常演示改版

[新版运行截图](dashboard-normal.png) 对应当前页面，前述故障演练记录仅为历史验收。仿真管理员控制台仅保留底部电子围栏与数据加解密两张状态卡。三次仿真前进均获回执，截图采集时位置为 (0.90, 0.00) m，距货架围栏 1.45 m。八路样本全部通过，未发起重放。单测 227 项通过，Chromium 正常演示验收通过，检查了 1440 和 390 像素宽度。未接入真实硬件。

## 2026-12-14 依据原始任务书复核显示内容

以 [当前会话截图](dashboard-session.png) 为准。初版任务书 CLD-004 要求状态取自服务接口，拓扑文档规定仿真双段 mTLS，多模态协议要求敏感字段不得上屏。撤下此前将 8/8 本机样本写为加密覆盖率的指标。

- 当前会话采用 WSL 本机网关、Gazebo 与 RViz。中心观测 TLS_AES_256_GCM_SHA384；第二段 TLS 版本来自网关回报。截图时下行 3 帧（2 条控制、1 条网关管理），上行 51 帧（48 条状态、2 条控制回执、1 条管理回执）。最近指令往返 914 ms，含仿真执行。无业务明文或密钥上屏。
- 仓库货架围栏由中心本地签名验签、判定和审计。两次前进后实际里程计 X 约 0.45 m，距边界 1.45 m。未下发到 RK3588，未接入真狗。
- 本机样本 8/8 通过，单独展示。未验证跨节点多模态业务覆盖率。
- 全量单测 229 项通过，Starlette 一条弃用警告。dashboard_security、dashboard_selection 和 dashboard_ota 三项 Chromium 验收通过。
