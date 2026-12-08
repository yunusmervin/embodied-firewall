# TST-004 异常恢复验收

`harness/acceptance/check_recovery.sh` 返回 0。本机 8 项测试通过，覆盖连接关闭、证书失效及命令超时。真实 RK3588 会话检测到仿真服务停止，离线移动请求返回 offline。重启仿真后重新通过双向认证，恢复 12 关节状态，站立请求跨三端关联，RTT 119.9 ms。

故障通过停止临时仿真容器注入。物理链路断开未实测。原始记录位于 harness/reports/local/tst-004。
