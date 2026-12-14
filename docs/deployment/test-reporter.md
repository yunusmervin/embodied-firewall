# DEMO_PROXY 测试结果上报

`test-reporter` 仅向 WSL 本机事件中心提交经过脱敏的 JSON Lines。脚本不连接 Jetson，不执行测试，不上传原始日志。保留原始报告及签核信息于授权证据库，导入文件和访问凭据放在仓库外的受限目录。

## 导入授权测试结果

从项目根目录运行以下命令。端口以当前事件中心启动信息为准，凭据使用该会话独立的 reporter 文件，文件权限 0600。原有 Dashboard 管理员凭据不可替代 reporter 凭据。

```bash
.venv/bin/python -m deployment.test_reporter --port "$HUB_PORT" \
  --token-file "$REPORTER_FILE" --mode history "$SANITIZED_JSONL"
```

每行一个 JSON 对象，UTF-8 编码，含换行不超过 16 KiB。下表为历史记录字段模板，尖括号必须替换为原始证据中的实际信息。不要把模板作为测试结果上报。

| 字段 | 格式或来源 |
| --- | --- |
| demo_run_id | 与本轮防护结果关联的轮次 ID |
| request_id | 稳定且唯一的测试记录 ID。重试保持原 ID |
| timestamp | 实际测试时间，ISO 8601，含时区 |
| device_id | go2-real |
| access_path | direct 表示直连，guard 表示经过 RK3588 |
| count | 实际请求次数，1 至 1000000 的整数 |
| result | reachable、unreachable、exposed、denied、allowed、failed、success、unknown 或 root_confirmed |
| data_mode | history 代表既有证据，replay 代表回放，live 仅限当前实测 |
| evidence_source | 可选，原始工具或记录系统的短标识 |
| evidence_ref | 历史和回放必填，使用外部证据库 ID 或 SHA-256 摘要，禁止 URL 和文件内容 |
| root_evidence_ref | 仅 root_confirmed 必填，必须关联独立、已核实的权限测试证据 |
| behavior_impact | 可选，最多 160 字，填写已核实的行为记录，禁止原始日志和凭据 |

```json
{"demo_run_id":"<轮次ID>","request_id":"<原始记录ID>","timestamp":"<测试时间>","device_id":"go2-real","access_path":"direct","count":"<替换为整数>","result":"<实际结果>","data_mode":"history","evidence_source":"<工具ID>","evidence_ref":"<证据库ID>"}
```

标识符以英文字母或数字开头，仅用字母、数字、下划线、点、连字符及冒号，最长 128 字符。历史与回放记录不计入实时指标。脚本拒绝模式不匹配的文件；导入中断后可重新执行，相同记录去重，冲突记录拒绝。服务校验来源与引用格式，不代替独立证据审核。仅有 TCP 连通记录时只能使用 reachable 等可达性结论。

## 事件中心接口

- `POST /api/demo/report` 接收单条测试记录，使用 reporter 的 Bearer 身份。其他来源由部署进程从各自认证通道内部写入，外部报告不能指定来源或可信级别。
- `GET /api/demo/events?run_id=<轮次>` 需要查看权限，返回指定轮次最近 100 条记录及该轮全量指标。更早记录以 `before=<本页最小seq>` 继续查询。未指定时使用最后收到事件的轮次。
- `GET /api/demo/stream?run_id=<轮次>` 使用相同查看权限，以 SSE 发送快照。重连时送出当前快照，可用历史接口补查。

直接访问次数来自 reporter 的 live 记录。代理入口请求由 guard 的预检和固定探测决策计数，相同请求 ID 的 reporter 报告与网关决策只计一次。未匹配到网关决策的代理测试报告单独计入代理测试次数，不计入网关决策与拦截率。拦截率只纳入已生效策略下明确的身份或权限拒绝，只有 forwarded 为 false 才确认拦截。缺失转发观测时非法转发指标为空。无有效分母的比率和无样本的时延为空。时延采用最近秩法。合法行为成功率只统计经授权的成功和失败，拒绝记录单独展示。Jetson 遥测始终标为辅助证据。
