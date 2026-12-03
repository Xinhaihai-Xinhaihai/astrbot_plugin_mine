"""群友获取：优先 OneBot 实时群成员，回退到本地消息记录.

- 实时（首选）：通过 aiocqhttp 的 CQHttp.call_action("get_group_member_list")，
  拿到群里真实成员名单（含潜水号）。
- 回退：若实时接口不可用（非 aiocqhttp 平台 / 网络异常），退回只读 AstrBot 的
  sqlite 主库 platform_message_history，从近期发言用户里挑。
"""

from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

# 机器人自身 / 平台内部账号的昵称特征
_BOT_NAME_RE = re.compile(r"(?i)\bbot\b|机器人|robot|助手|小助手|群管家|管家")


def is_bot_like(user_id: str, nickname: str) -> bool:
    """判断是不是机器人自己或平台内部账号（不挖它们）."""
    if not user_id.isdigit():
        # QQ 号都是纯数字，非数字的基本是平台内部 id
        return True
    return bool(_BOT_NAME_RE.search(nickname or ""))


def _find_main_db() -> Path | None:
    """从插件安装位置反推 AstrBot 主库路径.

    插件装在 <astrbot>/data/plugins/<plugin_name>/，主库在 <astrbot>/data/data_v4.db。
    """
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "data" / "data_v4.db"
        if candidate.exists():
            return candidate
    return None


async def fetch_members_from_onebot(context, group_id: str) -> list[tuple[str, str]]:
    """通过 OneBot 协议拿群全量成员 [(user_id, nickname)].

    走 aiocqhttp 适配器的 client，调 get_group_member_list。
    取不到时返回空列表，调用方需自行回退。
    """
    try:
        pm = getattr(context, "platform_manager", None)
        insts = getattr(pm, "get_insts", None)
        if not insts:
            return []
        for adapter in insts():
            client = getattr(adapter, "get_client", None)
            if not client:
                continue
            try:
                client = client()  # 可能是方法，取 client 对象
            except TypeError:
                pass
            call = getattr(client, "call_action", None)
            if not call:
                continue
            members = await call("get_group_member_list", group_id=int(group_id))
            out: list[tuple[str, str]] = []
            for m in members or []:
                uid = str(m.get("user_id", ""))
                nick = m.get("card") or m.get("nickname") or uid
                out.append((uid, str(nick)))
            return out
    except Exception as exc:
        import logging
        logging.debug("[mine] OneBot 取群成员失败: %s", exc)
    return []


class MemberPool:
    """群近期活跃成员池，带缓存，避免每次挖矿都查库."""

    def __init__(self, cache_ttl: int = 600, exclude_user_ids: set[str] | None = None):
        self.cache_ttl = cache_ttl
        self.exclude_user_ids = set(exclude_user_ids or set())
        self._cache: dict[str, tuple[float, list[tuple[str, str]]]] = {}

    def get_recent_speakers(self, group_id: str, days: int = 30, limit: int = 50) -> list[tuple[str, str]]:
        """返回该群近 N 天发言过的群友 [(user_id, nickname)]，已排除机器人/平台内部账号."""
        now = time.time()
        cached = self._cache.get(group_id)
        if cached and now - cached[0] < self.cache_ttl:
            return cached[1]

        db_path = _find_main_db()
        if db_path is None:
            return []

        umo = f"default:GroupMessage:{group_id}"
        cutoff = now - days * 86400
        try:
            # 只读打开，防止阻塞主进程写入
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=3)
            try:
                rows = conn.execute(
                    """
                    select sender_id, sender_name, max(updated_at) as last_seen
                    from platform_message_history
                    where user_id = ?
                      and sender_id is not null and sender_id != ''
                    group by sender_id, sender_name
                    order by last_seen desc
                    limit ?
                    """,
                    (umo, limit),
                ).fetchall()
            finally:
                conn.close()
        except Exception:
            return []

        speakers = [(str(uid), str(name or uid)) for uid, name, _ in rows]
        speakers = [
            s
            for s in speakers
            if s[0] not in self.exclude_user_ids and not is_bot_like(*s)
        ]
        self._cache[group_id] = (now, speakers)
        return speakers

    def pick_random(self, group_id: str, count: int, exclude: set[str] | None = None) -> list[tuple[str, str]]:
        """从近期活跃成员里随机挑 count 人，排除 exclude 里的 user_id."""
        import random

        speakers = self.get_recent_speakers(group_id)
        exclude = exclude or set()
        pool = [s for s in speakers if s[0] not in exclude]
        if len(pool) <= count:
            return pool
        return random.sample(pool, count)