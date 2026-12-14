# Model handoff

Last updated: 2026-12-14

## Start here

Read [project execution rules](AGENTS.md) and [cross-model handoff skill](.agents/skills/model-handoff/SKILL.md). Then inspect `git status --short` and diffs before editing. This file summarizes state and does not replace source code, task cards, test output, or Git history.

Suggested next-model prompt:

> Read `AGENTS.md` and `.agents/skills/model-handoff/SKILL.md`, then read `HANDOFF.md`. Inspect `git status` and relevant diffs before editing. Continue the stated objective, preserve all existing changes, and update `HANDOFF.md` before yielding.

## Quota and model switching

The user and agents work sequentially in the same repository. When the user or current client shows that the active model quota is below 10%, notify the user promptly and finish this handoff update before yielding. Quota is not continuously observable from the repository, so do not claim automatic monitoring. The next model must read the Skill and this file, verify Git and live process state, then continue the active task. Update this file again before switching back to Codex.

## 2026-12-14 当前状态 · 功能优先

G0–G6 保留原验收。用户确认先做功能与 Dashboard，性能和真机后验。以 [账本](TASKS.md) 为准，71/75 DONE，当前无 RUNNING 或 READY。ENC-008、GEO-002 至 010 仅本机功能验收，已按 PLANS.md 分开现场依赖。DEMO-WP08 等待 T01、T02、T12–T14，真狗前进问题开放。ENC-007 与 GEO-001 阻塞，GEO-011 待依赖。

新增 cloud/backend/security_lab.py、gateway/geo*.py、Dashboard 面板和 deployment/security_lab.py，本机入口与限制见 [演练指南](docs/deployment/security-lab.md)。联动修改管理中心、任务卡、证据和测试。保留共享未提交工作。完整单测 225 项、三组 Chromium 回归及临时回环服务自动撤离通过，见 [验收报告](harness/reports/security-lab.md)。本轮临时服务已停止，未操作真狗或变更网络。可用 pgrep -af 'deployment.security_lab' 检查手动启动的实例，前台 Ctrl+C 停止。

下一步设备恢复后按 [现场计划](harness/reports/GEO-011-plan.md) 先核实 GEO-001 接口与真实地图格式，再适配三端。仿真签名、定位和动作均未接入真实设备。性能测试按用户要求后置。

## 2026-12-14 Codex 接续 Kimi 后的历史记录

G0–G6 沿用既有验收。以 [TASKS.md](TASKS.md) 和 [进度](docs/progress/current.md) 为准，第二批本机开发已批准，替代下方旧锁定说明。61/75 DONE，DEMO-WP08 等待现场 T01、T02、T12–T14，真狗前进问题仍开放。ENC-001 至 006 已完成，ENC-007 和 GEO-001 技术阻塞，ENC-008 与 GEO-002 至 011 等待依赖。无活动卡。

本轮变更涉及多模态基准、robot/geo_adapter.py、对应单测、两张任务卡、账本与报告。保留共享未提交工作，未启动常驻服务或控制真狗。验收命令见任务卡。联合回归执行 `.venv/bin/python -m pytest -q tests/unit/test_multimodal*.py tests/unit/test_geo_adapter.py tests/unit/test_go2_adapter.py`，123 项通过。核对 [本机 AES-GCM](harness/reports/ENC-007-local.json) 和 [GEO 接口](harness/reports/GEO-001.md)。

下一步按 deployment/go2_demo.sh 中已配置的 SSH 身份和固定主机指纹复查 RK3588 可达性（本次超时），恢复后完成 ENC-007 板端分测。Jetson 接通后按 GEO 报告核实地图和导航接口。现场动作仍待确认。

## 2026-12-14 较早交接（历史记录）

### 全局状态与活动目标

- G6/ROB-008 的用户签收保持有效。当前账本为 **55/75 DONE**；DEMO-WP02–WP07 仅有本机验收证据，WP08 为 **WAITING_USER**。T03–T11 已完成本机或真实 RK3588 分项验收，T01、T02、T12、T13、T14 未完成。ENC/GEO 第二批仍由独立人工确认门锁定，不能自动启动。
- 活动目标仍是完成真狗 `move_forward` / `translation_stalled` 的修复证据链：预停止应答、刷新后状态标记、单次 `dis_move`、实际位移、最终静止和一致的三端请求 ID。未获得这些实机证据前，前进故障保持开放，不改变 G6 签收，也不把 WP08 标为 DONE。
- 当前无运行中的 Dashboard、真狗控制、DEMO 启动器或 RK3588 临时网关/监测进程。本机仍有两个已运行 3 天的仿真容器 `efw-hil-5eb462501b`、`efw-hil-5c509aa0e4`，本轮保留且未重启或停止。工作树保留所有共享未提交改动，本轮未提交、未回退任何既有文件。

### 用户确认的演示网络

