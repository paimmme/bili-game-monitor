"""采集模块：按关键词 + 手游分区(tid=172) 调 bilibili-api 搜索接口
拉取每关键词综合搜索 Top N，转成数据库行"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Iterable

from bilibili_api import search

from logger import get_logger
from store import dao

_EM_RE = re.compile(r"<[^>]+>")


def _clean_title(s: str) -> str:
    """去掉搜索结果高亮用的 <em class="keyword">..</em> 标签"""
    if not s:
        return s
    return _EM_RE.sub("", s)


def _video_to_row(v: dict, snapshot_time: int, rank: int, keyword: str) -> dict:
    return {
        "snapshot_time": snapshot_time,
        "rank": rank,
        "keyword": keyword,
        "bvid": v.get("bvid") or "",
        "aid": v.get("aid"),
        "typeid": v.get("typeid"),
        "typename": v.get("typename"),
        "title": _clean_title(v.get("title") or ""),
        "description": v.get("description") or "",
        "tags": v.get("tag") or "",
        "pubdate": v.get("pubdate"),
        "duration": v.get("duration"),
        "up_name": v.get("author"),
        "up_mid": v.get("mid"),
        # search 接口字段名与排行榜略不同
        "play_count": v.get("play"),
        "danmaku_count": v.get("video_review"),
        "favorite_count": v.get("favorites"),
        "reply_count": v.get("review"),
        "cover_url": v.get("pic"),
    }


async def _search_one(
    keyword: str, zone_tid: int, order: str, page: int, max_retries: int, log
) -> list[dict]:
    """对单个关键词单页搜索，返回原生 dict 列表"""

    order_enum_map = {
        "totalrank": search.OrderVideo.TOTALRANK,
        "click": search.OrderVideo.CLICK,
        "pubdate": search.OrderVideo.PUBDATE,
        "dm": search.OrderVideo.DM,
        "stow": search.OrderVideo.STOW,
        "scores": search.OrderVideo.SCORES,
    }
    order_type = order_enum_map.get(order, search.OrderVideo.TOTALRANK)

    last_exc = None
    for attempt in range(max_retries + 1):
        try:
            res = await search.search_by_type(
                keyword=keyword,
                search_type=search.SearchObjectType.VIDEO,
                video_zone_type=zone_tid,
                order_type=order_type,
                page=page,
            )
            # 数据结构：{..., "result": [...]}
            if isinstance(res, dict):
                items = res.get("result") or []
            else:
                items = res if isinstance(res, list) else []
            # 仅保留 video 类（过滤掉多媒体/特殊类型）
            items = [it for it in items if it.get("type") == "video"]
            return items
        except Exception as e:
            last_exc = e
            wait = 3 + attempt * 3
            log.warning(
                f"搜索失败 [{keyword}] p{page} 第 {attempt + 1} 次: {e}; 等待 {wait}s 重试"
            )
            await asyncio.sleep(wait)
    log.error(f"搜索最终失败 [{keyword}] p{page}: {last_exc}")
    return []


async def collect_async(
    config: dict, dry_run: bool = False, db_path: str | None = None
) -> dict:
    """主采集协程
    config: 已解析的 config.toml（dict-like）
    返回：{snapshot_time, total, per_keyword, dry_run}
    """

    log = get_logger()

    cc = config.get("collect", {}) if isinstance(config, dict) else {}
    zone_tid = int(cc.get("zone_tid", 172))
    pages = int(cc.get("pages_per_keyword", 1))
    interval = float(cc.get("interval_seconds", 5))
    retries = int(cc.get("max_retries", 2))
    order = str(cc.get("order", "totalrank"))
    keywords: list[str] = list(cc.get("keywords", []))

    snapshot_time = int(time.time())
    log.info(
        f"开始采集：分区 tid={zone_tid}，关键词 {len(keywords)} 个，每词 {pages} 页，dry_run={dry_run}"
    )

    all_rows: list[dict] = []
    per_keyword: dict[str, int] = {}

    for i, kw in enumerate(keywords):
        kw_rows: list[dict] = []
        for page in range(1, pages + 1):
            items = await _search_one(kw, zone_tid, order, page, retries, log)
            if not items:
                break
            base_rank = (page - 1) * 42
            for idx, v in enumerate(items):
                row = _video_to_row(v, snapshot_time, base_rank + idx + 1, kw)
                if row["bvid"]:
                    kw_rows.append(row)
            if pages > 1:
                await asyncio.sleep(interval)
        per_keyword[kw] = len(kw_rows)
        log.info(f"  [{i + 1}/{len(keywords)}] {kw}: {len(kw_rows)} 条")
        all_rows.extend(kw_rows)

        if i < len(keywords) - 1:
            await asyncio.sleep(interval)

    log.info(f"采集完成：共 {len(all_rows)} 条")

    if dry_run:
        if all_rows:
            sample = all_rows[0]
            log.info(
                f"[dry-run] 样例: bvid={sample['bvid']} title={sample['title']!r} play={sample['play_count']}"
            )
        return {
            "snapshot_time": snapshot_time,
            "total": len(all_rows),
            "per_keyword": per_keyword,
            "dry_run": True,
        }

    # 入库
    inserted = dao.insert_snapshot_rows(all_rows, db_path=db_path)
    log.info(f"入库完成：尝试 {len(all_rows)} 条，写入 {inserted} 条")

    # 自动清理
    prune_days = int(
        config.get("storage", {}).get("auto_prune_days", 0)
        if isinstance(config, dict)
        else 0
    )
    if prune_days > 0:
        deleted = dao.prune_older_than(prune_days, db_path=db_path)
        if deleted:
            log.info(f"自动清理：删除 {deleted} 条 {prune_days} 天前数据")

    return {
        "snapshot_time": snapshot_time,
        "total": len(all_rows),
        "per_keyword": per_keyword,
        "dry_run": False,
        "inserted": inserted,
    }


def collect(config: dict, dry_run: bool = False, db_path: str | None = None) -> dict:
    return asyncio.run(collect_async(config, dry_run=dry_run, db_path=db_path))
