"""CLI 入口：collect / list / snapshots / trend / top-gainers / prune
用法：python -m cli collect [--dry-run]
     python -m cli list --top 20
     ...
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from datetime import datetime

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore

import click
from rich.console import Console
from rich.table import Table

# 让 `python -m cli.main` 能找到项目根模块
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from collector import hot  # noqa: E402
from store import dao  # noqa: E402
from logger import get_logger  # noqa: E402


CONFIG_PATH = _PROJECT_ROOT / "config.toml"
console = Console()


def _load_config() -> dict:
    if not CONFIG_PATH.exists():
        raise click.ClickException(f"配置文件不存在: {CONFIG_PATH}")
    with open(CONFIG_PATH, "rb") as f:
        return tomllib.load(f)


def _resolve_db_path(config: dict) -> str:
    p = config.get("storage", {}).get("db_path") or str(
        _PROJECT_ROOT / "data" / "bili.db"
    )
    p = p.replace("~", str(Path.home()))
    return p


def _fmt_play(n) -> str:
    if n is None:
        return "-"
    n = int(n)
    if n >= 1_0000_0000:
        return f"{n / 1_0000_0000:.2f}亿"
    if n >= 1_0000:
        return f"{n / 1_0000:.1f}万"
    return str(n)


def _fmt_ts(ts: int) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


@click.group()
@click.option("--verbose", is_flag=True, help="输出调试日志")
def cli(verbose):
    "B站二次元手游监测 CLI"
    if verbose:
        import logging

        get_logger(logging.DEBUG)


@cli.command()
@click.option("--dry-run", is_flag=True, help="只采集不入库")
def collect(dry_run):
    "立即采集一次"
    config = _load_config()
    db_path = _resolve_db_path(config)
    dao.init_db(db_path)
    result = hot.collect(config, dry_run=dry_run, db_path=db_path)
    console.print(
        f"\n[bold green]采集完成[/]：快照时间 {datetime.fromtimestamp(result['snapshot_time'])}"
    )
    console.print(f"总条数 {result['total']} 条 | dry_run={result['dry_run']}")
    table = Table(title="每个关键词采集数")
    table.add_column("关键词")
    table.add_column("条数", justify="right")
    for kw, n in result["per_keyword"].items():
        table.add_row(kw, str(n))
    console.print(table)


@cli.command(name="list")
@click.option("--top", default=20, show_default=True, help="显示前 N 条")
@click.option("--keyword", default=None, help="按关键词过滤")
@click.option(
    "--snapshot",
    "snapshot_ts",
    type=int,
    default=None,
    help="指定快照时间戳；缺省取最新",
)
def list_cmd(top, keyword, snapshot_ts):
    "查看某次快照的视频"
    config = _load_config()
    db_path = _resolve_db_path(config)
    rows = dao.snapshot_rows(snapshot_time=snapshot_ts, limit=500, db_path=db_path)
    if snapshot_ts is None and rows:
        snap_time = rows[0]["snapshot_time"] if rows else None
    else:
        snap_time = snapshot_ts
    if keyword:
        rows = [r for r in rows if r.get("keyword") == keyword]
    rows = rows[:top]

    if not rows:
        console.print("[yellow]无数据[/]")
        return

    snap_label = (
        _fmt_ts(int((snap_time or rows[0]["snapshot_time"])))
        if snap_time is None or not snap_time
        else _fmt_ts(int(snap_time))
    )
    table = Table(title=f"快照 {snap_label} - Top{len(rows)}")
    for col in ("排名", "关键词", "标题", "UP主", "播放", "弹幕", "收藏", "发布"):
        table.add_column(col, overflow="fold")
    for r in rows:
        table.add_row(
            str(r["rank"]),
            r["keyword"],
            r["title"][:40],
            r["up_name"] or "-",
            _fmt_play(r["play_count"]),
            _fmt_play(r["danmaku_count"]),
            _fmt_play(r["favorite_count"]),
            _fmt_ts(int(r["pubdate"])) if r.get("pubdate") else "-",
        )
    console.print(table)


@cli.command()
@click.option("--limit", default=10, show_default=True)
def snapshots(limit):
    "列出最近 N 次采集快照"
    config = _load_config()
    db_path = _resolve_db_path(config)
    rows = dao.list_snapshots(limit=limit, db_path=db_path)
    if not rows:
        console.print("[yellow]尚无快照[/]")
        return
    table = Table(title=f"最近 {len(rows)} 次快照")
    table.add_column("时间")
    table.add_column("关键词数", justify="right")
    table.add_column("视频数", justify="right")
    table.add_column("总播放", justify="right")
    for r in rows:
        table.add_row(
            _fmt_ts(int(r["snapshot_time"])),
            str(r["keyword_count"]),
            str(r["video_count"]),
            _fmt_play(r["total_play"]),
        )
    console.print(table)


@cli.command()
@click.option("--bvid", required=True, help="视频 BV 号（如 BV1xx411c7mD）")
@click.option("--days", default=7, show_default=True, help="回溯 N 天")
def trend(bvid, days):
    "看指定视频的趋势"
    config = _load_config()
    db_path = _resolve_db_path(config)
    rows = dao.trend_for_bvid(bvid, days=days, db_path=db_path)
    if not rows:
        console.print(f"[yellow]找不到 BV={bvid} 在最近 {days} 天的数据[/]")
        return
    table = Table(title=f"{bvid} 近 {days} 天趋势")
    for col in ("时间", "关键词", "排名", "播放", "弹幕", "收藏", "评论", "UP主"):
        table.add_column(col)
    for r in rows:
        table.add_row(
            _fmt_ts(int(r["snapshot_time"])),
            r["keyword"] or "-",
            str(r["rank"]),
            _fmt_play(r["play_count"]),
            _fmt_play(r["danmaku_count"]),
            _fmt_play(r["favorite_count"]),
            _fmt_play(r["reply_count"]),
            r["up_name"] or "-",
        )
    console.print(table)


@cli.command(name="top-gainers")
@click.option("--days", default=1, show_default=True, help="对比最近两次快照间隔")
@click.option("--top", default=20, show_default=True)
def top_gainers(days, top):
    "播放增量榜"
    config = _load_config()
    db_path = _resolve_db_path(config)
    rows = dao.top_gainers_by_play(days=days, top=top, db_path=db_path)
    if not rows:
        console.print("[yellow]需要至少两次快照才能对比增量[/]")
        return
    table = Table(title="播放增量榜（最近两次快照对比）")
    for col in ("标题", "UP主", "现播放", "上次播放", "增量"):
        table.add_column(col, overflow="fold")
    for r in rows:
        delta = int(r["delta_play"] or 0)
        color = "green" if delta >= 0 else "red"
        sign = "+" if delta >= 0 else ""
        table.add_row(
            (r["title"] or "")[:38],
            r["up_name"] or "-",
            _fmt_play(r["cur_play"]),
            _fmt_play(r["prev_play"]),
            f"[{color}]{sign}{_fmt_play(delta)}[/]",
        )
    console.print(table)


@cli.command()
@click.option("--days", default=30, show_default=True, help="清理 N 天前的数据")
def prune(days):
    "清理旧数据"
    config = _load_config()
    db_path = _resolve_db_path(config)
    n = dao.prune_older_than(days=days, db_path=db_path)
    console.print(f"[green]已删除 {n} 条 {days} 天前数据[/]")


if __name__ == "__main__":
    cli()