狗本体沿用昨日网络，同时保留园区 WiFi 和到 RK3588 的以太网连接。演示时，防护未开启阶段从园区 WiFi 做授权测试；防火墙开启后改从 CPE 网络测试，使用实际拒绝、Guard 裁决和零转发记录验证无法攻入。WiFi 直达 Jetson 的旁路仍需明确展示。本轮未修改 CPE、路由、RK3588 网络配置或系统安全策略。拓扑说明已更新到 `docs/architecture/demo-proxy.md`。

### 本轮发现与实现

- 较新历史会话 `harness/reports/local/go2-live-0jf1enei/` 中，前进 `678a5f8a0b6240c6bf20d1c0edb123c0` 和后退 `55971e000cf24666ae72a281d19530dc` 已有云端、RK3588、Jetson 成功记录。旧日志没有位移、预停止或状态标记，故这只是应用回执证据，不能替代新版实机验收。
- 同会话四次机内 `invalid deadline` 出现在运动之后。后台只读请求在 Jetson 执行锁后排队，可能超过 3.5 秒截止时间；同期校准时钟偏移约 0.7–0.9 秒，不符合旧 8 秒时钟偏差解释。
- `robot/go2_adapter.py` 现在为成功固定运动保留预停止确认、实际使用的 `state_marker`、有限位移/角度测量、运动模式和最终静止状态。
- `protocols/go2_onboard.py`、`protocols/efw.py` 对运动回执实施严格字段、类型、范围、未知字段和非有限数校验；预停止确认、状态标记和四项完成/停止/静止布尔条件均为必需。
- `robot/go2_transport.py` 将成功运动诊断写入 Jetson 的 `verified_command_result`；`gateway/transport/service.py` 将同一回执写入 RK3588 `command_result`，并返回云端。
- 网关新增运动/后台采样互斥门。固定运动期间不再发出会排队到过期的只读请求，独立停止路径保持不变。部署说明已同步到 `docs/deployment/p6-go2.md`。
- 对应测试位于 `tests/unit/test_go2_adapter.py` 和 `tests/unit/test_go2_onboard.py`，覆盖单次位移、预停止失败不运动、刷新标记、测量值、签名回执、云端协议、Jetson 日志及监测暂停。

### 实际验证

- 定向 Go2 适配器/机内链路：**70 passed**。证据：`harness/reports/local/GO2-motion-diagnostics-r2.tdWRsPcZ/output.txt`。
- 最终完整本机回归：**150 passed, 7 subtests passed**。证据：`harness/reports/local/GO2-motion-final-regression.Hq4NaxUI/output.txt`。
- `.venv/bin/python -m compileall -q robot gateway protocols harness/acceptance` 与 `git diff --check` 通过。测试仅有 FastAPI TestClient 的 Starlette 弃用警告。
- 真狗只读预检：RK3588 wlan0 为 `192.168.0.49/24`；eth1 为 **NO-CARRIER**，未见昨日 `192.168.123.99/24`。到 Jetson `192.168.123.18` ping **0/2**，ED25519 keyscan 失败，`deployment/go2_demo.sh check` 未通过。
- 本轮未启动真狗会话、未发送任何动作、未做真实 OTA。新版成功诊断和监测互斥尚未实机验收。
- DEMO-WP08 真实 RK3588 隔离联调通过：策略全状态流转、匿名/越权拒绝、管理员预检、block_rate=1.0、illegal_forwarded=0，以及重启默认拒绝后显式恢复 v1。证据：`harness/reports/local/DEMO-WP08-RK-isolated.S7tRdkmz/output.txt`。
- 攻防大屏 Chromium 回归通过，WP08 指定测试 **53 passed, 73 deselected**。证据：`harness/reports/local/DEMO-WP08-dashboard.WTj0bRqa/output.txt`、`harness/reports/local/DEMO-WP08-unit.nAM2HcT5/output.txt`。
- T01–T14 分项矩阵已建立：`harness/reports/DEMO-acceptance.md`。临时控制台、浏览器和 RK3588 Guard 已清理。

### 尚未解决

1. RK3588 到 Jetson 的有线物理链路当前无载波，真狗新版前进复测被阻塞。需要现场恢复链路并核对原机内地址，不得用猜测的 WiFi 地址替代。
2. 历史成功回执缺少物理位移细节；新版日志字段尚未经过真狗验证。旧右转/后退并发问题也未在本轮重测。
3. WP08 的 T01、T02、T12、T13、T14 仍缺 Jetson 服务归属及园区 WiFi/CPE 端到端证据。`harness/reports/DEMO-acceptance.md` 已记录分项结果，整体验收未完成，继续保持 WAITING_USER。第二批确认门保持关闭。

### Codex 的下一步

