"""
模拟浏览器管理器 - 用于开发测试，无需真实浏览器
每个模型返回模拟的 AI 回复
"""
import asyncio
import random
import logging

logger = logging.getLogger("mock_browser_manager")


MOCK_RESPONSES_QA = [
    "这是一个很好的问题。让我从多个角度来分析：\n\n首先，从技术层面来看，这个问题的核心在于理解底层机制。我们需要考虑几个关键因素：效率、可扩展性和兼容性。\n\n其次，从实践角度来说，最好的方法往往是分步骤推进，先建立基础框架，再逐步优化细节。\n\n综上所述，我建议采取渐进式的方法，在保证稳定性的前提下追求最优解。",

    "关于这个问题，我的看法如下：\n\n1. **现状分析**：目前业界对此有不同的理解和实践方案，没有放之四海而皆准的答案。\n\n2. **核心观点**：我认为关键在于找到平衡点。过度追求某一方面往往会顾此失彼。\n\n3. **建议**：建议根据具体场景灵活选择策略，同时关注长期发展趋势。",

    "让我来深入分析这个问题：\n\n从历史发展来看，类似的挑战在每个技术时代都会出现。解决方案往往不是非黑即白的，而是需要在多个维度上做出权衡。\n\n我的核心观点是：**简单可靠优于复杂高效**。一个容易理解和维护的方案，往往比表面上更高效但难以理解的方案更有价值。",

    "这个问题非常有深度！让我分享我的思考：\n\n本质上，这是一个关于**取舍**的问题。我们需要在多个相互竞争的目标之间找到最佳平衡。\n\n- 如果追求极致性能，可能需要牺牲可维护性\n- 如果追求通用性，可能无法在特定场景达到最优\n- 如果追求简洁性，可能需要更精心的设计\n\n我的建议是：先确定最重要的约束条件，然后在此基础上优化。"
]

MOCK_RESPONSES_DEBATE = [
    "我坚定地支持正方立场。理由如下：\n\n**核心论点**：从历史数据和实证研究来看，这一立场有着坚实的证据支撑。\n\n1. 实证数据表明，正方观点在80%的案例中都取得了更好的结果\n2. 理论框架也支持这一立场——效率与公平可以兼顾\n3. 反方观点忽视了关键变量，导致其论证存在系统性偏差\n\n因此，我认为正方立场更站得住脚。",

    "我不同意前一位辩手的观点，我支持反方立场。\n\n**核心反驳**：\n\n1. 前面提到的\"80%案例\"存在严重的幸存者偏差，忽略了大量失败案例\n2. 所谓\"效率与公平兼顾\"在实践中是不可能实现的——这已被无数案例证明\n3. 正方论证中的\"关键变量\"恰恰是正方自己定义的，存在循环论证\n\n**我的论点**：反方立场更加务实，承认局限性的方案才是真正可靠的方案。",

    "针对前一位的驳斥，我需要做出回应并补充新的论据：\n\n**回应反驳**：\n1. 幸存者偏差的指控并不成立——我们的数据集包含了成功和失败的案例\n2. 兼顾并不意味着对等——合理的权重分配可以同时优化多个目标\n\n**新论据**：\n- 最新研究显示，采用正方策略的团队在3年内平均产出提升了40%\n- 从博弈论角度分析，正方策略是一个纳什均衡\n\n这些新证据进一步巩固了正方立场。"
]

MOCK_JUDGE_SUMMARY = """## 裁判总结

经过仔细审视各方的论证，我的评判如下：

### 评价维度分析

| 维度 | 正方 | 反方 |
|------|------|------|
| 论点力度 | ⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ |
| 论据充分性 | ⭐⭐⭐⭐ | ⭐⭐⭐ |
| 反驳能力 | ⭐⭐⭐ | ⭐⭐⭐⭐ |
| 逻辑严密性 | ⭐⭐⭐⭐ | ⭐⭐⭐⭐ |

### 综合评判

双方都展现了出色的辩论能力。正方在论据充分性上略胜一筹，但反方在反驳能力上更为突出。

**最终判定**：本轮辩论双方势均力敌，但反方在关键反驳上更为精准，判定 **反方胜出**。

### 建议
- 正方应避免过度依赖单一数据源
- 反方可以在建设性论证上更加充实"""


class MockBrowserManager:
    def __init__(self):
        self.pages = {}
        self._counter = 0

    async def start(self):
        logger.info("模拟浏览器启动（Mock 模式）")

    async def stop(self):
        logger.info("模拟浏览器关闭")

    async def open_platform(self, platform: str) -> str:
        self._counter += 1
        page_id = f"{platform}_{self._counter}"
        self.pages[page_id] = {"platform": platform}
        logger.info(f"模拟打开 {platform}: {page_id}")
        return page_id

    async def close_page(self, page_id: str):
        self.pages.pop(page_id, None)

    async def send_message(self, page_id: str, message: str) -> str:
        page = self.pages.get(page_id)
        if not page:
            raise ValueError(f"页面不存在: {page_id}")

        platform = page_id.rsplit("_", 1)[0]

        # 模拟思考时间
        think_time = random.uniform(2, 5)
        await asyncio.sleep(think_time)

        # 判断是否为裁判提示
        if "裁判" in message or "评判" in message or "评价" in message.split("：")[0] if "：" in message else False:
            return MOCK_JUDGE_SUMMARY

        # 根据消息内容判断是问答还是辩论
        if "反驳" in message or "辩手" in message or "辩题" in message:
            return random.choice(MOCK_RESPONSES_DEBATE)
        else:
            return random.choice(MOCK_RESPONSES_QA)

    async def take_screenshot(self, page_id: str) -> bytes:
        return b""
