"""
会话管理器 - 保存/加载/导出会话
"""
import json
import os
from typing import Optional

SESSIONS_DIR = os.path.join(os.path.dirname(__file__), "sessions")


class SessionManager:
    def __init__(self):
        os.makedirs(SESSIONS_DIR, exist_ok=True)

    def _path(self, session_id: str) -> str:
        return os.path.join(SESSIONS_DIR, f"{session_id}.json")

    def list_sessions(self) -> list[dict]:
        """列出所有保存的会话"""
        sessions = []
        for fname in sorted(os.listdir(SESSIONS_DIR), reverse=True):
            if fname.endswith(".json"):
                try:
                    with open(os.path.join(SESSIONS_DIR, fname), "r", encoding="utf-8") as f:
                        data = json.load(f)
                    sessions.append({
                        "id": data["id"],
                        "models": [m["name"] for m in data.get("models", [])],
                        "created_at": data.get("created_at", ""),
                        "message_count": len(data.get("conversation", [])),
                    })
                except Exception:
                    pass
        return sessions

    def save(self, session_id: str, data: dict):
        """保存会话"""
        with open(self._path(session_id), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load(self, session_id: str) -> Optional[dict]:
        """加载会话"""
        path = self._path(session_id)
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def delete(self, session_id: str):
        """删除会话"""
        path = self._path(session_id)
        if os.path.exists(path):
            os.remove(path)
