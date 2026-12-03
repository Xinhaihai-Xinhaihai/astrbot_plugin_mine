"""挖矿数据存储：群友挖矿次数 + 经验记录，按月统计."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class MiningRecord:
    """单次挖矿记录."""

    user_id: str
    nickname: str
    exp: int
    timestamp: float

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "nickname": self.nickname,
            "exp": self.exp,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MiningRecord":
        return cls(
            user_id=data["user_id"],
            nickname=data["nickname"],
            exp=data["exp"],
            timestamp=data["timestamp"],
        )


class MiningStore:
    """挖矿记录存储."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.records_file = self.data_dir / "mining_records.json"
        self.config_file = self.data_dir / "mining_config.json"
        self._records: list[MiningRecord] = []
        self._config: dict = {"active_groups": []}
        self._load()

    def _load(self):
        """加载记录和配置."""
        try:
            if self.records_file.exists():
                data = json.loads(self.records_file.read_text(encoding="utf-8"))
                self._records = [MiningRecord.from_dict(r) for r in data]
            if self.config_file.exists():
                self._config = json.loads(self.config_file.read_text(encoding="utf-8"))
        except Exception as e:
            import logging
            logging.warning(f"[wakuang] 加载失败: {e}")
            self._records = []
            self._config = {"active_groups": []}

    def _save(self):
        """保存记录和配置."""
        try:
            data = [r.to_dict() for r in self._records]
            self.records_file.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.config_file.write_text(
                json.dumps(self._config, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as e:
            import logging
            logging.warning(f"[wakuang] 保存失败: {e}")

    def add_record(self, user_id: str, nickname: str, exp: int) -> MiningRecord:
        """添加挖矿记录."""
        record = MiningRecord(
            user_id=user_id,
            nickname=nickname,
            exp=exp,
            timestamp=time.time(),
        )
        self._records.append(record)
        self._save()
        return record

    def get_monthly_ranking(self, year: int = None, month: int = None) -> list[dict]:
        """获取本月排行榜.

        排序规则：
        1. 挖矿次数降序
        2. 相同次数按经验总数降序
        """
        if year is None:
            year = datetime.now().year
        if month is None:
            month = datetime.now().month

        # 筛选本月记录
        start_time = datetime(year, month, 1).timestamp()
        if month == 12:
            end_time = datetime(year + 1, 1, 1).timestamp()
        else:
            end_time = datetime(year, month + 1, 1).timestamp()

        monthly_records = [
            r for r in self._records if start_time <= r.timestamp < end_time
        ]

        # 统计每个用户
        user_stats: dict[str, dict] = {}
        for record in monthly_records:
            uid = record.user_id
            if uid not in user_stats:
                user_stats[uid] = {
                    "user_id": uid,
                    "nickname": record.nickname,
                    "count": 0,
                    "total_exp": 0,
                }
            user_stats[uid]["count"] += 1
            user_stats[uid]["total_exp"] += record.exp
            user_stats[uid]["nickname"] = record.nickname  # 用最新昵称

        # 排序
        ranking = list(user_stats.values())
        ranking.sort(key=lambda x: (x["count"], x["total_exp"]), reverse=True)

        return ranking

    def get_user_stats(self, user_id: str, year: int = None, month: int = None) -> dict:
        """获取单个用户本月统计."""
        if year is None:
            year = datetime.now().year
        if month is None:
            month = datetime.now().month

        start_time = datetime(year, month, 1).timestamp()
        if month == 12:
            end_time = datetime(year + 1, 1, 1).timestamp()
        else:
            end_time = datetime(year, month + 1, 1).timestamp()

        user_records = [
            r
            for r in self._records
            if r.user_id == user_id and start_time <= r.timestamp < end_time
        ]

        return {
            "user_id": user_id,
            "nickname": user_records[-1].nickname if user_records else "",
            "count": len(user_records),
            "total_exp": sum(r.exp for r in user_records),
        }

    def is_active(self, group_id: str) -> bool:
        """检查群是否开启主动挖矿."""
        return group_id in self._config.get("active_groups", [])

    def set_active(self, group_id: str, active: bool):
        """设置群主动挖矿开关."""
        active_groups = self._config.get("active_groups", [])
        if active and group_id not in active_groups:
            active_groups.append(group_id)
        elif not active and group_id in active_groups:
            active_groups.remove(group_id)
        self._config["active_groups"] = active_groups
        self._save()

    def get_active_groups(self) -> list[str]:
        """获取所有开启主动挖矿的群."""
        return self._config.get("active_groups", [])