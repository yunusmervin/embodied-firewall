# ROS 2 仿真控制接口

`sim_control.py` 是面向 Gazebo 四足模型的 ROS 2 节点，由 ROS 2 Lyrical 容器启动。端到端验收命令为 `harness/acceptance/check_simulation.sh controls`。该入口在同一隔离容器中启动 Gazebo、ROS 2 Bridge、控制节点和测试客户端，退出时释放进程。

| ROS 2 接口 | 类型 | 行为 |
| --- | --- | --- |
| `/efw/sim/stand` | `std_srvs/srv/Trigger` | 将四条腿的目标位置设为 0 rad。成功响应表示目标已提交，位置通过状态接口确认 |
| `/efw/sim/stop` | `std_srvs/srv/Trigger` | 立即下发零速度并清除上一条速度命令 |
| `/efw/sim/velocity` | `geometry_msgs/msg/Twist` | 接收平面线速度和偏航角速度。线速度上限 0.5 m/s、角速度上限 1 rad/s。越界或 0.6 秒未更新时回到零速度 |
| `/efw/sim/status` | `std_srvs/srv/Trigger` | 返回 Gazebo 里程计的平面位置、速度、偏航角速度及关节位置的 JSON 快照。任一输入超过 1 秒时返回失败 |

Bridge 转发 `/efw/gz/cmd_vel` 与 `/efw/gz/leg_target` 到 Gazebo，并接收 `/efw/gz/odometry` 与 `/efw/gz/joints`。接口作用域为仿真，真实机器人控制由后续项目单独验收。[四足模型说明](../models/README.md)

官方 Go2 复用上述接口，由 Go2 运动学节点将姿态和速度映射到官方模型的 12 个关节。使用 `harness/acceptance/check_simulation.sh go2` 运行集成验收。
