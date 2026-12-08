# RK3588 硬件与系统摸底

2026-12-08 使用经主机指纹验证的 root 公钥会话，在真实 RK3588 上运行只读预检，SSH 退出码为 0。[脱敏探测输出](../../harness/reports/ENV-002-rk3588.txt)

| 项目 | SSH 实测 |
| --- | --- |
| 镜像 | Buildroot 2021.11，版本标识 `-g2a024528`，BSP defconfig 为 `rockchip_atk_dlrk3588_defconfig` |
| 内核与设备树 | Linux 5.10.160，aarch64，Rockchip RK3588 EVB7 LP4 V10 Board |
| CPU 与内存 | 64 位，8 个可用逻辑 CPU，CPU part 为 0xd05 与 0xd0b，内存约 15 GiB |
| C 运行库与文件系统 | glibc 2.37，ext4 根挂载显示可写 |
| 网络接口 | wlan0 UP，eth0、eth1 及 can0 DOWN |
| 板上工具 | Python 3.10.5、pip3 和 make 可用。当前 PATH 未找到 openssl 命令、apt-get、opkg 或 gcc |
| Python 标准库 | ssl、asyncio、sqlite3、venv、ensurepip 导入成功 |
| TLS 基线 | Python 链接 OpenSSL 1.1.1l，报告 TLS 1.3 支持。握手与 mTLS 待验收 |
| 硬件 RNG | 发现 /dev/hwrng，内核当前和可用提供者均列出 rockchip。读数与质量待验证 |
| 密码驱动 | sysfs 列出 rk-crypto 平台驱动。按 Rockchip 名称筛选 /proc/crypto 无匹配，算法注册及用户态加速使用情况为 UNKNOWN |
| TEE | sysfs 列出 optee 平台驱动，发现 /dev/tee0 和 /dev/teepriv0。TA 调用与密钥保护能力为 UNKNOWN |

当前镜像具备网关原型所需的 Python 基础模块，可保留用于受控开发。安全交付前应验证独立网关运行时及其 TLS 库的维护状态。OpenSSL 1.1.1 已结束上游公开支持，镜像供应商是否回移补丁待核实。[OpenSSL 官方生命周期说明](https://openssl-library.org/post/2023-03-28-1.1.1-eol/)

ENV-003 将验证 ARM64 用户态运行环境与实际网关服务。SEC-009 将验证密码加速、RNG 和 TEE 实际调用。此次仅执行读取与模块导入检查。

## P3 补充实测

板载 TLS 1.3 双向认证已通过真板 HIL。Linux AF_ALG 的 SHA-256 运算与软件参考值一致。读取 Rockchip RNG 32 字节成功，TEE 版本 ioctl 返回 OP-TEE 实现 ID 1。未观察到以 Rockchip 标识注册的内核密码实现，因此 TLS 使用硬件加速及 TEE 密钥保护仍为 UNKNOWN。[真板探测](../../harness/reports/G3-crypto.txt)
