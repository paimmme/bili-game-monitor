"""数据访问层：SQLite 连接、建表、写入/查询"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")
_DEFAULT_DB = Path.home() / "bili-game-monitor" / "data" / "bili.db"


def _resolve_db_path(db_path: Optional[str | os.PathLike] = None) -> Path:
    if db_path:
        return Path(db_path)
    env_path = os.environ.get("BILI_DB_PATH")
    if env_path:
        return Path(env_path)
    return _DEFAULT_DB


def get_conn(db_path: Optional[str | os.PathLike] = None) -> sqlite3.Connection:
    p = _resolve_db_path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db(db_path: Optional[str | os.PathLike] = None) -> Path:
    p = _resolve_db_path(db_path)
    conn = get_conn(p)
    try:
        with open(_SCHEMA_PATH, "r", encoding="utf-8") as f:
            conn.executescript(f.read())
        conn.commit()
    finally:
        conn.close()
    return p


def insert_snapshot_rows(
    rows: Iterable[dict], db_path: Optional[str | os.PathLike] = None
) -> int:
    """插入一批快照行（同一 snapshot_time），返回成功条数"""

    rows = list(rows)
    if not rows:
        return 0

    sql = """
        INSERT OR IGNORE INTO hot_videos (
            snapshot_time, rank, keyword, bvid, aid, typeid, typename,
            title, description, tags, pubdate, duration,
            up_name, up_mid,
            play_count, danmaku_count, favorite_count, reply_count,
            cover_url
        ) VALUES (
            :snapshot_time, :rank, :keyword, :bvid, :aid, :typeid, :typename,
            :title, :description, :tags, :pubdate, :duration,
            :up_name, :up_mid,
            :play_count, :danmaku_count, :favorite_count, :reply_count,
            :cover_url
        )
    """
    bindings = [
        {
            "snapshot_time": r["snapshot_time"],
            "rank": r["rank"],
            "keyword": r["keyword"],
            "bvid": r["bvid"],
            "aid": r.get("aid"),
            "typeid": r.get("typeid"),
            "typename": r.get("typename"),
            "title": r.get("title"),
            "description": r.get("description"),
            "tags": r.get("tags"),
            "pubdate": r.get("pubdate"),
            "duration": r.get("duration"),
            "up_name": r.get("up_name"),
            "up_mid": r.get("up_mid"),
            "play_count": r.get("play_count"),
            "danmaku_count": r.get("danmaku_count"),
            "favorite_count": r.get("favorite_count"),
            "reply_count": r.get("reply_count"),
            "cover_url": r.get("cover_url"),
        }
        for r in rows
    ]

    conn = get_conn(db_path)
    before = conn.total_changes
    try:
        conn.executemany(sql, bindings)
        conn.commit()
        return conn.total_changes - before
    finally:
        conn.close()


def list_latest_snapshot(db_path: Optional[str | os.PathLike] = None) -> Optional[int]:
    """返回最新一次快照时间戳，无数据返回 None"""

    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT MAX(snapshot_time) AS t FROM hot_videos").fetchone()
        return row["t"] if row and row["t"] else None
    finally:
        conn.close()


def snapshot_rows(
    snapshot_time: Optional[int] = None,
    limit: int = 50,
    db_path: Optional[str | os.PathLike] = None,
) -> list[dict]:
    conn = get_conn(db_path)
    try:
        if snapshot_time is None:
            snap_time = list_latest_snapshot()
            if snap_time is None:
                return []
        else:
            snap_time = snapshot_time
        rows = conn.execute(
            """
            SELECT * FROM hot_videos
            WHERE snapshot_time = ?
            ORDER BY play_count DESC, rank ASC
            LIMIT ?
            """,
            (snap_time, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_snapshots(
    limit: int = 20, db_path: Optional[str | os.PathLike] = None
) -> list[dict]:
    conn = get_conn(db_path)
    try:
        rows = conn.execute(
            """
            SELECT snapshot_time,
                   COUNT(*) AS video_count,
                   COUNT(DISTINCT keyword) AS keyword_count,
                   SUM(play_count) AS total_play
            FROM hot_videos
            GROUP BY snapshot_time
            ORDER BY snapshot_time DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def trend_for_bvid(
    bvid: str, days: int = 7, db_path: Optional[str | os.PathLike] = None
) -> list[dict]:
    conn = get_conn(db_path)
    try:
        rows = conn.execute(
            """
            SELECT snapshot_time, keyword, rank, play_count, danmaku_count,
                   favorite_count, reply_count, up_name
            FROM hot_videos
            WHERE bvid = ?
              AND snapshot_time >= CAST(strftime('%s','now','-' || ? || ' days') AS INTEGER)
            ORDER BY snapshot_time ASC
            """,
            (bvid, int(days)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def top_gainers_by_play(
    days: int = 1, top: int = 20, db_path: Optional[str | os.PathLike] = None
) -> list[dict]:
    """对比最近两次快照，按播放增量排序"""

    conn = get_conn(db_path)
    try:
        rows = conn.execute(
            """
            WITH snaps AS (
                SELECT snapshot_time
                FROM hot_videos
                GROUP BY snapshot_time
                ORDER BY snapshot_time DESC
                LIMIT 2
            )
            SELECT cur.bvid,
                   cur.title,
                   cur.up_name,
                   cur.play_count AS cur_play,
                   COALESCE(prev.play_count, 0) AS prev_play,
                   (cur.play_count - COALESCE(prev.play_count, 0)) AS delta_play
            FROM hot_videos cur
            LEFT JOIN hot_videos prev
              ON prev.bvid = cur.bvid
             AND prev.snapshot_time = (SELECT MIN(snapshot_time) FROM snaps)
            WHERE cur.snapshot_time = (SELECT MAX(snapshot_time) FROM snaps)
              AND cur.play_count IS NOT NULL
            ORDER BY delta_play DESC
            LIMIT ?
            """,
            (top,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def prune_older_than(
    days: int = 60, db_path: Optional[str | os.PathLike] = None
) -> int:
    """删除 N 天前的快照，返回删除行数"""

    conn = get_conn(db_path)
    try:
        cur = conn.execute(
            "DELETE FROM hot_videos WHERE snapshot_time < CAST(strftime('%s','now','-' || ? || ' days') AS INTEGER)",
            (int(days),),
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def meta_get(
    key: str, default: Optional[str] = None, db_path: Optional[str | os.PathLike] = None
) -> Optional[str]:
    conn = get_conn(db_path)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)"
        )
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default
    finally:
        conn.close()


def meta_set(key: str, value: str, db_path: Optional[str | os.PathLike] = None) -> None:
    conn = get_conn(db_path)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)"
        )
        conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()
    finally:
        conn.close()