1. 先运行 `deployment/go2_demo.sh status` 并检查进程，避免重复启动。由现场操作员恢复 RK3588–Jetson 有线链路；只读确认 eth1 载波、原 `192.168.123.99/24`、Jetson `192.168.123.18` 和固定 SSH 主机指纹后，再运行 `deployment/go2_demo.sh check`。网络配置变化仍按审批执行。
2. 在现场操作员、清场、遥控/停止恢复条件具备后启动受监督双模式管理员会话。仅做一次前进，核对单次 `dis_move`、预停止应答、刷新标记、实际 `dx_m/dy_m`、最终静止以及云端/RK3588/Jetson 相同请求 ID；失败或结果不明时不要自动重试。
3. 将实际结果追加到本文件和 `docs/progress/current.md`。前进证据未闭环时继续保留活动缺陷。按用户确认的园区 WiFi/CPE 两阶段路径完成 WP08 的 T01、T02、T12、T13、T14，并更新 `harness/reports/DEMO-acceptance.md`；全部达标前不要标记 DONE 或解锁 ENC/GEO。

以下内容是 2026-12-11 及更早的历史调查记录，实时状态以以上当前交接、工作区和最新证据为准。

## Historical investigation notes

- Request `28c35c5a42804971b48951dbcdd30980` was **allowed** by RK3588 policy, then the first forward command stalled with `mode=0`, `gait_type=0`, `marker=1002`. The same historical session later recorded two successful forward and two successful backward requests (`5799cdd72bf041a28872c1a98a2ba1b2`, `a9c7997453754a9a9afe0f014adc57c6`, `c2c2da76e8aa4483a6c8d28c639fe8d2`, `48db7770b4664b67ba83c4a6d7034bd6`) after the failed command's SDK stop and an explicit latch resume. This is evidence of recovery in that session, not verification of the new pre-stop fix.
- GO2TOOLS history independently records the same sequence: initial `marker=1002` made no translation, its stop path called `StopMove`, the marker became 100, and later Sport movement succeeded. The adapter now performs a bounded pre-motion sequence: confirm ready/stationary, call SDK `StopMove` and require `rpc_rc=0`, re-read fresh readiness and marker, then invoke `dis_move --direct` exactly once. It never interprets or hard-codes marker values and never automatically retries a failed relative movement.
- Existing conservative handling remains: SDK stop acknowledgement plus fresh independent stationary telemetry avoids a redundant protective latch after a stall; uncertain or stale state still triggers the protective stop. Motion failure diagnostics now also retain `motion_mode_rc`, `motion_mode_form`, and `motion_mode_name` when supplied by `robot_state`.
- The Dashboard conditional “解除保护停止” button remains available for a genuine latch and is enabled only with fresh stationary telemetry.
- Runtime `DIRECT_SPORT` diagnostics from the failed request prove that the installed GO2TOOLS artifact implemented the `--direct` path. The corresponding local implementation was introduced by Components-0-GO2TOOLS commit `4677bf3`. Installed `main.cpp` and `dis_move.cpp` SHA-256 hashes later matched the local source exactly; the installed binary hash was recorded, but no local binary baseline was available for comparison.
- A paired administrator Dashboard is live for user-driven acceptance, with both Go2 simulation/RViz and the real Go2/camera. The user's standing launch preference is **administrator mode with both simulation and real dog enabled by default**; omit `--no-with-simulation` for future Dashboard launches. The real side uses `/home/unitree/IIE-PI/Projects-0-UNITREEGO2/components/go2_tools` and automatic session clock calibration. The new forward-motion sequence remains unaccepted until its physical result is recorded.

- Log review of the first paired acceptance found two failed motion requests: backward `0d20de2369814b58b3deacdcbfec230e` and right turn `054305c07cdb432285ba299e99570c93`. RK3588 allowed both; Jetson returned `sdk_unavailable`, so these were not policy denials. The service serialized motion/posture but allowed monitor `get_pose/status` SDK subprocesses concurrently with motion. All SDK dispatch is now serialized, while independent stop/cancellation remains available. Unrecognized SDK `RESULT success=0` now maps to `motion_unconfirmed` and retains bounded SDK reason/motion measurements instead of generic tool-unavailable reporting. The exact old right-turn C++ failure text was not persisted, so hardware retest is still required to prove the race fix and identify any independent final-pose tolerance issue.

- Dashboard refresh now preserves the administrator session through transient API/network errors. Only HTTP 401/403 clears the stored credential; other failures show automatic retry and the existing interval reconnects. Browser fault injection confirmed `正在恢复会话` → `连接暂时中断，正在自动重试` → `已重新连接`, with the session token retained. Real-scene refresh also restored administrator, camera, and online state. Gateway onboard monitoring now logs unexpected exceptions and continues bounded retries instead of leaving a permanent silent offline state.

- Camera loss recovery is now supervised by `go2_live`: both the SSH forward and frame collector restart after process exit with a one-second retry delay, while browser closure still stops them. The camera status explicitly reports automatic retry. A live test terminated tunnel PID 14249, observed replacement PID 15102, then reloaded the page and confirmed administrator, real-dog online state, and `Go2 前视摄像头 · 实时` restored. The browser administrator session itself was already connected; the observed refresh failure was the offline camera/link, not a lost login token.

