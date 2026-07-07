"""
Agent Output Coordinator — 结构化消息输出裁决引擎

演示 AI Agent 如何自动裁决：
- 大量结构化数据 → 发飞书卡片
- 少量结构化数据 → 文字输出
- 无结构化数据 → 正常文字

用法:
    python examples/agent_output_coordinator.py

需安装:
    pip install requests
"""

import json
import sys
from dataclasses import dataclass

# 可选依赖，纯演示不需要
# import requests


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

    CARD_THRESHOLD = 3  # 超过 3 行结构化数据走卡片

    def decide(self, text: str, data_rows: int = 0, has_table: bool = False) -> RouteDecision:
        if has_table and data_rows > self.CARD_THRESHOLD:
            return RouteDecision(
                "card", data_rows, has_table,
                f"结构化数据 {data_rows} 行 > 阈值 → 发卡片",
            )
        elif has_table:
            return RouteDecision(
                "text", data_rows, has_table,
                f"结构化数据 {data_rows} 行 ≤ 阈值 → 文字输出",
            )
        else:
            # 兜底：检测文本中是否包含 Markdown 表格语法
            if "|" in text and "---" in text:
                return RouteDecision("card", 0, True, "检测到 Markdown 表格语法 → 转卡片")
            return RouteDecision("text", 0, False, "无结构化数据 → 正常文字")


# ── 发送器 ────────────────────────────────────

class FeishuCardSender:
    """飞书卡片发送器（需配置 Webhook URL 才真正发送）"""

    def __init__(self, webhook_url: str = ""):
        self.webhook_url = webhook_url

    def send_card(self, card: FeishuCardMessage) -> bool:
        """发送卡片消息"""
        if not self.webhook_url:
            print("[DRY RUN] 卡片内容预览:")
            print(json.dumps(card.to_card_json(), ensure_ascii=False, indent=2))
            return True

        payload = {"msg_type": "interactive", "card": card.to_card_json()}
        # ponytail: 仅示意，实际用 requests.post
        # resp = requests.post(self.webhook_url, json=payload)
        print(f"[LIVE] 发送卡片到 {self.webhook_url}")
        return True

    def send_text(self, text: str) -> bool:
        """发送纯文本消息（兜底）"""
        if not self.webhook_url:
            print(f"[DRY RUN] 文字内容:\n{text}")
            return True
        print(f"[LIVE] 发送文字到 {self.webhook_url}")
        return True


# ── Agent 输出协调器 ──────────────────────────

class AgentOutputCoordinator:
    """Agent 输出协调器：自动裁决 + 格式转换

    这是 LLM Agent 与消息平台之间的适配层。
    封装了"什么数据该发什么格式"的裁决逻辑。
    """

    def __init__(self, webhook_url: str = ""):
        self.router = OutputRouter()
        self.sender = FeishuCardSender(webhook_url)

    def output(self, text: str, data_rows: int = 0, has_table: bool = False) -> RouteDecision:
        """LLM 调用此方法输出最终回复"""
        decision = self.router.decide(text, data_rows, has_table)

        if decision.mode == "card":
            card = FeishuCardMessage(content=text, template="blue")
            self.sender.send_card(card)
        else:
            self.sender.send_text(text)

        return decision


# ── 演示 ──────────────────────────────────────

def demo():
    """三种典型场景演示"""
    agent = AgentOutputCoordinator()

    # 场景 1：日常对话 → 走文字
    print("=" * 60)
    d1 = agent.output("今天天气不错，适合写代码。")
    print(f"裁决: {d1.mode} | 原因: {d1.reason}\n")

    # 场景 2：少量结构化数据 → 走文字（≤3行）
    print("=" * 60)
    small_data = (
        "| 项目 | 状态 |\n"
        "|------|------|\n"
        "| 登录 | 完成 |\n"
        "| 注册 | 进行中 |"
    )
    d2 = agent.output(small_data, data_rows=2, has_table=True)
    print(f"裁决: {d2.mode} | 原因: {d2.reason}\n")

    # 场景 3：大量结构化数据 → 走卡片
    print("=" * 60)
    big_data = """| 服务 | 状态 | 延迟 | 错误率 |
|------|------|------|--------|
| api-gateway | ✅ | 12ms | 0.01% |
| user-svc | ✅ | 8ms | 0.00% |
| order-svc | ⚠️ | 45ms | 0.23% |
| payment-svc | ✅ | 15ms | 0.02% |
| notification | 🔴 | 120ms | 1.50% |"""
    d3 = agent.output(big_data, data_rows=5, has_table=True)
    print(f"裁决: {d3.mode} | 原因: {d3.reason}\n")

    print("=" * 60)
    print("演示完成。配置 webhook_url 即可对接真实飞书机器人。")


if __name__ == "__main__":
    demo()
