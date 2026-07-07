# 示例说明

## requirements

```bash
pip install requests
```

## 运行

```bash
# Dry Run（不真正发送，打印预览）
python examples/agent_output_coordinator.py

# 对接真实飞书机器人
# 在代码中传入 webhook_url，或直接修改 AgentOutputCoordinator 初始化参数
```

## 示例结构

| 文件 | 说明 |
|------|------|
| `agent_output_coordinator.py` | 核心示例：裁决引擎 + 卡片发送器 + 协调器 |