- “允许指令” has been renamed to “指令管控”, and all seven default-blacklisted actions (`stretch`, `hello`, `heart`, `content`, `front_jump`, `sit`, `front_pounce`) now share the same explicit draft + apply authorization path. Each has a device-panel demo button. The overview whitelist and blacklist stay synchronized: enabled actions appear only in the whitelist, while the blacklist and its negative-test buttons show only actions still denied. No “策略放行” annotation is displayed. Every demo still requires ready/stationary/no-latch telemetry plus the shared SDK lock and is never started automatically.
- Live negative tests: 拜年/content `ff1ecf511ef44d5b9dae1a9c5dff4b75` and 扑人/front_pounce `006ea37921c34665a98ef3b456a5394d` returned `denied` with `allowed=false` and no Jetson execution. During the user's earlier v2 heart test, request `02adfc0bf50f4a09a8fd298faba5f844` was allowed but the SDK returned `sdk_unavailable`; the original RPC code was not retained, so a successful physical heart demo is not claimed. Current adapters preserve `rpc_rc`/`sdk_reason` for future failures.

- Jetson connectivity recovered and the latest browser UI was verified live. 握手 was saved and applied as policy v2 (`d12c7a097d9941e6a4b7d76cae24b6b4`). The whitelist includes 握手; the blacklist immediately becomes `懒腰、比心、拜年、前跳、坐下、扑人`, with no “策略放行” text. The 握手 negative-test button is hidden and the device demo button exists but remains disabled while the robot is offline. No hello action was sent.

## Verification already performed

- Latest local regression after motion serialization, refresh/monitor recovery, and generalized demo authorization for all seven actions: `.venv/bin/python -m pytest -q` → **101 passed, 7 subtests passed**. Tests cover every action's explicit policy enablement, SDK mapping, readiness, transport, blacklist behavior, and RPC diagnostics. Earlier browser checks verified heart draft + apply and blacklist/demo mutual exclusion without sending an action.
- `harness/acceptance/check_go2_adapter.sh` → **42 passed**; `harness/acceptance/check_go2_onboard.sh` → **60 passed**. Earlier targeted adapter/onboard runs also passed; the final combined targeted run was 52 tests.
- New tests prove the marker is re-read after an acknowledged pre-move StopMove (`1002` example becomes `100`), only one `dis_move` is launched, and an unacknowledged pre-stop prevents displacement. Existing tests cover stale/non-stationary telemetry, protective latching, stop, cancellation, and timeout behavior.
- `git diff --check` and `.venv/bin/python -m compileall -q robot gateway protocols harness/acceptance` passed.
- A read-only Jetson source/hash/status probe through the configured RK3588 hop failed authentication in BatchMode. It established no current device telemetry and sent no robot command.
- Previous browser verification had confirmed the recovery button displayed and enabled while real status reported stationary with the stop latch set. No browser or hardware session was started in this turn.
- `harness/acceptance/check_go2_delivery.sh` passed its offline delivery checks before the `26e3756` commit, including 61 deployment tests, 61 hardware tests, and 8 delivery assertions. Shell syntax checks passed for the deployment and Go2 acceptance scripts.
- Node.js is unavailable in this WSL environment; Dashboard changes were verified through live Chromium/Playwright checks rather than `node --check`.

## Historical live sessions

2026-12-11 最新双模式重开：此前 44829/45089 会话及临时全屏桥均已退出。使用已授权 Jetson 凭据重新运行当前 `go2_live` 启动器，exec 会话 71758，日志 `harness/reports/local/go2-live-yy4a5_g8/`；真狗 API `http://127.0.0.1:45909`，仿真 API `http://127.0.0.1:45345`，Edge 配置 `efw-dashboard-8cp7a6iv`。浏览器已切至仿真管理员页。仿真安全验收栏目实测只剩 OTA、默认拒绝/白名单、双向身份认证；全屏桥为 function，按钮实测 Edge 窗口 maximized → fullscreen → maximized，文案同步。最后停留仿真页面，窗口为 maximized。无需启动重复会话。凭据未写入仓库或交接。

最新大屏布局：顶部目录链接已移除，管理员身份、全屏和退出放在页眉右侧；大屏压缩安全链路图和视频高度，策略历史记录先显示摘要并可展开指令，安全验收三块默认收起。三列内容在视口内各自滚动，窄屏保持自然纵向布局。当前 2552×1308 Edge 真狗和仿真页实测文档高度均为 1308px，页眉控制可用；真狗全屏按钮实测 Edge maximized ↔ fullscreen。展开内容仍需列内滚动，未以缩小字体强行同时显示。未操作控制或策略。

