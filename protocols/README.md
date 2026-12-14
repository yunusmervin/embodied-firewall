# EFW HIL 协议 v1

多模态加密流使用独立的 `protocols/multimodal.py` 二进制分帧，格式和可信明文端见 [多模态加密流协议](../docs/architecture/multimodal.md)。

三端共享 `protocols/efw.py`。线上格式是 UTF-8 JSON，每条以 LF 结尾，含 LF 最大 8192 字节。所有消息使用固定字段 `v`、`type`、`device_id`、`request_id`、`payload`。ID 为 1–64 字符的 ASCII 标识，命令及结果使用 32 位小写十六进制请求 ID，其余消息的请求 ID 为 null。

| 类型 | 语义 |
| --- | --- |
| hello | 发起方先发送角色和设备 ID。受理方核对角色和配置 ID 后回送自己的 hello |
| heartbeat | 会话空负载心跳，每秒发送 |
| presence | 网关向中心报告配置的机器人在线或离线 |
| command | `stand`、`stop`、`status`，或带 `x/y/yaw/duration_ms` 的 `move`。速度和时长均有上限 |
| state | ROS 2 实际位置、速度、角速度及关节角快照 |
| result | 对应请求的成功状态快照，或固定错误码 `offline`、`busy`、`timeout`、`unavailable` 或 `disconnected` |

消息字段、重复对象键、非有限值及越界参数均校验。普通会话帧读超时为 4 秒。P2 以固定角色和设备标识检查会话来源，明文传输仅用于受控实验联调。证书身份、TLS 和重放防护由 P3 实现。

P3 安全会话的命令额外携带整数 `deadline_ms`，表示 UTC 毫秒绝对时刻。网关拒绝已过期或距离当前时刻超过 6 秒的命令，适配器在执行前再次核验截止时间。两端证书链和已登记指纹完成认证后仍须核对线上角色与 ID。安全模式增加 `expired`、`duplicate` 与 `denied` 错误。
