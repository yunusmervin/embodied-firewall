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

## 当前网络决定与真狗接入

当前保持 WSL 业务中心、真实 RK3588 网关和 WSL Docker 内 Go2 仿真的组网。Go2 容器使用 Docker 内部地址，Robot Adapter 主动连接网关；不为容器申请 CPE 的独立 `192.168.0.x` 地址，也不改变 CPE、Windows、WSL 或板卡网络配置。RViz 只展示该仿真的实时数据。

接入真实 Go2 时，保留 Cloud Center → RK3588 → Robot Adapter 的逻辑控制链路，将 Robot Adapter 的 Gazebo/ROS 2 仿真控制接口替换为真狗提供的通信接口。Gazebo 仍作为开发与回归工具，不作为需要部署到真狗上的运行环境。届时重新确认真狗网络地址、协议、证书身份、指令映射、停止与失联行为，并在真实硬件上验收网络隔离和运动安全；当前仿真结果不代表真实机器狗验收。
