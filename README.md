# astrbot_plugin_wakuang

群聊挖矿插件（AstrBot v4）

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## 功能

- **组队挖矿**：挖矿 @群友，随机获得 3~5 点经验，记录一次
- **主动挖矿**：开关启动后，每隔 10~120 分钟自动组织一次，每次和 3~5 名群友一起挖
- **月度排行榜**：本月挖矿次数与经验总数排行，次数优先，其次经验总数

## 命令

| 命令 | 说明 |
| --- | --- |
| `挖矿 @群友` | 和指定群友一起挖矿 |
| `主动挖矿 开/关` | 启动/停止本群自动挖矿 |
| `挖矿排行榜` | 查看本月排行（前 10 名） |
| `我的挖矿` | 查看自己本月统计 |

## 安装

1. 克隆本仓库到 AstrBot 的 `data/plugins/` 目录
2. 重启 AstrBot 或在面板中重载插件
3. 在群里使用 `主动挖矿 开` 启动自动挖矿

## 数据存储

- `mining_records.json`：所有挖矿记录（用户 ID、昵称、经验、时间戳）
- `mining_config.json`：群主动挖矿开关状态

## 排行榜规则

1. 按挖矿次数降序排列
2. 相同次数按经验总数降序
3. 只统计本月数据，每月 1 日重置

## License

MIT，见 [LICENSE](LICENSE)。