# Feishu Card Agent Pattern
## AI Agent 结构化消息输出设计 —— 飞书卡片模式

> 让 LLM 自主裁决：什么数据该发卡片，卡片长什么样，什么时候发。

---

## 一、痛点

大模型擅长生成流畅的自然语言，但在**结构化信息输出**场景存在天然天花板：

- 数据表格 → LLM 只能吐出 Markdown 表格或 CSV，平台不支持就要手拼
- 交互组件 → 按钮、跳转链接、多 tab 布局，LLM 不会原生生成
- 裁决逻辑 → 什么时候用表格、什么时候用卡片、什么时候纯文本，LLM 没有"格式感"

传统做法是**人工写胶水代码**：if 数据行数 > N → 调 API 拼 JSON 发卡片。开发量大、维护成本高、每个场景都得单独写。

---

## 二、另一种思路：让 Agent 自己决定

把"发卡片"封装成 Agent 的一个工具（Tool / MCP Server），LLM 自主判断：

- 当前回复是否包含结构化数据？
- 数据量有多大？
- 应该走文本还是卡片？

LLM 不再只是"说话"，而是通过**工具调用**来**执行输出动作**。

```
用户提问 → LLM 理解意图 → LLM 判断需要卡片
         → 调用 send_feishu_card 工具
         → 工具组装卡片 JSON → 飞书 API → 卡片渲染
```

| 维度 | 传统方案 | Agent 方案 |
|------|---------|-----------|
| 裁决者 | 开发者 if-else | LLM 自主判断 |
| 格式维护 | 手动拼 JSON | 框架封装 |
| 扩展成本 | 每场景写代码 | 加工具定义即可 |
| 模型能力利用 | 低 | 高（LLM 理解数据语义） |

---

## 三、核心设计模式

这套模式可以抽象为三个层次：

### Layer 1：工具定义（Tool Definition）

将飞书卡片 API 封装为 Agent 可调用的函数。核心参数：

```python
# 工具定义的伪代码示意
send_feishu_card(
    content: str,       # 卡片 Markdown 内容
    title: str,         # 卡片标题（可选）
    template: str,      # 配色模板（blue/green/red...）
    reaction: str       # 发送后自动反应表情
)
```

工具定义的关键在于：**把格式细节封装在工具内部**，LLM 只需关心"发什么内容"，不需要知道卡片 JSON 结构。

### Layer 2：自动裁决（Auto-routing）

这是模式的核心——LLM 在生成回复时自动判断输出格式。裁决逻辑可以形式化为：

```python
def route_output(data_rows: int, has_table: bool) -> str:
    if has_table and data_rows > 3:
        return "card"       # 结构化数据走卡片
    elif has_table and data_rows <= 3:
        return "text"       # 小数据允许文字输出
    else:
        return "text"       # 无结构化数据正常输出
```

### Layer 3：格式约束（Format Constraints）

飞书文字消息不支持 Markdown 表格 → 这条约束内化到 Agent 的系统提示词里，LLM 在每次回复前自动扫描。

典型约束集：

```json
{
  "text_channels": ["禁止 Markdown 表格语法", "禁止多行竖线对齐画表"],
  "card_channels": ["避免 # 号标题，用 emoji + 粗体", "段落分隔线可用"]
}
```

---

## 四、最小示例

以下是一个可运行的 Python 示例，演示 Agent 如何裁决输出格式并发送飞书卡片。

> 💡 完整运行需飞书机器人 Webhook URL，以下代码聚焦于设计模式本身。

