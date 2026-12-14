# Go2 仿真控制台正常演示

从仓库根目录启动本地网关、Gazebo、RViz 和管理员控制台。需要已配置的 Docker 镜像和 Windows Edge。运行期间保留启动终端，关闭对应浏览器标签结束会话。

```bash
harness/acceptance/check_hil.sh --secure --local-gateway --open-dashboard \
  --dashboard-admin --rviz-stream --keep-open --rk-host 127.0.0.1 \
  --rk-identity "$HOME/.ssh/embodied_firewall_rk3588"
```

确认设备为 Go2 仿真、两段认证均在线。正常使用原有移动控制，底部电子围栏卡会根据 Gazebo 里程计更新位置、轨迹和距货架禁区的距离。仓库图取自仿真场景的几何布局，虚线表示 0.3 米缓冲区。围栏策略由本机服务签名验签，仅供观察。未收到新鲜位置时显示等待定位。

数据加解密卡显示中心与网关当前 TLS 1.3 会话协商套件。双段 mTLS 还要求网关报告本体段为 TLS 1.3。表内帧数按中心发送完成和接收校验通过的业务消息统计，区分本体状态、控制指令、指令回执、网关管理和管理回执。心跳与页面轮询不计入。新会话重新计数，离线时显示空值。指令往返含执行时间。

点击「验证本机样本」可单独检查八类样本的 AES-256-GCM 加密、封帧、解密与一致性。该结果与实时链路计数分开，不能推断多模态业务覆盖率。页面没有故障注入入口。

也可以运行 `.venv/bin/python -m deployment.security_lab` 打开独立本机样本验证页。该入口不启动 Gazebo，定位显示等待接入。真机模式不加载上述仿真接口。

## 双模式与 OTA 记录

使用 `deployment/dashboard.sh` 打开的双模式管理员会话中，在「选择设备」选择另一模式即可切换到对应的 Edge 标签。两页独立登录，切换不传递令牌。启动器在真机预检失败后进入仿真时，附带临时的真机离线管理页面。该页面不启动网关监听，不能控制真狗，关闭会话后临时数据清除。现场恢复后重新启动正式真机连接。

顶部「OTA 防护效果」定位到安全盒子下的「OTA 防护效果验证」。此处仅显示 [DEMO-WP08 验收记录](../../harness/reports/DEMO-acceptance.md) 中的 RK3588 板端隔离预检。归档数据为 `cloud/frontend/assets/ota-evidence.json`，取自 T05/T07，包含请求编号前缀。实时 OTA 服务可用时另显示「OTA 攻防演示」，当前轮次不与历史汇总混算。WiFi 直连和 CPE 至 Jetson 的现场验证仍待完成。