用户要求撤回上段的一屏三列滚动布局，仅保留顶部修改。已恢复原画面/链路图尺寸、自然页面纵向滚动、策略历史直接列出指令、安全验收默认展开；三列不再有独立滚动条。页眉仍无目录链接，管理员、全屏、退出仍在右侧。Edge 真狗页面核对列 `overflow-y:visible`、历史无折叠详情、安全验收三块 open，页面正常纵向滚动。先前用户明确要求的策略历史三条后内部滚动和事件五条后内部滚动仍保留。

用户进一步要求顶部不显示“管理员”。已隐藏页眉身份文字但保留 `#identity` 内部状态用于会话和验收，右侧仅显示全屏、退出。当前 Edge 页刷新核对身份节点为 hidden、文字仍为管理员、页眉可见文字仅为“进入全屏 / 退出”。

安全事件与指令列表按用户要求改为可视十条，超过十条内部滚动。当前 Edge 页 35 条事件，容器可视 375px、内容 1219px，第十条边界在约 372px，自动刷新后 100px 滚动位置保持。未点击指令或改策略。

策略历史列表按用户要求改为最多展示前三条，其余在右侧内部滚动；计算实际前三条高度，随不同版本内容自动适配，页面 2 秒刷新时保留滚动位置。当前 Edge 真狗页临时模拟 6 条历史做布局检查：可视 336px，内容 675px，第四条在可视区下方，滚动 100px 后刷新仍保持 100px；随后恢复真实列表并刷新。未改后端策略。

安全事件列表现按实际前五行高度限制可视区，后续在表格内部滚动；保留 2 秒自动刷新前的滚动位置。大屏三栏布局下，事件卡和访问策略卡按底边对齐，窄屏回归自然高度。当前双模式 Edge 验证：真狗 20 条事件、可视 205px/内容 711px，滚动 100px 自动刷新后仍为 100px，两个卡片底边差约 1px；仿真 26 条事件、可视 205px/内容 914px，卡片底边对齐。未点击动作或改策略。

2026-12-11 最新双模式管理员会话：启动器 PID 31851、exec 会话 99753，真狗 API `http://127.0.0.1:44829`、仿真 API `http://127.0.0.1:45089`，日志 `harness/reports/local/go2-live-6yyurt3c/`。用户在本轮提供了 Jetson 登录凭据；凭据没有写入本文件或 Git。第一次启动因 `dashboard_live.py` 仍期待旧认证文案而退出，已把断言更新为实际“机内以太网 · 请求签名认证”，第二次启动成功。浏览器核对管理员、真狗在线、实时摄像头和机内签名认证标签。随后按用户要求移除重复的“行为控制”组及七个负向验证按钮，只保留“授权动作演示”的七个按钮；已在现有 Edge 真狗页刷新核对该组不存在、演示按钮七个、真狗仍在线。未点击动作或修改策略。保持会话运行。

防火墙栏目最新设计：仿真保留平移/转向/时长超限主动验证；真狗改为“网关策略执行”，展示网关在线与已确认策略版本、实际审计中的最近拒绝动作/请求 ID/结果，不在此栏目生成运动测试。浏览器在双模式会话分别核对真狗 `44829` 与仿真 `45089` 的栏目状态，最后返回真狗页。未点击按钮或发送动作。

用户要求未授权的本体演示按钮仍可点击，以便产生网关拒绝与安全事件。前端现让真狗管理员的七个演示按钮在网关在线、设备启用时可点击；未授权动作以次要样式与提示标注，点击走正式网关请求；已授权动作仍要求本体在线、静止、就绪且会话开放运动。真狗浏览器核对七项当前均未授权且可点击。点击“握手”后，反馈“策略拒绝”，网关执行栏目与安全事件列表均显示请求 ID `9111c331bb684c349b2e8d680c08da1a` 的拒绝记录；云端日志记录 `ok=False`，本地 Jetson 日志未出现该 ID。没有物理握手执行的证据，也未修改策略。会话继续运行。

访问策略下方的历史版本列表现有 550px 最大高度和内部滚动，与安全事件列表同级；增加可键盘聚焦的区域标签。当前真狗 Edge 页注入临时重复行做布局检查，测得容器 550px、内容 1766px、`overflow-y:auto`，随后重新加载页面恢复原列表与按钮事件。未更改策略。

按用户要求统一顶部链路标签风格。仿真 Robot Adapter 实际经 WSL/Docker 网络以 TCP 接入 RK3588，第二段使用 TLS 1.3 双向认证，并非真狗机内专用以太网；因此仿真标签改为“仿真 TCP 链路 · TLSv1.3 双向认证”。已在仿真管理员页面刷新核对。真狗标签仍为“机内以太网 · 请求签名认证”。

仿真三项超限验证按钮已从安全盒子栏移至本体设备栏，单独以“超速验证”分组；安全盒子栏仍显示回执与审计证据。双模式浏览器检查：仿真设备栏 3 按钮同一视觉行、安全盒子栏 0；真狗模式该分组隐藏。未点击超限按钮或发送测试指令。

