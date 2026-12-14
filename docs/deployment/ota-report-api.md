# OTA 观测上报 API

面向 CPE 局域网中的独立测试节点。数据中心接收脱敏的单次观测，通过事件中心推送到真机 Dashboard 的「系统安全」。测试节点只能读取当前轮次和提交观测。此入口不提供设备控制、策略修改、事件查询或测试执行。

[OpenAPI 3.1 接口文件](ota-report.openapi.yaml) 可导入接口工具。示例均为本地联调数据。

## 调用顺序

1. 使用数据中心分配的 HTTPS 地址、客户端证书、客户端私钥、受信任的服务端 CA 和专用上报令牌。校验证书中的服务端名称。两个接口都要求 TLS 1.3 双向认证和请求头 `Authorization: Bearer <上报令牌>`。
2. 先请求 `GET /api/demo/report/session`。使用返回的 `demo_run_id` 记录本轮观测。以 `server_time` 核对时钟。
3. 每次观测结束后，以 `Content-Type: application/json` 将一条结果提交到 `POST /api/demo/report`。每条观测使用独立的请求编号。若已有对应的防火墙请求编号，使用该编号关联裁决。
4. 收到 HTTP 200 后保存 `event_id`。页面会自动接收新事件。切换到历史预检或回放时，页面保持当前选择，点「当前轮次」返回。

### 轮次响应示例

```json
{
  "demo_run_id": "884ed19eaf554997b10886b032c8d061",
  "device_id": "go2-real",
  "agent_id": "cpe-agent",
  "server_time": "2026-12-14T10:00:00+00:00"
}
```

### 直接访问本体

```json
{
  "demo_run_id": "884ed19eaf554997b10886b032c8d061",
  "request_id": "sample-direct-01",
  "access_path": "direct",
  "timestamp": "2026-12-14T10:00:01Z",
  "result": "unreachable",
  "duration_ms": 8.25
}
```

### 具身防火墙拦截

```json
{
  "demo_run_id": "884ed19eaf554997b10886b032c8d061",
  "request_id": "sample-guard-01",
  "access_path": "guard",
  "timestamp": "2026-12-14T10:00:02Z",
  "result": "denied",
  "duration_ms": 6.5,
  "evidence_ref": "record-02"
}
```

### 字段约定

| 字段 | 必填 | 说明 |
|---|---|---|
| demo_run_id | 是 | 当前轮次。请使用真实返回值 |
| request_id | 是 | 观测编号。同一轮次、同一路径内唯一 |
| access_path | 是 | `direct` 直接访问本体，`guard` 经过具身防火墙 |
| timestamp | 是 | 观测时间，含时区的 ISO 8601 时间。与服务器接收时间相差不超过 120 秒 |
| result | 是 | `reachable` 可达，`unreachable` 不可达，`exposed` 入口可见，`denied` 拒绝，`allowed` 允许，`failed` 请求失败，`success` 请求成功，`unknown` 未知 |
| duration_ms | 否 | 测试端观测到的请求耗时，0 至 3600000 毫秒。单独展示，与防火墙决策耗时分开 |
| evidence_ref | 否 | 已脱敏的证据编号，禁止附原始内容、文件地址或凭据 |
| device_id、data_mode、count | 否 | 仅支持 `go2-real`、`live`、整数 `1`。可全部省略 |

编号以英文字母或数字开头，可包含字母、数字、点、下划线、冒号及连字符，最长 128 个字符。请求体上限 16 KiB。拒收重复字段、未知字段和批量记录。节点名由接收端配置。

### 接收回执示例

```json
{
  "demo_run_id": "884ed19eaf554997b10886b032c8d061",
  "request_id": "sample-guard-01",
  "access_path": "guard",
  "event_id": "5fb24683ffbf8d40e90b6df7f502bb5356344dfc70921ef25ab42555d2f0d495",
  "received_at": "2026-12-14T10:00:02.157000+00:00"
}
```

HTTP 200 仅表示观测已记录。客户端上报的拒绝只显示为“测试端观测”。同轮次、同请求编号的防火墙裁决单独显示，拦截次数、转发状态和策略命中以防火墙记录为准。可达性不能证明权限变化。报告入口不接受自报的防火墙裁决、权限失陷结论或本体动作结果。

| 响应 | 处理 |
|---|---|
| TLS 握手失败 / 403 | 检查证书、受信任 CA 和专用上报凭据 |
| 408 或响应丢失 | 在有效时间窗内原样重发。相同记录返回同一回执，不发生重复统计 |
| 409 | 轮次已切换。重新读取轮次用于后续观测，保留原事件所属轮次 |
| 413 / 415 | 缩小请求体或改用 JSON |
| 422 | 校验字段、时间及编号冲突。不得将过期记录修改为当前时间重发 |

## 数据中心配置

服务与真机 Dashboard 会话同启同停。未配置 `EFW_REPORT_BIND` 时不会开启额外端口。仅在批准的接口和地址上启用，管理端继续使用回环地址。服务端必须具备客户端可校验的证书，客户端 CA 应专用于这一个上报节点。凭据由双方通过授权渠道分配，不使用管理令牌。

| 环境变量 | 约定 |
|---|---|
| EFW_REPORT_BIND | 数据中心已核准的本地 IPv4 地址，禁止通配地址。回环地址仅用于本机联调 |
| EFW_REPORT_PORT | 默认 48443，允许 1024 至 65535 |
| EFW_REPORT_CERT | 服务端证书链 PEM 文件 |
| EFW_REPORT_KEY | 服务端私钥 PEM 文件，权限 0600 |
| EFW_REPORT_CLIENT_CA | 核验上报节点证书的专用 CA 文件 |
| EFW_REPORTER_FILE | 独立高熵令牌文件，权限 0600，32 至 256 个可打印非空格 ASCII 字符 |
| EFW_REPORT_AGENT | 页面上显示的节点编号，默认 `cpe-agent` |

仅在会话启动时读取配置。已连接 OTA 服务时共享其轮次和事件库。真机离线的管理员视图可独立接收观测，入口不会启动控制器或生成防火墙回执。纯接收会话重启后使用新轮次。仿真页不接收该数据。已有本机历史导入接口仍独立使用。
