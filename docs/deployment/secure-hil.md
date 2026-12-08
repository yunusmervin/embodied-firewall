# P3 安全硬件在环

```bash
uv pip install --python .venv/bin/python -r configs/dev-requirements.txt
.venv/bin/python -m pytest -q tests/unit tests/integration tests/security
harness/acceptance/check_hil.sh --secure --rk-host HOST --rk-identity ~/.ssh/embodied_firewall_rk3588
```

复测用现有 WSL TCP 48438 入站规则。独立实验 CA 与端点凭据在临时目录生成，CA 私钥留在 WSL。板卡通过已验证的 SSH 主机接收自己的端点证书、私钥、信任根、登记库和策略。容器只挂载机器人端凭据。轮询活动会话登记和证书有效期，撤销、禁用或轮换使旧会话关闭。实验结束清理临时进程和凭据目录。

## 证书与登记

三个角色分别为 `cloud`、`gateway`、`robot`。实验 CA 和证书由 `python -m gateway.crypto.pki ca DIR` 与 `python -m gateway.crypto.pki issue CA_DIR NEW_ENDPOINT_DIR ROLE ID` 生成。端点目录名须使用受保护位置，私钥权限为 0600，CA 与端点目录为 0700。

各端点的 `identities.db` 要包含它被允许对接的角色、ID 和证书 SHA-256 指纹。用 `python -m gateway.crypto.pki registry ROLE ID DB register --cert CERT` 发布对应登记，`enable`、`disable` 用于启用或撤销。轮换先签发新目录，再更新各验证端登记，最后使用新证书重启或重连端点。跨端登记同步在本阶段为运维操作。仅停用单一节点的本地记录，只对读取该记录的验证端生效。

生产模式启动参数为 `--tls-dir`。网关还需 `--policy`，中心还需权限私有的 `--api-token-file` 用于回环 API 的 Bearer 认证。启动必须明确选择 P3 安全模式或 P2 实验明文。TLS 认证失败时结束当前连接。策略示例见 [实验白名单](../../configs/policy.example.json)。规则修改使用更高版本和原子文件替换，网关登记库保存已接受的版本与规则摘要。命令新鲜性依赖两端时钟一致，已受理请求 ID 在本地登记库保留至少 60 秒。

板载 Buildroot TLS 复测使用上游已停止公开维护的 OpenSSL 1.1.1l。长期部署需验证板厂补丁与受维护的运行时。当前硬件加速与 TEE 密钥保护边界见 [G3 验收](../../harness/reports/G3-acceptance.md)。
