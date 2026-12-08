# 部署拓扑

```mermaid
flowchart LR
  subgraph WSL[WSL 工作站]
    C[Cloud Center 独立进程]
    R[Robot Adapter 独立进程]
    S[ROS 2 与 Gazebo 仿真]
    R <-->|本地 ROS 2 接口| S
  end
  subgraph RK[真实 RK3588]
    G[Embodied Firewall Gateway]
  end
  R -->|Adapter 主动建立长连接| G
  G -->|Gateway 主动建立长连接| C
```

指令由 Cloud Center 沿既有连接传至网关，经身份与策略校验后交给 Robot Adapter。Adapter 再调用仿真 ROS 2 接口。执行结果、状态和心跳沿长连接返回。两段均在安全阶段启用 TLS 1.3 mTLS。明文基线限受控实验，安全模式不降级。

Cloud Center 与 Robot Adapter 使用独立、可配置的监听或连接接口。业务中心的控制入口只使用网关会话。ROS 2 DDS 保持在仿真环境内，既有 CPE 网络用于承载两段应用层 TCP 连接。

同机仿真覆盖应用层代理和控制路径。RK3588 样机验收需确认网关进程实际运行于真实设备，并保留跨端请求 ID 与时延。物理隔离需接入真实机器人、具备相应物理接口并另行验证。系统密码库、密码加速及硬件密钥保护分别验证。
