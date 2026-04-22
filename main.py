"""
AI 竞技场 - 主应用
支持 AI 问答和辩论，通过浏览器自动化对接 DeepSeek/Qwen/豆包等平台

启动方式：
  真实模式：  python3.11 main.py
  模拟模式：  python3.11 main.py --mock
"""
import asyncio
import json
import uuid
import time
import os
import logging
import argparse
from datetime import datetime
from typing import Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from config import PLATFORMS, DEFAULT_SETTINGS
from browser_manager import BrowserManager
from mock_browser_manager import MockBrowserManager
from session_manager import SessionManager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ai-arena")

# 解析命令行参数
parser = argparse.ArgumentParser()
parser.add_argument("--mock", action="store_true", help="使用模拟模式（无需真实浏览器）")
parser.add_argument("--host", default="0.0.0.0", help="监听地址")
parser.add_argument("--port", type=int, default=8000, help="监听端口")
args, _ = parser.parse_known_args()

MOCK_MODE = args.mock

# ---- 全局状态 ----
browser_manager: Optional[BrowserManager] = None
session_manager: SessionManager = SessionManager()


class ArenaState:
    """竞技场运行时状态"""
    def __init__(self):
        self.models: list[dict] = []          # 已添加的模型列表
        self.judge_model: Optional[dict] = None
        self.mode: str = "idle"                # idle / qa / debate
        self.conversation: list[dict] = []     # 对话记录
        self.settings: dict = DEFAULT_SETTINGS.copy()
        self.is_running: bool = False
        self.current_task: Optional[asyncio.Task] = None
        self.ws_connections: list[WebSocket] = []

    def reset(self):
        self.mode = "idle"
        self.is_running = False
        self.current_task = None


arena_state = ArenaState()


# ---- 数据模型 ----
class AddModelRequest(BaseModel):
    platform: str       # deepseek / qwen / doubao

class QaRequest(BaseModel):
    question: str

class DebateRequest(BaseModel):
    topic: str

class SettingsRequest(BaseModel):
    debate_rounds: Optional[int] = None
    debate_timeout: Optional[int] = None
    qa_timeout: Optional[int] = None
    judge_model: Optional[str] = None
    typing_delay: Optional[float] = None

class JudgeRequest(BaseModel):
    model_name: str     # 设置为裁判的模型名称


# ---- 生命周期 ----
@asynccontextmanager
async def lifespan(app: FastAPI):
    global browser_manager
    logger.info("🚀 AI 竞技场启动中...")
    if MOCK_MODE:
        logger.info("📋 模拟模式已启用")
        browser_manager = MockBrowserManager()
    else:
        browser_manager = BrowserManager()
    await browser_manager.start()
    yield
    logger.info("👋 AI 竞技场关闭中...")
    if browser_manager:
        await browser_manager.stop()


app = FastAPI(title="AI 竞技场", lifespan=lifespan)


# ---- WebSocket 广播 ----
async def broadcast(data: dict):
    msg = json.dumps(data, ensure_ascii=False)
    disconnected = []
    for ws in arena_state.ws_connections:
        try:
            await ws.send_text(msg)
        except Exception:
            disconnected.append(ws)
    for ws in disconnected:
        arena_state.ws_connections.remove(ws)


