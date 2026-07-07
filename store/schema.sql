-- B站二次元手游监测：建表 DDL

CREATE TABLE IF NOT EXISTS hot_videos (
    snapshot_time INTEGER NOT NULL,   -- 采样时间戳（秒）
    rank INTEGER NOT NULL,            -- 在本次快照中的排名（综合搜索顺序）
    keyword TEXT NOT NULL,            -- 命中的搜索关键词（如 "原神"）
    bvid TEXT NOT NULL,
    aid INTEGER,
    typeid INTEGER,
    typename TEXT,
    title TEXT,
    description TEXT,
    tags TEXT,                        -- 逗号分隔的标签
    pubdate INTEGER,                  -- 视频发布时间戳
    duration TEXT,                    -- "mm:ss" 或秒数字符串
    up_name TEXT,
    up_mid INTEGER,
    play_count INTEGER,
    danmaku_count INTEGER,            -- search 接口字段为 video_review
    favorite_count INTEGER,
    reply_count INTEGER,             -- search 接口字段为 review
    cover_url TEXT,
    PRIMARY KEY (snapshot_time, keyword, bvid)
);

CREATE INDEX IF NOT EXISTS idx_hv_bvid ON hot_videos(bvid);
CREATE INDEX IF NOT EXISTS idx_hv_time_rank ON hot_videos(snapshot_time, rank);
CREATE INDEX IF NOT EXISTS idx_hv_keyword ON hot_videos(keyword);
CREATE INDEX IF NOT EXISTS idx_hv_bvid_time ON hot_videos(bvid, snapshot_time);

-- 元数据表（存储少量配置/状态，便于可视化）
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
