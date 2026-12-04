"""群聊挖矿插件：组队挖矿 / 主动挖矿 / 月度排行榜.

- 组队挖矿：挖矿 @群友 → 随机获得 3~5 点经验，记录一次
- 主动挖矿：开关在群内启动后，每隔 10~120 分钟自动组织一次，每次和 3~5 名群友一起挖
- 排行榜：本月挖矿次数与经验总数排行，次数优先，其次经验总数

命令走 AstrBot 标准唤醒前缀（比如面板配置的 `|`），所以群里发 `|挖矿 @xx` 即可。
"""

from __future__ import annotations

import asyncio
import random
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import At, Plain
from astrbot.api.star import Context, Star, StarTools

from .core.members import MemberPool, fetch_members_from_onebot
from .core.members import is_bot_like as _is_bot_like
from .core.storage import MiningStore


def _to_id_set(value) -> set[str]:
    """把配置里的排除名单（list 或换行/逗号分隔字符串）转成 set[str]."""
    if not value:
        return set()
    if isinstance(value, str):
        items = [v.strip() for v in value.replace(",", "\n").replace("，", "\n").split("\n")]
    else:
        items = [str(v).strip() for v in value]
    return {v for v in items if v}


class MinePlugin(Star):
    """群聊挖矿插件主类."""

    def __init__(self, context: Context):
        super().__init__(context)
        self.data_dir = Path(StarTools.get_data_dir("astrbot_plugin_mine"))
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = MiningStore(self.data_dir)
        self.pool = MemberPool(
            cache_ttl=600,
            exclude_user_ids=_to_id_set(self._cfg_exclude_ids()),
        )
        self._active_tasks: dict[str, asyncio.Task] = {}
        self._self_id: str | None = None
        logger.info("[mine] 插件初始化完成")

    def _cfg_exclude_ids(self):
        """读取配置里的额外排除名单."""
        try:
            return self.config.get("exclude_ids") or []
        except Exception:
            return []

    async def terminate(self):
        """插件卸载时停止所有主动挖矿任务."""
        for group_id, task in self._active_tasks.items():
            if not task.done():
                task.cancel()
                logger.info("[mine] 停止群 %s 的主动挖矿", group_id)
        self._active_tasks.clear()

    # ---------------- 基础工具 ----------------

    def _random_exp(self) -> int:
        """随机经验值：3~5 点."""
        return random.randint(3, 5)

    def _random_interval(self) -> int:
        """随机间隔：10~120 分钟（返回秒）."""
        return random.randint(10, 120) * 60

    def _strip_prefix(self, raw: str) -> str:
        """去掉可能残留的唤醒前缀字符，避免命令参数里带上."""
        prefixes = ("|", "!", "／", "/", "#", "$")
        raw = (raw or "").strip()
        changed = True
        while changed:
            changed = False
            for p in prefixes:
                if raw.startswith(p):
                    raw = raw[len(p):].lstrip()
                    changed = True
        return raw

    def _at_targets(self, event: AstrMessageEvent) -> list[tuple[str, str]]:
        """从消息段里取被 @ 的群友 [(user_id, nickname)]，排除 @全体."""
        out: list[tuple[str, str]] = []
        for seg in event.message_obj.message or []:
            if isinstance(seg, At):
                uid = str(getattr(seg, "qq", "") or "")
                if not uid or uid == "all":
                    continue
                name = getattr(seg, "name", None) or f"用户{uid[-4:]}"
                if (uid, name) not in out:
                    out.append((uid, name))
        return out

    # ---------------- 主动挖矿 ----------------

    async def _pick_members(self, group_id: str, count: int) -> list[tuple[str, str]]:
        """挑群友：优先 OneBot 实时全量成员，取不到回退到近期发言用户."""
        exclude = {self._self_id or ""}
        members = await fetch_members_from_onebot(self.context, group_id)
        if members:
            import random
            pool = [m for m in members if m[0] not in exclude and not _is_bot_like(*m)]
            if len(pool) <= count:
                return pool
            return random.sample(pool, count)
        # 回退：本地消息记录
        return self.pool.pick_random(group_id, count, exclude=exclude)

    async def _do_group_mining(self, group_id: str):
        """执行一次群主动挖矿."""
        try:
            selected = await self._pick_members(group_id, random.randint(3, 5))
            if not selected:
                logger.warning("[mine] 群 %s 没取到活跃群友（可能库里没记录）", group_id)
                return

            results = []
            for uid, nickname in selected:
                exp = self._random_exp()
                self.store.add_record(uid, nickname, exp)
                results.append(f"{nickname} +{exp} 经验")

            msg = "⛏️ 主动挖矿完成！\n参与成员：\n" + "\n".join(results)
            umo = f"default:GroupMessage:{group_id}"
            logger.info("[mine] 发送结果到 %s", umo)
            await self.context.send_message(
                session=umo,
                message_chain=MessageChain([Plain(msg)]),
            )
            logger.info("[mine] 群 %s 主动挖矿完成，参与 %d 人", group_id, len(selected))
        except Exception as e:
            logger.warning("[mine] 群 %s 主动挖矿失败: %s", group_id, e)

    async def _active_mining_loop(self, group_id: str):
        """群主动挖矿循环."""
        try:
            while self.store.is_active(group_id):
                interval = self._random_interval()
                logger.info("[mine] 群 %s 下次挖矿 %d 分钟后", group_id, interval // 60)
                await asyncio.sleep(interval)

                if not self.store.is_active(group_id):
                    break
                await self._do_group_mining(group_id)
        except asyncio.CancelledError:
            logger.info("[mine] 群 %s 主动挖矿已取消", group_id)
        except Exception as e:
            logger.warning("[mine] 群 %s 主动挖矿异常: %s", group_id, e)

    def _start_active_mining(self, group_id: str):
        """启动群主动挖矿任务."""
        if group_id in self._active_tasks and not self._active_tasks[group_id].done():
            logger.warning("[mine] 群 %s 已在运行", group_id)
            return
        self._active_tasks[group_id] = asyncio.create_task(self._active_mining_loop(group_id))
        logger.info("[mine] 群 %s 启动主动挖矿", group_id)

    def _stop_active_mining(self, group_id: str):
        """停止群主动挖矿任务."""
        task = self._active_tasks.pop(group_id, None)
        if task and not task.done():
            task.cancel()
        logger.info("[mine] 群 %s 停止主动挖矿", group_id)

    # ---------------- 命令 ----------------

    @filter.command("挖矿", alias={"wakuang", "一起挖矿"})
    async def cmd_mine(self, event: AstrMessageEvent, raw: str = ""):
        """组队挖矿：挖矿 @群友."""
        raw = self._strip_prefix(raw)
        targets = self._at_targets(event)
        if not targets:
            yield event.plain_result("用法：挖矿 @群友")
            return

        results = []
        for uid, nickname in targets:
            exp = self._random_exp()
            self.store.add_record(uid, nickname, exp)
            results.append(f"{nickname} 获得 {exp} 点经验")

        # 发起人也算一次
        sender_id = str(event.get_sender_id())
        sender_name = event.get_sender_name() or f"用户{sender_id[-4:]}"
        sender_exp = self._random_exp()
        self.store.add_record(sender_id, sender_name, sender_exp)
        results.append(f"{sender_name} 获得 {sender_exp} 点经验")

        yield event.plain_result("⛏️ 组队挖矿完成！\n" + "\n".join(results))

    @filter.command("主动挖矿", alias={"自动挖矿"})
    async def cmd_auto_mine(self, event: AstrMessageEvent, raw: str = ""):
        """主动挖矿开关：主动挖矿 开/关."""
        raw = self._strip_prefix(raw)
        group_id = str(event.get_group_id())
        if not group_id or group_id == "private":
            yield event.plain_result("这个命令只能在群里用")
            return

        if raw in ("开", "启动", "on"):
            self.store.set_active(group_id, True)
            self._start_active_mining(group_id)
            yield event.plain_result(
                "✅ 主动挖矿已开启！\n每隔 10~120 分钟自动组织一次，每次和 3~5 名群友一起挖。"
            )
        elif raw in ("关", "停止", "off"):
            self.store.set_active(group_id, False)
            self._stop_active_mining(group_id)
            yield event.plain_result("⛔ 主动挖矿已关闭。")
        else:
            status = "开启" if self.store.is_active(group_id) else "关闭"
            yield event.plain_result(f"当前主动挖矿状态：{status}\n用法：主动挖矿 开/关")

    @filter.command("挖矿排行榜", alias={"挖矿排行", "挖矿榜", "修炼排行榜"})
    async def cmd_ranking(self, event: AstrMessageEvent):
        """查看本月挖矿排行榜."""
        ranking = self.store.get_monthly_ranking()
        if not ranking:
            yield event.plain_result("本月还没有挖矿记录")
            return

        medals = ["🥇", "🥈", "🥉"]
        lines = ["🏆 本月挖矿排行榜\n"]
        for i, entry in enumerate(ranking[:10]):
            medal = medals[i] if i < 3 else f"{i + 1}."
            lines.append(f"{medal} {entry['nickname']}：{entry['count']} 次，{entry['total_exp']} 经验")
        yield event.plain_result("\n".join(lines))

    @filter.command("我的挖矿", alias={"挖矿统计"})
    async def cmd_my_stats(self, event: AstrMessageEvent):
        """查看自己本月的挖矿统计."""
        stats = self.store.get_user_stats(str(event.get_sender_id()))
        if stats["count"] == 0:
            yield event.plain_result("你本月还没有挖过矿")
            return
        yield event.plain_result(
            f"📊 {stats['nickname']} 的本月挖矿统计\n"
            f"挖矿次数：{stats['count']} 次\n"
            f"获得经验：{stats['total_exp']} 点"
        )