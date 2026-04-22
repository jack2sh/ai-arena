# AI 竞技场 - 配置文件

# 支持的模型平台
PLATFORMS = {
    "deepseek": {
        "name": "DeepSeek",
        "url": "https://chat.deepseek.com",
        "input_selector": 'textarea[id="chat-input"]',
        "send_selector": 'div[class*="f8e9"]',
        "response_selector": 'div[class*="ds-markdown"]',
        "color": "#4D6BFE",
        "icon": "🤖",
    },
    "qwen": {
        "name": "通义千问",
        "url": "https://tongyi.aliyun.com/qianwen",
        "input_selector": 'textarea[class*="inputArea"]',
        "send_selector": 'button[class*="sendBtn"]',
        "response_selector": 'div[class*="markdown-body"]',
        "color": "#6236FF",
        "icon": "🧠",
    },
    "doubao": {
        "name": "豆包",
        "url": "https://www.doubao.com/chat",
        "input_selector": 'div[contenteditable="true"]',
        "send_selector": 'button[class*="send"]',
        "response_selector": 'div[class*="markdown"]',
        "color": "#FF6A00",
        "icon": "⚡",
    },
}

# 默认设置
DEFAULT_SETTINGS = {
    "debate_rounds": 3,           # 辩论轮次
    "debate_timeout": 120,         # 辩论单次超时（秒）
    "qa_timeout": 60,              # 问答超时（秒）
    "judge_model": None,           # 裁判模型（默认第一个添加的模型）
    "typing_delay": 0.05,          # 打字延迟（秒/字符）
    "response_wait": 2,            # 等待响应开始时间（秒）
    "response_check_interval": 1,  # 响应检查间隔（秒）
}
