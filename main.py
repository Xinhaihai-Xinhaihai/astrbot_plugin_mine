"""群聊挖矿插件：组队挖矿 / 主动挖矿 / 月度排行榜.

- 组队挖矿：挖矿 @群友 → 随机获得 3~5 点经验，记录一次
- 主动挖矿：开关在群内启动后，每隔 10~120 分钟自动组织一次，每次和 3~5 名群友一起挖
- 排行榜：本月挖矿次数与经验总数排行，次数优先，其次经验总数
"""

from __future__ import annotations

import asyncio
import random
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools

from .core.storage import MiningStore


class WakuangPlugin(Star):
    """群聊挖矿插件主类."""

    def __init__(self, context: Context):
        super().__init__(context)
        self.data_dir = Path(StarTools.get_data_dir("astrbot_plugin_wakuang"))
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = MiningStore(self.data_dir)
        self._active_tasks: dict[str, asyncio.Task] = {}
        logger.info("[wakuang] 插件初始化完成")

    async def terminate(self):
        """插件卸载时停止所有主动挖矿任务."""
        for group_id, task in self._active_tasks.items():
            if not task.done():
                task.cancel()
                logger.info(f"[wakuang] 停止群 {group_id} 的主动挖矿")
        self._active_tasks.clear()

    def _random_exp(self) -> int:
        """随机经验值：3~5 点."""
        return random.randint(3, 5)

    def _random_interval(self) -> int:
        """随机间隔：10~120 分钟（返回秒）."""
        return random.randint(10, 120) * 60

    def _random_members(self, group_members: list[str]) -> list[str]:
        """随机选择 3~5 名群友."""
        if not group_members:
            return []
        count = min(random.randint(3, 5), len(group_members))
        return random.sample(group_members, count)

    async def _do_group_mining(self, group_id: str):
        """执行一次群主动挖矿."""
        try:
            # 获取群成员列表（这里需要根据实际 API 获取）
            # 暂时用占位逻辑，实际应调用 AstrBot API 获取群成员
            members = await self._get_group_members(group_id)
            if not members:
                logger.warning(f"[wakuang] 群 {group_id} 无可用成员")
                return

            selected = self._random_members(members)
            if not selected:
                logger.warning(f"[wakuang] 群 {group_id} 未能选取成员")
                return

            # 为每个成员记录挖矿
            results = []
            for member_id in selected:
                exp = self._random_exp()
                nickname = f"用户{member_id[-4:]}"  # 占位，实际应获取昵称
                self.store.add_record(member_id, nickname, exp)
                results.append(f"{nickname} +{exp}")

            # 推送结果到群
            msg = f"⛏️ 主动挖矿完成！\n参与成员：\n" + "\n".join(results)
            await self.context.send_message(
                f"default:GroupMessage:{group_id}",
                [{"type": "plain", "text": msg}],
            )
            logger.info(f"[wakuang] 群 {group_id} 主动挖矿完成，参与 {len(selected)} 人")

        except Exception as e:
            logger.warning(f"[wakuang] 群 {group_id} 主动挖矿失败: {e}")

    async def _get_group_members(self, group_id: str) -> list[str]:
        """获取群成员列表（占位实现）.

        TODO: 需要根据 AstrBot 实际 API 获取群成员
        """
        # 这里需要调用 AstrBot 的 API 获取群成员
        # 暂时返回空列表，实际实现时需要补充
        return []

    async def _active_mining_loop(self, group_id: str):
        """群主动挖矿循环."""
        try:
            while self.store.is_active(group_id):
                interval = self._random_interval()
                logger.info(f"[wakuang] 群 {group_id} 下次挖矿 {interval // 60} 分钟后")
                await asyncio.sleep(interval)

                if not self.store.is_active(group_id):
                    break

                await self._do_group_mining(group_id)
        except asyncio.CancelledError:
            logger.info(f"[wakuang] 群 {group_id} 主动挖矿已取消")
        except Exception as e:
            logger.warning(f"[wakuang] 群 {group_id} 主动挖矿异常: {e}")

    def _start_active_mining(self, group_id: str):
        """启动群主动挖矿任务."""
        if group_id in self._active_tasks and not self._active_tasks[group_id].done():
            logger.warning(f"[wakuang] 群 {group_id} 已在运行")
            return

        task = asyncio.create_task(self._active_mining_loop(group_id))
        self._active_tasks[group_id] = task
        logger.info(f"[wakuang] 群 {group_id} 启动主动挖矿")

    def _stop_active_mining(self, group_id: str):
        """停止群主动挖矿任务."""
        if group_id in self._active_tasks:
            task = self._active_tasks[group_id]
            if not task.done():
                task.cancel()
            del self._active_tasks[group_id]
            logger.info(f"[wakuang] 群 {group_id} 停止主动挖矿")

    @filter.command("挖矿", alias={"wakuang"})
    async def cmd_mine(self, event: AstrMessageEvent, raw: str = ""):
        """组队挖矿：挖矿 @群友."""
        raw = (raw or "").strip()

        # 提取被 @ 的群友
        at_users = [
            seg
            for seg in event.message_obj.message
            if seg.type == "at"
        ]

        if not at_users:
            yield event.plain_result("用法：挖矿 @群友")
            return

        # 为每个被 @ 的群友记录挖矿
        results = []
        for at_user in at_users:
            target_id = str(at_user.qq)
            target_nickname = at_user.name or f"用户{target_id[-4:]}"
            exp = self._random_exp()
            self.store.add_record(target_id, target_nickname, exp)
            results.append(f"{target_nickname} 获得 {exp} 点经验")

        # 自己也参与
        sender_id = str(event.get_sender_id())
        sender_nickname = event.get_sender_name() or f"用户{sender_id[-4:]}"
        sender_exp = self._random_exp()
        self.store.add_record(sender_id, sender_nickname, sender_exp)
        results.append(f"{sender_nickname} 获得 {sender_exp} 点经验")

        msg = "⛏️ 组队挖矿完成！\n" + "\n".join(results)
        yield event.plain_result(msg)

    @filter.command("主动挖矿", alias={"自动挖矿"})
    async def cmd_auto_mine(self, event: AstrMessageEvent, raw: str = ""):
        """主动挖矿开关：主动挖矿 开/关."""
        raw = (raw or "").strip()
        group_id = str(event.get_group_id())

        if not group_id or group_id == "private":
            yield event.plain_result("这个命令只能在群里用")
            return

        if raw in ("开", "启动", "on"):
            self.store.set_active(group_id, True)
            self._start_active_mining(group_id)
            yield event.plain_result(
                f"✅ 主动挖矿已开启！\n每隔 10~120 分钟自动组织一次，每次和 3~5 名群友一起挖。"
            )
        elif raw in ("关", "停止", "off"):
            self.store.set_active(group_id, False)
            self._stop_active_mining(group_id)
            yield event.plain_result("⛔ 主动挖矿已关闭。")
        else:
            status = "开启" if self.store.is_active(group_id) else "关闭"
            yield event.plain_result(
                f"当前主动挖矿状态：{status}\n用法：主动挖矿 开/关"
            )

    @filter.command("挖矿排行榜", alias={"挖矿排行", "挖矿榜", "修炼排行榜"})
    async def cmd_ranking(self, event: AstrMessageEvent):
        """查看本月挖矿排行榜."""
        ranking = self.store.get_monthly_ranking()

        if not ranking:
            yield event.plain_result("本月还没有挖矿记录")
            return

        # 取前 10 名
        top_10 = ranking[:10]
        lines = ["🏆 本月挖矿排行榜\n"]
        medals = ["🥇", "🥈", "🥉"]
        for i, entry in enumerate(top_10):
            if i < 3:
                medal = medals[i]
            else:
                medal = f"{i + 1}."
            lines.append(
                f"{medal} {entry['nickname']}：{entry['count']} 次，{entry['total_exp']} 经验"
            )

        yield event.plain_result("\n".join(lines))

    @filter.command("我的挖矿", alias={"挖矿统计"})
    async def cmd_my_stats(self, event: AstrMessageEvent):
        """查看自己本月的挖矿统计."""
        user_id = str(event.get_sender_id())
        stats = self.store.get_user_stats(user_id)

        if stats["count"] == 0:
            yield event.plain_result("你本月还没有挖过矿")
            return

        msg = (
            f"📊 {stats['nickname']} 的本月挖矿统计\n"
            f"挖矿次数：{stats['count']} 次\n"
            f"获得经验：{stats['total_exp']} 点"
        )
        yield event.plain_result(msg)