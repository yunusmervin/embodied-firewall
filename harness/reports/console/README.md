# Go2 安全运营控制台 · 本地浏览器验收

本次增量归入 DEMO-WP07。DASH-OPT-001 至 004 覆盖真机总览与 OTA，005 至 008 为离线工作台及现有数据展示，009 为事件联动，010 为本机验收。DEMO-WP08 现场验收、ENC-007 和 GEO 后续工作独立保留。

| Chromium 视口 | 原总览 | 新总览 | OTA | 围栏 | 数据传输 |
|---|---|---|---|---|---|
|1920 × 1080|[原图](before-1920.png)|[原图](after-1920.png)|[原图](ota-1920.png)|[原图](geo-1920.png)|[原图](crypto-1920.png)|
|1440 × 900|[原图](before-1440.png)|[原图](after-1440.png)|[原图](ota-1440.png)|[原图](geo-1440.png)|[原图](crypto-1440.png)|

「安全链路」固定在运行摘要下方。四类安全模块可从页头定位。「智能体与本体行为安全」用与其余三个模块相同的分类底纹，数据中心、安全盒子、本体设备在全屏时可独立滚动。

| 行为安全 | 总览中的三栏卡片 | 独立工作台 |
|---|---|---|
| 1920 × 1080 | [卡片](behavior-card-1920.png) | [全屏](behavior-1920.png) |
| 1440 × 900 | [卡片](behavior-card-1440.png) | [全屏](behavior-1440.png) |

截图使用本机离线管理员会话。地图为标明来源的绘图测试底图，密文由 Chromium Web Crypto 临时密钥实际生成。样本时延属于本机浏览器。原总览取自修改前版本，重新运行脚本只覆盖改造后截图。

## 接口及证据

| 功能 | 来源 | 显示规则 |
|---|---|---|
| OTA 拓扑、路径对照、回放 | /static/ota-evidence.json、[DEMO-WP08 T05/T07](../DEMO-acceptance.md) | 两次未授权均拒绝，零违规转发。管理员仅预检。历史记录只有日期和编号前缀。没有当前直连或 Root 证据时显示未知。 |
| 当前轮次 | GET /api/demo/state、/api/demo/events，原工作台 /api/demo/stream | 总览通过 SSE 接收当前轮次并用轮询补充，仅使用 live 事件。全屏可查看历史预检、逐条回放和当前轮次。进入原实时面板选择轮次及查看 SSE。 |
| 策略和本体 | POST /api/demo/policy、/api/demo/check，原 /api/policies、/api/devices 及控制区 | 原策略版本、发布、接收及生效回执保留，场景选择只切换视图。控制回执与动作实际完成分开。 |
| 设备、事件、空间安全 | GET /api/dashboard | 复用设备、网关、controller、confirmed.geofence、position_m 和 events。支持模块、设备或事件关键词和起始时间筛选。OTA 明细按接口可用字段展示。 |
| 数据传输 | gateway.session、[ENC-002 本机记录](../ENC-local.md) | TLS 会话计数及指令往返单列，图像、文本、坐标及只读指令样本用浏览器 AES-GCM。前视预览单独传输。 |

## 实现边界

- 代理路径保护仍有 WiFi 旁路。没有新增探测或现场控制。实时面板依赖 DEMO_PROXY 服务。没有服务时提供静态拓扑和历史记录。原始证据文件未修改。
- 北向上 PNG/JPEG 单图单围栏，支持缩放、Shift 拖动平移、点击加点、拖动顶点、自交检查和 JSON 查看。当前浏览器同源存储最后一份草稿，切换端口或浏览器不会自动迁移。地图版本、原点和分辨率由用户输入，未经标定不能下发。里程计单独显示。尚无真实 SLAM 配准、围栏发布回执、告警动作时间轴、导航轨迹、撤离和 A* 执行数据。
- 业务帧按原十类统计。应用层字节覆盖率、设备吞吐及分位数、密钥轮换、硬件加速、CPU 和内存趋势均待设备接口。浏览器样本统计只在计时器能分辨耗时时记录。围栏及应用层密码策略均未新增下发通道。
- 本轮未执行真狗动作、真实策略下发或现场网络改造。线上服务、设备身份注册和行为实际执行仍需现场复核。

## 回归与变更

| 命令 | 本机结果 |
|---|---|
| .venv/bin/python -m pytest -q tests/unit | 233 通过，1 条 Starlette 弃用提示 |
| .venv/bin/python -m harness.acceptance.dashboard_operations | 两种视口，离线、无数据、路径切换、地图编辑保存、四类真实本机加解密 |
| .venv/bin/python -m harness.acceptance.dashboard_ota | Chromium 接口样本，在线、离线、策略保存发布下发与生效、拒绝记录、轮次和行为入口 |
| .venv/bin/python -m harness.acceptance.dashboard_selection | 设备切换、管理身份、回放和返回 |
| .venv/bin/python -m harness.acceptance.dashboard_security | 原安全实验室及本机样本回归 |

页面变更包括 cloud/frontend/index.html 和 assets 下的 dashboard.js、ota-panel.js、operations.js、operations.css。验收涉及 harness/acceptance 下 dashboard_operations.py、dashboard_selection.py、dashboard_ota.py。证据在本目录，记录同步到 tasks/DEMO-proxy/DEMO-WP07.md 和 docs/progress/current.md。

## 外部观测上报回归

[接口说明](../../../docs/deployment/ota-report-api.md) · [OpenAPI](../../../docs/deployment/ota-report.openapi.yaml) · [直连观测](report-direct-fixture.png) · [防护路径观测](report-guard-fixture.png)

两张图片均为隔离的本机测试数据。上报节点标为 local-fixture，时延和观测结果来自测试输入。未连接外部节点或真机。

- `.venv/bin/python -m harness.acceptance.dashboard_reports` 使用临时证书和回环地址，验证 TLS 1.3 双向认证、读取轮次、提交、去重、SSE 实际推送、自动路径选择、手动切换与历史隔离。
- `tests/unit/test_demo_reports.py` 覆盖权限隔离、体积、超时、字段校验、时间窗、跨轮次拒收、分页与裁决关联。全量单测 233 通过。接口文档的四个 JSON 示例已通过对应 schema 校验。
- 上报端口默认关闭。未修改现场网络，未执行设备操作。
