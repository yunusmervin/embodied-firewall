# P4 管理中心

管理界面和 API 由已有中心服务提供，浏览器访问 `http://127.0.0.1:8000/`。HTTP API 仅监听回环，中心和真板网关之间继续走 TLS 1.3 mTLS。操作员令牌允许读状态及下发仿真指令，独立管理员令牌用于注册设备、变更证书和发布策略。

已具备 P3 的证书目录与已授权网关网络时，可以在中心启动参数中指定 `--management-db`、`--admin-token-file` 与初始 `--robot-certificate`。两个令牌文件须各自私有并使用不同的至少 32 字节令牌。数据库保存库存、证书元数据、策略版本及最近 1 万条事件。策略版本和在线状态同时展示真实 RK3588 的回执与会话数据。

本轮以一个已布线的网关和一个配置了路由的 Go2 为控制范围。注册库允许登记其他设备并显示其离线状态。变更已配置 Go2 的信任指纹和启用状态由网关实时执行。证书轮换需预先在独立签发环境生成新凭据，将私钥留在设备端，再从管理界面提交公开证书、激活并使用新证书重连。撤销会禁用活动指纹并关闭旧会话。网关与中心自身的服务端点凭据仍使用 P3 运维流程。

以新版本发布历史内容实现策略回滚。若网关断开或未确认，界面报告失败，其在线确认字段归零，待重连重新查询。草稿不能替代网关当前生效版本。

## 浏览器与真板复测

```bash
uv pip install --python .venv/bin/python -r configs/dev-requirements.txt
.venv/bin/python -m playwright install chromium --only-shell
harness/acceptance/check_management_e2e.sh --rk-host HOST --rk-identity ~/.ssh/embodied_firewall_rk3588
```

若 WSL 的 Chromium 缺少 NSS 和 NSPR 或中文字体，可在项目目录提取浏览器依赖，再重跑验收。验收会检测该目录并仅给 Chromium 子进程设置库和字体路径。

```bash
mkdir -p .run/browser-runtime/packages
(
  cd .run/browser-runtime/packages
  apt-get download libnspr4 libnss3 fonts-wqy-zenhei
  for package in ./*.deb; do dpkg-deb -x "$package" ..; done
)
```

浏览器使用临时测试令牌，截图保存为 `.run/g4-dashboard.png`。验收结束时移除临时身份材料、中心及板卡进程和仿真容器。