# ---- API 路由 ----
@app.get("/", response_class=HTMLResponse)
async def index():
    with open("static/index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.get("/api/platforms")
async def get_platforms():
    """获取支持的平台列表"""
    return {
        "platforms": {
            k: {"name": v["name"], "color": v["color"], "icon": v["icon"]}
            for k, v in PLATFORMS.items()
        }
    }


@app.get("/api/models")
async def get_models():
    """获取已添加的模型列表"""
    return {
        "models": arena_state.models,
        "judge": arena_state.judge_model,
    }


@app.post("/api/models")
async def add_model(req: AddModelRequest):
    """添加一个模型到竞技场"""
    if req.platform not in PLATFORMS:
        raise HTTPException(400, f"不支持的平台: {req.platform}")

    # 检查是否已添加
    for m in arena_state.models:
        if m["platform"] == req.platform:
            raise HTTPException(400, f"{PLATFORMS[req.platform]['name']} 已在竞技场中")

    platform_info = PLATFORMS[req.platform]

    # 启动浏览器并登录
    try:
        page_id = await browser_manager.open_platform(req.platform)
    except Exception as e:
        raise HTTPException(500, f"无法打开 {platform_info['name']}: {str(e)}")

    model = {
        "id": str(uuid.uuid4())[:8],
        "platform": req.platform,
        "name": platform_info["name"],
        "color": platform_info["color"],
        "icon": platform_info["icon"],
        "page_id": page_id,
        "status": "ready",
    }
    arena_state.models.append(model)

    # 默认第一个模型为裁判
    if arena_state.judge_model is None:
        arena_state.judge_model = model
        model["is_judge"] = True

    await broadcast({"type": "models_updated", "models": arena_state.models, "judge": arena_state.judge_model})
    return {"model": model, "judge": arena_state.judge_model}


@app.delete("/api/models/{model_id}")
async def remove_model(model_id: str):
    """移除一个模型"""
    model = None
    for m in arena_state.models:
        if m["id"] == model_id:
            model = m
            break
    if not model:
        raise HTTPException(404, "模型不存在")

    arena_state.models.remove(model)
    await browser_manager.close_page(model["page_id"])

    # 如果移除的是裁判，重新指定
    if arena_state.judge_model and arena_state.judge_model["id"] == model_id:
        arena_state.judge_model = arena_state.models[0] if arena_state.models else None
        if arena_state.judge_model:
            arena_state.judge_model["is_judge"] = True

    await broadcast({"type": "models_updated", "models": arena_state.models, "judge": arena_state.judge_model})
    return {"ok": True}


@app.post("/api/models/{model_id}/judge")
async def set_judge(model_id: str):
    """设置裁判"""
    model = None
    for m in arena_state.models:
        if m["id"] == model_id:
            model = m
            break
    if not model:
        raise HTTPException(404, "模型不存在")

    # 清除旧裁判标记
    if arena_state.judge_model:
        for m in arena_state.models:
            m.pop("is_judge", None)

    arena_state.judge_model = model
    model["is_judge"] = True

    await broadcast({"type": "models_updated", "models": arena_state.models, "judge": arena_state.judge_model})
    return {"judge": model}


@app.get("/api/settings")
async def get_settings():
    return arena_state.settings


@app.post("/api/settings")
async def update_settings(req: SettingsRequest):
    if req.debate_rounds is not None:
        arena_state.settings["debate_rounds"] = req.debate_rounds
    if req.debate_timeout is not None:
        arena_state.settings["debate_timeout"] = req.debate_timeout
    if req.qa_timeout is not None:
        arena_state.settings["qa_timeout"] = req.qa_timeout
    if req.judge_model is not None:
        arena_state.settings["judge_model"] = req.judge_model
    if req.typing_delay is not None:
        arena_state.settings["typing_delay"] = req.typing_delay

    await broadcast({"type": "settings_updated", "settings": arena_state.settings})
    return arena_state.settings


@app.get("/api/conversation")
async def get_conversation():
    return {"conversation": arena_state.conversation}


@app.delete("/api/conversation")
async def clear_conversation():
    arena_state.conversation = []
    await broadcast({"type": "conversation_cleared"})
    return {"ok": True}


# ---- 问答模式 ----
@app.post("/api/qa")
async def start_qa(req: QaRequest):
    if arena_state.is_running:
        raise HTTPException(400, "竞技场正在运行中")
    if not arena_state.models:
        raise HTTPException(400, "请先添加至少一个模型")

    arena_state.is_running = True
    arena_state.mode = "qa"

    task = asyncio.create_task(_run_qa(req.question))
    arena_state.current_task = task

    return {"status": "started", "mode": "qa"}


async def _run_qa(question: str):
    """执行问答：所有模型依次回答同一问题"""
    timeout = arena_state.settings["qa_timeout"]

    # 记录问题
    arena_state.conversation.append({
        "role": "user",
        "content": question,
        "timestamp": datetime.now().isoformat(),
    })
    await broadcast({"type": "new_message", "message": arena_state.conversation[-1]})

    for model in arena_state.models:
        if not arena_state.is_running:
            break
        try:
            model["status"] = "thinking"
            await broadcast({"type": "model_status", "model_id": model["id"], "status": "thinking"})

            response = await asyncio.wait_for(
                browser_manager.send_message(model["page_id"], question),
                timeout=timeout
            )

            arena_state.conversation.append({
                "role": "assistant",
                "model_id": model["id"],
                "model_name": model["name"],
                "content": response,
                "timestamp": datetime.now().isoformat(),
            })
            model["status"] = "ready"

        except asyncio.TimeoutError:
            arena_state.conversation.append({
                "role": "assistant",
                "model_id": model["id"],
                "model_name": model["name"],
                "content": "⏰ 回答超时",
                "timestamp": datetime.now().isoformat(),
                "timeout": True,
            })
            model["status"] = "timeout"

        except Exception as e:
            arena_state.conversation.append({
                "role": "assistant",
                "model_id": model["id"],
                "model_name": model["name"],
                "content": f"❌ 错误: {str(e)}",
                "timestamp": datetime.now().isoformat(),
                "error": True,
            })
            model["status"] = "error"

        await broadcast({"type": "new_message", "message": arena_state.conversation[-1]})
        await broadcast({"type": "model_status", "model_id": model["id"], "status": model["status"]})

    # 裁判总结
    if arena_state.judge_model and arena_state.is_running:
        await _run_judge_summary(question)

    arena_state.reset()
    await broadcast({"type": "arena_finished", "mode": "qa"})


async def _run_judge_summary(context: str):
    """裁判总结"""
    judge = arena_state.judge_model
    if not judge:
        return

    judge["status"] = "judging"
    await broadcast({"type": "model_status", "model_id": judge["id"], "status": "judging"})

    # 构建裁判提示
    answers_text = ""
    for msg in arena_state.conversation:
        if msg["role"] == "assistant" and msg.get("model_name") != judge["name"]:
            answers_text += f"\n【{msg['model_name']}】: {msg['content']}\n"

    judge_prompt = f"""请作为裁判，对以下AI模型的回答进行总结和评价：

问题：{context}

各模型回答：{answers_text}

请从以下角度进行评价：
1. 准确性：哪个模型的回答最准确？
2. 完整性：哪个模型的回答最全面？
3. 逻辑性：哪个模型的推理最清晰？
4. 创造性：哪个模型的回答最有创意？

最后给出你的综合评价和排名。"""

    try:
        response = await asyncio.wait_for(
            browser_manager.send_message(judge["page_id"], judge_prompt),
            timeout=arena_state.settings["debate_timeout"],
        )
        arena_state.conversation.append({
            "role": "judge",
            "model_id": judge["id"],
            "model_name": judge["name"],
            "content": response,
            "timestamp": datetime.now().isoformat(),
        })
    except asyncio.TimeoutError:
        arena_state.conversation.append({
            "role": "judge",
            "model_id": judge["id"],
            "model_name": judge["name"],
            "content": "⏰ 裁判总结超时",
            "timestamp": datetime.now().isoformat(),
            "timeout": True,
        })
    except Exception as e:
        arena_state.conversation.append({
            "role": "judge",
            "model_id": judge["id"],
            "model_name": judge["name"],
            "content": f"❌ 裁判错误: {str(e)}",
            "timestamp": datetime.now().isoformat(),
            "error": True,
        })

    judge["status"] = "ready"
    await broadcast({"type": "new_message", "message": arena_state.conversation[-1]})
    await broadcast({"type": "model_status", "model_id": judge["id"], "status": "ready"})


# ---- 辩论模式 ----
@app.post("/api/debate")
async def start_debate(req: DebateRequest):
    if arena_state.is_running:
        raise HTTPException(400, "竞技场正在运行中")
    if len(arena_state.models) < 2:
        raise HTTPException(400, "辩论至少需要 2 个模型")

    arena_state.is_running = True
    arena_state.mode = "debate"

    task = asyncio.create_task(_run_debate(req.topic))
    arena_state.current_task = task

    return {"status": "started", "mode": "debate"}


async def _run_debate(topic: str):
    """执行辩论：模型轮流发言"""
    rounds = arena_state.settings["debate_rounds"]
    timeout = arena_state.settings["debate_timeout"]

    # 记录辩题
    arena_state.conversation.append({
        "role": "topic",
        "content": topic,
        "timestamp": datetime.now().isoformat(),
    })
    await broadcast({"type": "new_message", "message": arena_state.conversation[-1]})

    debaters = [m for m in arena_state.models if not m.get("is_judge")]
    if len(debaters) < 2:
        # 如果只有2个模型且其中一个是裁判，让裁判也参与辩论
        debaters = list(arena_state.models)

    for round_num in range(1, rounds + 1):
        if not arena_state.is_running:
            break

        arena_state.conversation.append({
            "role": "system",
            "content": f"--- 第 {round_num}/{rounds} 轮 ---",
            "timestamp": datetime.now().isoformat(),
        })
        await broadcast({"type": "new_message", "message": arena_state.conversation[-1]})

        for model in debaters:
            if not arena_state.is_running:
                break

            try:
                model["status"] = "thinking"
                await broadcast({"type": "model_status", "model_id": model["id"], "status": "thinking"})

                # 构建辩论提示
                if round_num == 1 and len(arena_state.conversation) <= 3:
                    debate_prompt = f"""请就以下辩题发表你的观点（正方或反方均可），论述要清晰有力：

辩题：{topic}

请直接发表你的观点和论证。"""
                else:
                    # 后续轮次需要引用之前的发言
                    history = _get_recent_debate_history(model["id"], limit=4)
                    debate_prompt = f"""辩题：{topic}

之前的发言记录：
{history}

请针对其他辩手的观点进行反驳或补充，同时维护自己的立场。要提出新的论据。"""

                response = await asyncio.wait_for(
                    browser_manager.send_message(model["page_id"], debate_prompt),
                    timeout=timeout,
                )

                arena_state.conversation.append({
                    "role": "debater",
                    "model_id": model["id"],
                    "model_name": model["name"],
                    "round": round_num,
                    "content": response,
                    "timestamp": datetime.now().isoformat(),
                })
                model["status"] = "ready"

            except asyncio.TimeoutError:
                arena_state.conversation.append({
                    "role": "debater",
                    "model_id": model["id"],
                    "model_name": model["name"],
                    "round": round_num,
                    "content": "⏰ 发言超时",
                    "timestamp": datetime.now().isoformat(),
                    "timeout": True,
                })
                model["status"] = "timeout"

            except Exception as e:
                arena_state.conversation.append({
                    "role": "debater",
                    "model_id": model["id"],
                    "model_name": model["name"],
                    "round": round_num,
                    "content": f"❌ 错误: {str(e)}",
                    "timestamp": datetime.now().isoformat(),
                    "error": True,
                })
                model["status"] = "error"

            await broadcast({"type": "new_message", "message": arena_state.conversation[-1]})
            await broadcast({"type": "model_status", "model_id": model["id"], "status": model["status"]})

    # 辩论结束，裁判总结
    if arena_state.judge_model and arena_state.is_running:
        await _run_debate_judge(topic)

    arena_state.reset()
    await broadcast({"type": "arena_finished", "mode": "debate"})


def _get_recent_debate_history(exclude_model_id: str, limit: int = 4) -> str:
    """获取最近的辩论记录"""
    history_msgs = [
        msg for msg in arena_state.conversation
        if msg["role"] == "debater" and msg.get("model_id") != exclude_model_id
    ]
    recent = history_msgs[-limit:]
    result = ""
    for msg in recent:
        result += f"【{msg['model_name']}（第{msg['round']}轮）】: {msg['content']}\n\n"
    return result if result else "（暂无其他辩手发言）"


async def _run_debate_judge(topic: str):
    """辩论裁判总结"""
    judge = arena_state.judge_model
    if not judge:
        return

    judge["status"] = "judging"
    await broadcast({"type": "model_status", "model_id": judge["id"], "status": "judging"})

    # 收集所有辩手发言
    debate_text = ""
    for msg in arena_state.conversation:
        if msg["role"] == "debater":
            debate_text += f"\n【{msg['model_name']}（第{msg['round']}轮）】: {msg['content']}\n"

    judge_prompt = f"""请作为辩论裁判，对以下辩论进行总结和评判：

辩题：{topic}

辩论记录：{debate_text}

请从以下维度评判：
1. 论点力度：谁的论点最有说服力？
2. 论据充分性：谁的论据最充分？
3. 反驳能力：谁的反驳最犀利？
4. 逻辑严密性：谁的论证最严谨？
5. 表达清晰度：谁的表达最清晰？

最后给出你的胜负判定和理由。"""

    try:
        response = await asyncio.wait_for(
            browser_manager.send_message(judge["page_id"], judge_prompt),
            timeout=arena_state.settings["debate_timeout"],
        )
        arena_state.conversation.append({
            "role": "judge",
            "model_id": judge["id"],
            "model_name": judge["name"],
            "content": response,
            "timestamp": datetime.now().isoformat(),
        })
    except asyncio.TimeoutError:
        arena_state.conversation.append({
            "role": "judge",
            "model_id": judge["id"],
            "model_name": judge["name"],
            "content": "⏰ 裁判总结超时",
            "timestamp": datetime.now().isoformat(),
            "timeout": True,
        })
    except Exception as e:
        arena_state.conversation.append({
            "role": "judge",
            "model_id": judge["id"],
            "model_name": judge["name"],
            "content": f"❌ 裁判错误: {str(e)}",
            "timestamp": datetime.now().isoformat(),
            "error": True,
        })

    judge["status"] = "ready"
    await broadcast({"type": "new_message", "message": arena_state.conversation[-1]})
    await broadcast({"type": "model_status", "model_id": judge["id"], "status": "ready"})


@app.post("/api/stop")
async def stop_arena():
    """停止当前竞技"""
    arena_state.is_running = False
    if arena_state.current_task:
        arena_state.current_task.cancel()
    arena_state.reset()
    for m in arena_state.models:
        m["status"] = "ready"
    await broadcast({"type": "arena_stopped"})
    return {"ok": True}


# ---- 会话管理 ----
@app.get("/api/sessions")
async def list_sessions():
    return {"sessions": session_manager.list_sessions()}


@app.post("/api/sessions/save")
async def save_session():
    """保存当前会话"""
    session_id = str(uuid.uuid4())[:8]
    session_data = {
        "id": session_id,
        "models": [{k: v for k, v in m.items() if k != "page_id"} for m in arena_state.models],
        "judge": {k: v for k, v in arena_state.judge_model.items() if k != "page_id"} if arena_state.judge_model else None,
        "conversation": arena_state.conversation,
        "settings": arena_state.settings,
        "created_at": datetime.now().isoformat(),
    }
    session_manager.save(session_id, session_data)
    return {"session_id": session_id}


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str):
    data = session_manager.load(session_id)
    if not data:
        raise HTTPException(404, "会话不存在")
    return data


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str):
    session_manager.delete(session_id)
    return {"ok": True}