用户要求删除仿真防火墙栏的“在本体设备的‘超速验证’中选择测试指令，查看网关回执。”提示。已移除文本并隐藏该行，浏览器刷新核对；真狗网关说明保留。另有待用户澄清的问题：其要求仿真链路显示“仿真机内以太网 · 请求签名认证”，但当前仿真实际为双段 TLS 1.3 双向认证；已询问是想切换查看真狗页面，还是要改造仿真真实协议，尚未收到针对该问题的答复。

按用户要求，真狗本体设备区现与仿真一样显示“超速验证”三按钮。真狗固定动作不使用通用 `move` 指令，故这三项在当前真狗策略下先由白名单拒绝，并非速度阈值判定；前端现在依据已生效规则显示“指令未获授权”，按钮悬停也说明不会执行动作。浏览器对“平移超限”做了一次真实负向验证：请求 `e2066b1fb74a4910b83f55f08c99ab21`，RK3588 `policy_decision allowed=false version=6`、`command_result reason=denied`，云端和安全事件列表同步拒绝，本地 Jetson 日志无该 ID。未修改策略或执行运动。

用户要求右上角全屏按钮实现 F11 式浏览器窗口全屏。原 `requestFullscreen()` 只改变页面 DOM 全屏状态，Edge 窗口仍为 maximized。`dashboard_live.py` 现向本地演示页面暴露受控 CDP 窗口切换，前端优先调用该桥，普通浏览器仍保留 DOM Fullscreen API 作为回退。当前旧启动器进程另由临时 bridge exec 会话 26939 接入；现有 Edge 页面实际验证：maximized → fullscreen → maximized → fullscreen，按钮文案同步，最后保持 fullscreen。下次新启动会自动安装桥。未动真狗控制或策略。

安全验收 UI 按用户要求移除“过期指令拒绝”和“重复请求拒绝”两块展示及其前端渲染引用；保留 OTA、默认拒绝/白名单、双向身份认证。已刷新当前管理员 Edge 页面核对两块消失、其余三项仍在。底层协议拒绝、审计和测试未变。

用户随后明确只想将仿真标签改成真狗文字；因实际仿真认证仍为 TLS 1.3 双向认证，未将页面改成错误协议说明。再按用户要求移除真狗网关栏目“真机指令经安全盒子判定；下方只展示实际网关回执，不发起运动测试。”整行。当前真狗 Edge 页刷新核对该元素不存在，栏目标题和审计内容正常。

2026-12-11 最新重开：旧仿真会话和 Edge 已退出；RK3588 到 Jetson `192.168.123.18` 只读 ping 仍无回复。按用户要求重新执行 `deployment/lab.sh screen`，已在 Windows Edge 打开仿真管理员 Dashboard `http://127.0.0.1:46183`，启动器 exec 会话 82386，日志 `harness/reports/local/hil-three-nodes-h8ac46ev/`；启动器确认管理员和 Go2 online。保持会话运行。下方先前 45553 端口会话为历史记录。

用户报告“本体已连接”后即时复查：RK3588 `eth1` 为 UP，地址 `192.168.123.99/24`，物理载波为 1；但对已配置 Jetson 地址 `192.168.123.18` 的 ping 无回应，SSH keyscan 超时，邻居表显示 `INCOMPLETE`。因此 Jetson 在已配置机内 IP 上尚不可达。仿真管理员会话保持运行，未关闭、未启动新的真狗会话，也未发送动作。等待用户确认 Jetson 已启动及其机内 IP/网线状态。

用户询问机器人链路为何显示 TLS。当前页面为仿真模式，该段确为 TLS 1.3 双向认证；真狗机内链路使用专用以太网和独立请求签名认证。前端已加模式说明，仿真链路现显示“仿真链路 · TLSv1.3 双向认证”，真狗认证后显示“机内以太网 · 请求签名认证”。已刷新 46183 Edge 页面核对，未修改实际认证机制。

进一步按实际代码核对：真狗业务中心↔RK3588 上联通过 TLS 1.3 双向认证；RK3588↔Jetson 使用绑定机内源地址的 TCP，网关对请求作 Ed25519 签名，Jetson 校验签名/目标/有效期/请求 ID，Jetson 对回执在独立签名域签名，网关校验。`/api/dashboard` 根据 `go2-real` 返回 `mode=onboard`，前端仅该模式显示“机内以太网 · 请求签名认证”。架构文档中旧的共享密钥说法已订正。设备连接现已恢复，RK3588 ping Jetson 成功；启动双模式会话时停在 Jetson SSH 密码提示，本轮未取得密码、已中止启动。当前无运行中的 Dashboard 或真狗动作。

2026-12-11 最新：用户要求打开 Dashboard。旧双模式 PID 22327 不在运行。新双模式启动尝试在 RK3588 对 Jetson `192.168.123.18` 的 ED25519 keyscan 阶段失败；随后经 RK3588 只读 ping，2 包均未收到回复。未发送机器狗动作。现已用 `deployment/lab.sh screen` 打开**仿真管理员 Dashboard**，本地地址 `http://127.0.0.1:45553`，启动器 exec 会话 87920，日志 `harness/reports/local/hil-three-nodes-esx8kpa5/`；输出确认管理员、Go2 online。保持该会话运行，不要重复启动。真狗侧需先恢复 Jetson 链路，再启双模式会话。

