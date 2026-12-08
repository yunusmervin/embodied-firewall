# Gazebo 四足模型

图形演示默认加载 Unitree Robotics 官方 Go2。源文件来自 [Unitree Go2 描述目录](https://github.com/unitreerobotics/unitree_ros/tree/de7f712acbe0b9dde77ca4e1c35183396c2a9b82/robots/go2_description)，固定提交为 `de7f712acbe0b9dde77ca4e1c35183396c2a9b82`。首次启动下载官方 URDF、所需的 7 个 COLLADA 网格及 [BSD 3-Clause 许可证](https://github.com/unitreerobotics/unitree_ros/blob/de7f712acbe0b9dde77ca4e1c35183396c2a9b82/LICENSE)，逐文件校验 SHA-256，存入项目的本地忽略目录 `.run/go2-assets`。后续启动复用校验通过的文件。

Gazebo Jetty 将官方 URDF 转换为 SDF。项目保留网格、关节名和关节限制，添加现代 Gazebo 关节控制和状态发布插件。仓库场景包含货架、纸箱、托盘、装卸门和地面通道。实现使用无重力的运动学演示与项目步态，刚体位移由 Gazebo 速度插件驱动。该验收覆盖模型、ROS 2 控制接口、关节变化和里程计；地面接触、动态步态和真机 SDK 调用不在此次验证范围内。

```bash
simulation/gui/start.sh --play
harness/acceptance/check_simulation.sh go2
```

简化 SDF 仍用于快速回归。通过 `simulation/gui/start.sh --simple` 打开它。
