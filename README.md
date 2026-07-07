# B站二次元手游监测工具

监测 B站"手机游戏"分区（tid=172）下，与"二次元手游"相关视频在站内的搜索热度变化。

## 设计取舍

B站官方**没有**"二次元手游"独立分区，最接近的官方分区是"手机游戏"（tid=172，包含所有手游）。
本工具的做法是：以"游戏名"作为话题代理——在手游分区内按指定关键词搜索，按综合排序取每词 Top 42，
作为该游戏当日的"二次元手游话题热度样本"入库。

## 项目结构

```
bili-game-monitor/
├── collector/hot.py     # 采集（bilibili-api search_by_type 封装）
├── store/
│   ├── schema.sql       # 建表 DDL
│   └── dao.py           # SQLite 访问层
├── cli/
│   ├── cli.py           # CLI 命令实现
│   └── main.py          # python -m cli.main 入口
├── logger.py            # 日志（轮转 + 控制台）
├── config.toml          # 关键词/分区/调度配置
├── data/bili.db         # SQLite 数据库（自动生成）
├── logs/                # 运行日志
└── com.bili.monitor.plist  # macOS launchd 配置
```

## 安装

```bash
cd ~/bili-game-monitor
.venv/bin/pip install -r requirements.txt   # 已装好可跳过
.venv/bin/python -m cli.main collect --dry-run   # 试跑不入库
```

## 使用

### 立即采集一次

```bash
cd ~/bili-game-monitor
.venv/bin/python -m cli.main collect              # 采集并入库
.venv/bin/python -m cli.main collect --dry-run    # 只采不入库
```

### 查看最新快照

```bash
.venv/bin/python -m cli.main list --top 20
.venv/bin/python -m cli.main list --keyword 原神 --top 10
```

### 列出近期采集

```bash
.venv/bin/python -m cli.main snapshots --limit 10
```

### 看某视频的趋势

```bash
.venv/bin/python -m cli.main trend --bvid BV1xx411c7mD --days 7
```

### 播放增量榜（最近两次快照对比）

```bash
.venv/bin/python -m cli.main top-gainers --top 20
```

### 清理旧数据

```bash
.venv/bin/python -m cli.main prune --days 60
```

## 配置

编辑 `config.toml`：

- `collect.keywords`：监测的二次元手游关键词列表（当前 15 个：原神 / 鸣潮 / 崩坏：星穹铁道 等）
- `collect.zone_tid`：分区 ID（172 = 手机游戏，不要改）
- `collect.pages_per_keyword`：每词翻几页
- `collect.interval_seconds`：关键词间请求间隔
- `collect.order`：搜索排序（`totalrank` 综合 / `click` 播放 / `pubdate` 最新 等）
- `storage.auto_prune_days`：自动清理 N 天前数据（90 表示保留 3 个月，0 = 不清理）
- `schedule.run_at`：定时采集时间（HH:MM）

## 定时任务（macOS launchd）

已配置每天 12:00 自动执行一次采集。

```bash
# 1) 用你的用户名生成实际 plist
cd ~/bili-game-monitor
sed 's#<USER>#'"$USER"'#g' com.bili.monitor.plist \
    > ~/Library/LaunchAgents/com.bili.monitor.plist

# 2) 加载
launchctl load ~/Library/LaunchAgents/com.bili.monitor.plist

# 查看状态
launchctl list | grep bili

# 立即手动触发一次
launchctl start com.bili.monitor

# 卸载
launchctl unload ~/Library/LaunchAgents/com.bili.monitor.plist
```

## 存储占用估算

- 每次快照约 630 条 × 19 字段 ≈ 230 KB
- 每天 1 次 = 230 KB/天
- 一年 ≈ 84 MB（设置 `auto_prune_days = 90` 则稳定在 ~7 MB）

## 数据字段

| 列 | 说明 |
|---|---|
| `snapshot_time` | 采样时间戳 |
| `rank` | 本快照内排名（搜索结果序号） |
| `keyword` | 命中的搜索关键词 |
| `bvid` | 视频 BV 号 |
| `title` | 视频标题（去高亮标签） |
| `tags` | 视频标签（逗号分隔） |
| `pubdate` | 视频发布时间戳 |
| `up_name` / `up_mid` | UP 主名 / UID |
| `play_count` | 播放量 |
| `danmaku_count` | 弹幕数 |
| `favorite_count` | 收藏数 |
| `reply_count` | 评论数 |

## 依赖

- `bilibili-api-python` (17.4.2)：B站 API 封装（含 WBI 签名）
- `httpx`：异步 HTTP 客户端（被 bilibili-api 用作底层请求库）
- `click`：CLI 框架
- `rich`：终端彩色表格输出
- `tomli` / `tomllib`：TOML 配置解析

## 风险与限制

- **接口变动**：B站接口调整时 `bilibili-api-python` 可能短期失效，关注库更新
- **限频**：guest 模式无 cookie，已配置 3 秒/词间隔规避风控；若出现 412 可增大 `interval_seconds`
- **数据口径**：本工具测的是"手游分区内按关键词的综合搜索结果"，不是B站官方热门榜；
  适合观察话题层面的相对热度趋势，不代表全站榜单排名