@app.get("/api/sessions/{session_id}/export")
async def export_session(session_id: str, format: str = "json"):
    """导出会话"""
    data = session_manager.load(session_id)
    if not data:
        raise HTTPException(404, "会话不存在")

    if format == "markdown" or format == "md":
        md_content = _session_to_markdown(data)
        return JSONResponse({
            "content": md_content,
            "filename": f"arena-{session_id}.md",
        })
    else:
        return JSONResponse({
            "content": json.dumps(data, ensure_ascii=False, indent=2),
            "filename": f"arena-{session_id}.json",
        })


def _session_to_markdown(data: dict) -> str:
    """将会话转为 Markdown"""
    lines = ["# AI 竞技场 - 会话记录\n"]
    lines.append(f"**时间**: {data.get('created_at', 'N/A')}\n")

    # 模型列表
    lines.append("## 参赛模型\n")
    for m in data.get("models", []):
        judge_tag = " 👑裁判" if m.get("is_judge") else ""
        lines.append(f"- {m['icon']} {m['name']}{judge_tag}")
    lines.append("")

    # 对话
    lines.append("## 对话记录\n")
    for msg in data.get("conversation", []):
        role = msg["role"]
        if role == "user":
            lines.append(f"### 🙋 用户提问\n\n{msg['content']}\n")
        elif role == "topic":
            lines.append(f"### 🎯 辩题\n\n{msg['content']}\n")
        elif role == "system":
            lines.append(f"*{msg['content']}*\n")
        elif role == "assistant":
            lines.append(f"### {msg.get('model_name', 'AI')}\n\n{msg['content']}\n")
        elif role == "debater":
            lines.append(f"### {msg.get('model_name', '辩手')}（第{msg.get('round', '?')}轮）\n\n{msg['content']}\n")
        elif role == "judge":
            lines.append(f"### 👑 裁判 {msg.get('model_name', '')}\n\n{msg['content']}\n")

    return "\n".join(lines)


# ---- WebSocket ----
@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    arena_state.ws_connections.append(ws)
    try:
        while True:
            data = await ws.receive_text()
            # 处理心跳
            if data == "ping":
                await ws.send_text("pong")
    except WebSocketDisconnect:
        arena_state.ws_connections.remove(ws)


# ---- 静态文件 ----
app.mount("/static", StaticFiles(directory="static"), name="static")


# ---- 启动入口 ----
if __name__ == "__main__":
    import uvicorn
    mode_label = "模拟模式" if MOCK_MODE else "真实模式"
    logger.info(f"🚀 AI 竞技场 [{mode_label}] 启动于 http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
