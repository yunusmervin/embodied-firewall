# RK3588 与 Go2 临时演示

在已配置 Docker、Python 虚拟环境、Go2 资源和 RK3588 SSH 的 WSL 中执行。参考 configs/lab.env.example 设置授权板卡地址和密钥路径。

- `deployment/lab.sh verify` 启动中心、板卡网关与 Go2 仿真，验证状态和控制闭环后退出。
- `deployment/lab.sh dashboard` 打开临时 Dashboard。关闭演示窗口结束会话并清理临时容器、网关和凭据。
- `harness/acceptance/check_deploy_rollback.sh` 连续执行两轮健康检查并核对临时容器清理。
- `harness/acceptance/check_demo.sh` 在 Chromium 中执行设备启停、策略下发与回滚、运动、证书轮换及撤销，生成 .run/g4-dashboard.png。

演示中在 Dashboard 查看两段双向认证、设备状态和当前网关策略。先执行站立、前进与停止，再在防火墙策略验证区域发送超限指令，核对拒绝回执及审计请求 ID。使用 simulation/gui/attach_dashboard.sh 连接当前 efw-hil 容器可同步查看 RViz。


## 管理员大屏与后台 RViz

在 Gazebo 镜像已构建的 WSL 工作区中执行：

```bash
docker build -f simulation/gui/Dockerfile.stream -t embodied-firewall/rviz-stream:local simulation/gui
deployment/lab.sh screen
```

该入口在 Edge 中以临时管理员身份打开大屏，并在虚拟显示器中渲染 RViz。设备栏自动显示三维场景，可按 F11 全屏。管理员会话用于手动验收，临时会话最长约 20 分钟。刷新后需重新输入本次会话的令牌。