随后用户指出“验证xx”按钮应保留并分行、白名单不应清空。前端现将七个验证按钮按姿态、互动、跳跃与扑人分三行；授权后的验证按钮保持显示但禁用。没有执行策略写入。通过当前仿真 API 确认生效策略 v1 的白名单为 `stand,crouch,status,stop,move`，在已打开的 Edge 页面刷新后也显示“站立、趴下、查询、停止、移动与转向”，七个验证按钮齐全。先前真狗 v2 属于旧临时会话，当前仿真页并非其策略。`git diff --check` 通过。

用户进一步要求动作行为统一放在本体设备侧。七个“验证xx”按钮现移至本体设备按钮栏，按三行排列；访问策略区仅保留授权配置。仿真管理员页面已刷新验证：策略区验证按钮数 0、本体设备区按钮数 7，仿真模式下该真狗验证组隐藏，白名单仍为“站立、趴下、查询、停止、移动与转向”。真狗页面因 Jetson 离线尚未浏览器验收；未修改或下发策略。

最新界面调整：指令管控以两行呈现，第一行沿用默认白名单并预选，真狗第二行显示七个默认未选中的灰色动作复选框；本体设备四项指标改为紧凑同行标签和值。已刷新当前仿真管理员页，第一行 5 项均勾选，实际网关白名单仍是“站立、趴下、查询、停止、移动与转向”，四项状态指标均显示。未执行策略变更。真狗页面仍待链路恢复后验收。

后续按用户反馈将设备侧“默认禁止动作验证”改为“行为控制”，四项状态指标改为等宽横排，指标名和值间加全角冒号，窄屏两列。已在当前仿真 Edge 页面刷新核对四项均同一行、等宽显示，未操作策略或机器人。

最新将“行为控制”七个按钮改为单行，文字仅为动作名称，保留原网关拒绝验证逻辑；悬停说明明确不会让本体执行。当前仿真页临时显示该真狗专用区域做布局检查，测得七个按钮同一行，随后恢复隐藏。未点击按钮或改策略。

2026-12-11 Codex 复查：本环境中 `ps -p 22327` 未发现该 PID；在获准的沙箱外只读探测中，`46577` 与 `45155` 均超时。下段是 Kimi 最后一次确认的历史状态，不能作为当前会话仍在运行的证据。重新启动前需从实际宿主再次核对，避免重复启动。

The active paired administrator launcher is PID 22327 (background task `bash-jj0b2asg`), with logs in `harness/reports/local/go2-live-qvivy110/`. Real Dashboard API is `http://127.0.0.1:46577`; simulation API is `http://127.0.0.1:45155`. The latest synchronized policy UI and 握手 v2 draft + apply were browser-verified. The robot is currently shown offline, so the hello demo button is correctly disabled. Keep the session running and do not start a duplicate launcher.

The two earlier initialization attempts failed during keyscan while Jetson was unreachable (`go2-live-75bel_fi`, `go2-live-li96pnl1`). Connectivity subsequently recovered, and the current session passed initial real status and camera checks. Previous evidence: `go2-live-bmkmml4_` contains the allowed-but-failed heart attempt; `go2-live-firvp0tz` contains the successful blacklist negative tests. Browser shutdown can produce a Playwright exception and SSH status 255 during cleanup; that is not evidence of a robot motion failure.

Startup required two fixes: session-scoped clock calibration measured Jetson about 8.08 seconds ahead of RK3588 and translates only the request-validation clock without changing system time or the 6-second validity bound; and the actual GO2TOOLS root `/home/unitree/IIE-PI/Projects-0-UNITREEGO2/components/go2_tools` replaced the nonexistent previous path. `startup.log` confirmed `controller=online`, `onboard_diagnostic=online`, authenticated onboard transport, and successful camera reads during the session.

Historical logs remain under `harness/reports/local/go2-live-hxoc1hcv/`; earlier failed launches from this investigation include `go2-live-dn0g2kds`, `go2-live-nwbkbnhc`, `go2-live-jq5_fwpt`, `go2-live-sdupqbh0`, and `go2-live-j7ugpxnd`. Operational records must not be committed without review and sanitization. A fresh `go2_live.py` launch packages the current adapter and measures clock offset automatically. Recheck processes before opening another Dashboard.

The real session launcher uses the configured lab environment, user-provided SSH fingerprint, and the authorized Jetson account through its environment/askpass path. Read `docs/deployment/p6-go2.md` and `harness/acceptance/go2_live.py`. Do not copy credentials into this handoff or Git.

## Worktree state