```python
import json
import requests
from dataclasses import dataclass, field
from typing import Optional


# ── 数据结构 ──────────────────────────────────

@dataclass
class FeishuCardMessage:
    """飞书卡片消息封装"""
    title: str = ""
    content: str = ""
    template: str = "blue"
    header_title: str = ""

    def to_card_json(self) -> dict:
        """组装飞书卡片 JSON"""
        return {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": self.header_title or self.title},
                "template": self.template,
            },
            "elements": [
                {"tag": "markdown", "content": self.content}
            ],
        }


# ── 裁决引擎 ──────────────────────────────────

@dataclass
class RouteDecision:
    mode: str            # "text" | "card"
    data_rows: int = 0
    has_table: bool = False
    reason: str = ""


class OutputRouter:
    """裁决 LLM 输出应该走哪种格式"""

    CARD_THRESHOLD = 3

    def decide(self, text: str, data_rows: int = 0, has_table: bool = False) -> RouteDecision:
        if has_table and data_rows > self.CARD_THRESHOLD:
            return RouteDecision("card", data_rows, has_table,
                                 f"结构化数据 {data_rows} 行 > 阈值 → 发卡片")
        elif has_table:
            return RouteDecision("text", data_rows, has_table,
                                 f"结构化数据 {data_rows} 行 ≤ 阈值 → 文字输出")
        else:
            if "|" in text and "---" in text:
                return RouteDecision("card", 0, True, "检测到 Markdown 表格语法 → 转卡片")
            return RouteDecision("text", 0, False, "无结构化数据 → 正常文字")


# ── 发送器 ────────────────────────────────────

class FeishuCardSender:
    """飞书卡片发送器（需配置 Webhook URL）"""

    def __init__(self, webhook_url: str = ""):
        self.webhook_url = webhook_url

    def send_card(self, card: FeishuCardMessage) -> bool:
        if not self.webhook_url:
            print("[DRY RUN] 卡片内容预览:")
            print(json.dumps(card.to_card_json(), ensure_ascii=False, indent=2))
            return True
        payload = {"msg_type": "interactive", "card": card.to_card_json()}
        resp = requests.post(self.webhook_url, json=payload)
        return resp.ok

    def send_text(self, text: str) -> bool:
        if not self.webhook_url:
            print(f"[DRY RUN] 文字内容:\n{text}")
            return True
        payload = {"msg_type": "text", "content": {"text": text}}
        resp = requests.post(self.webhook_url, json=payload)
        return resp.ok


# ── Agent 输出协调器 ──────────────────────────

class AgentOutputCoordinator:
    """Agent 输出协调器：自动裁决 + 格式转换"""

    def __init__(self, webhook_url: str = ""):
        self.router = OutputRouter()
        self.sender = FeishuCardSender(webhook_url)

    def output(self, text: str, data_rows: int = 0, has_table: bool = False):
        decision = self.router.decide(text, data_rows, has_table)
        if decision.mode == "card":
            card = FeishuCardMessage(content=text, template="blue")
            self.sender.send_card(card)
        else:
            self.sender.send_text(text)
        return decision


# ── 演示 ──────────────────────────────────────

if __name__ == "__main__":
    agent = AgentOutputCoordinator()

    print("=" * 50)
    d1 = agent.output("今天天气不错，适合写代码。")
    print(f"裁决: {d1.mode} | 原因: {d1.reason}\n")

    print("=" * 50)
    small_data = "| 项目 | 状态 |\n|------|------|\n| 登录 | 完成 |\n| 注册 | 进行中 |"
    d2 = agent.output(small_data, data_rows=2, has_table=True)
    print(f"裁决: {d2.mode} | 原因: {d2.reason}\n")

    print("=" * 50)
    big_data = """| 服务 | 状态 | 延迟 | 错误率 |
|------|------|------|--------|
| api-gateway | ✅ | 12ms | 0.01% |
| user-svc | ✅ | 8ms | 0.00% |
| order-svc | ⚠️ | 45ms | 0.23% |
| payment-svc | ✅ | 15ms | 0.02% |
| notification | 🔴 | 120ms | 1.50% |"""
    d3 = agent.output(big_data, data_rows=5, has_table=True)
    print(f"裁决: {d3.mode} | 原因: {d3.reason}\n")
```

---

## 五、为什么这种模式有价值

**1. 减少胶水代码**
传统方式：每种数据源写一套 if-else 拼卡片的逻辑。Agent 模式：一条工具定义，LLM 自己裁决。

**2. 语义理解更准**
LLM 能理解数据的语义——知道"5 行服务器状态"应该用表格展示，而"2 行配置项"可以直接说。硬编码的 if `row > N` 做不到这种粒度。

**3. 扩展成本低**
新增一种卡片类型？加一个工具参数就行，不需要改业务逻辑。新增一个平台（钉钉/企微）？加一个发送器实现，裁决逻辑复用。

**4. 格式一致性有保障**
格式约束写在工具定义和系统提示词里，不依赖每个开发者手动维护。

---

## 六、适用场景

| 场景 | 推荐方案 | 说明 |
|------|---------|------|
| 🤖 AI Agent / 聊天机器人 | Agent 模式自动裁决 | LLM 自主决定输出格式 |
| ⏰ 定时任务 / 监控告警 | 传统硬编码或 Agent 模式 | 数据格式固定时硬编码更快 |
| 📊 数据报表推送 | 推荐 Agent 模式 | 动态数据+动态格式，Agent 更灵活 |
| 🔧 运维工具输出 | 两者皆可 | 取决于工具架构 |

---

## 七、边界与注意事项

- **不是所有场景都需要 Agent 裁决**：固定格式的定时报表，硬编码反而更可靠
- **需要兜底机制**：LLM 判断失误时（该发卡片却发了文字），要有 fallback 逻辑
- **工具定义要足够精简**：参数太多 LLM 会困惑，保持 3-5 个核心参数
- **飞书卡片有 JSON 复杂度上限**：超大内容建议分片发送

---

## 相关资源

- [飞书卡片消息文档](https://open.feishu.cn/document/uAjLw4CM/ukzMukzMukzM/feishu-cards/card-components)
- [飞书消息类型说明](https://open.feishu.cn/document/server-docs/im-v1/message/create_json)
- [Hermes Agent](https://github.com/nousresearch/hermes-agent) — 本设计模式的来源项目

---

*本文展示的设计模式源自 [Hermes Agent](https://hermes-agent.nousresearch.com) 开源项目中的 `send_feishu_card` 工具实践。*
