# ENC-001 至 006 本机证据摘要

2026-12-14 从既有本机验收输出核对通过数量。原始输出保留在本机。

## ENC-001 多模态流与协议

本机验收通过：19 passed。完成二进制分帧、全部协议字段、边界拒绝、连续流读写及可信明文端说明。

`.venv/bin/python -m pytest -q tests/unit/test_multimodal.py`

## ENC-002 AES-256-GCM 引擎

本机验收通过：35 passed。AES-256-GCM 分块并发、全元数据完整性拒绝和错误密钥拒绝通过；32×16KiB、4 workers 实测 seal 3.245 ms、open 2.690 ms。

`.venv/bin/python -m pytest -q tests/unit/test_multimodal_crypto.py`

## ENC-003 密钥管理轮换及防重放

本机验收通过：26 passed。设备方向隔离、禁止 TLS 密钥导入、跨重启 Nonce/流序号、持久重放拒绝、轮换吊销恢复及并发实例均通过。

`.venv/bin/python -m pytest -q tests/unit/test_multimodal_keys.py`

## ENC-004 双向加解密代理

本机替身验收通过：14 passed。上下行加解密、流策略、持久重放、禁止明文回退及控制/停止优先均通过；真实 RK3588 部署待统一联调。

`.venv/bin/python -m pytest -q tests/unit/test_multimodal_proxy.py`

## ENC-005 服务中心加解密

本机 FastAPI 验收通过：10 passed。授权解密、下行加密、密钥创建轮换吊销恢复、重放 409、请求限制和事件脱敏均通过。

`.venv/bin/python -m pytest -q tests/unit/test_multimodal_service.py`

## ENC-006 多模态适配

本机样本验收通过：28 passed。视频、图像、点云、地图、定位、状态、控制和文件分块及完整性校验通过；背压、顺序、结束标志和控制优先通过；真实多模态设备待统一联调。

`.venv/bin/python -m pytest -q tests/unit/test_multimodal_adapter.py`