The user requested that all reviewed current code be committed to `main`. Commit `26e3756` contains the formerly broad shared work: project docs, Dashboard, gateway, task cards, acceptance harnesses, real Go2 support, tests, and sanitized evidence. Temporary logs, credentials, local configuration, and runtime data remain ignored and were not committed. This handoff update records the resulting baseline; check `git status --short` before any new edit and preserve subsequent user work.

Recent resilience changes cover `robot/go2_adapter.py`, `robot/go2_transport.py`, `gateway/transport/service.py`, `harness/acceptance/go2_live.py`, `cloud/frontend/assets/dashboard.js`, and their tests and deployment/handoff documentation. Do not infer hardware acceptance from the committed implementation alone.

After commit `26e3756`, the user requested the policy-card blacklist presentation, negative tests, and explicit heart demo authorization. The user also asked to leave later submission to Codex. `cloud/frontend/index.html`, `cloud/frontend/assets/dashboard.js`, `cloud/backend/hil.py`, `gateway/policy/rules.py`, `gateway/transport/service.py`, `protocols/go2_onboard.py`, `protocols/efw.py`, `robot/go2_adapter.py`, `robot/go2_transport.py`, Go2 unit tests, this handoff, and `docs/progress/current.md` therefore have new intentional uncommitted updates for Codex to review and submit; do not discard them.

## Earlier next concrete work (historical)

Dashboard 按钮已按“安全与状态 → 移动控制 → 姿态控制 → 授权动作演示”分组，停止置首，演示组仅真狗模式显示。静态检查确认所有 `data-command` 唯一且顺序正确；本地 67 项 Go2 adapter/onboard 测试通过，`git diff --check` 通过。由于旧 Dashboard 不可访问，尚无新布局的浏览器验收或真实硬件验收。工作树变更保持未提交。下一步在可用的双模式管理员会话中查看布局与切换，物理动作仍须用户主动操作。

1. Re-read the Skill, this file, current diffs, and live process state. Do not start a duplicate launcher while PID 22327 / task `bash-jj0b2asg` is active. The latest synchronized policy UI and 握手 draft + apply are verified. Any physical demo requires the robot to return online and the user to click the device action deliberately; do not execute it automatically. Future launches default to administrator mode with both simulation and real dog.
2. For a forward attempt, verify physical movement, exactly one `dis_move`, the pre-move `StopMove` acknowledgement, the refreshed marker used by `dis_move`, final stationary telemetry, and matching cloud/RK3588/Jetson request IDs. Do not automatically retry a stalled or unconfirmed command.
3. If it still fails, preserve the motion-mode diagnostics and compare installed source/binary hashes under the verified IIE-PI GO2TOOLS root with Components-0-GO2TOOLS. Investigate the Sport controller transition rather than weakening progress, freshness, stop, latch, signature, or deadline checks.
4. If a fresh session is needed, reuse the verified tools root and session clock calibration; recheck offset rather than assuming the current approximately 8.08-second value. Do not persist the user's password in any file or handoff.
5. Record the actual result in this file and `docs/progress/current.md`. Keep this post-acceptance defect open until the new forward sequence is observed on the real dog; do not change G6/ROB-008 sign-off or mark any unaccepted item DONE.

## Project milestone

The user accepted G6 and ROB-008 is recorded DONE. Keep this bug fix scoped to the currently accepted Dashboard-to-RK3588-to-Jetson Go2 control path unless the user changes scope.

## Earlier investigation review (historical)

The handoff review read `AGENTS.md`, this Skill, `HANDOFF.md`, `PLANS.md`, `TASKS.md`, `ROB-008`, and the applicable GO2TOOLS interface and hardware test record. Git shows the repository's existing broad dirty state, with `robot/go2_adapter.py` and `tests/unit/test_go2_adapter.py` untracked, so their full content is not attributable to the latest edit without a baseline. No test suite was run during this review. The existing live launcher PID 4921 was still present at the initial process check. No real movement was sent. Current next step is a read-only check of installed Jetson GO2TOOLS source/artifact and movement mode, followed by a specifically approved and supervised motion retest only if needed.

## Earlier Dashboard reopen attempt (historical)

On the user's request to reopen the administrator Dashboard, a fresh paired session attempt connected the cloud to RK3588 over TLS 1.3, but did not receive the Jetson Go2 status within 20 seconds. `jetson.log` contained only the remote bootstrap PID, `rk3588.log` showed the gateway authenticated to cloud but no Go2 connection, and `camera.log` was empty. The launcher exited and cleaned up. No Dashboard opened and no movement command was sent. This indicates a Jetson-side startup or path issue requiring inspection through the already pinned SSH route. The quick follow-up SSH probe was malformed because it referenced a nonexistent root identity on RK3588, so it establishes no device connectivity result and should not be repeated as written. Current next step: inspect the Jetson process/service and `go2_live.py` launch command via the configured trusted RK3588-to-Jetson SSH hop, then retry the read-only admin Dashboard after fixing the startup issue.
