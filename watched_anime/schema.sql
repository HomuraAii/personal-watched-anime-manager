-- 作品表：保存作品基础信息
CREATE TABLE IF NOT EXISTS subject (
    id                  INTEGER PRIMARY KEY,                         -- 主键，代码生成雪花 ID
    sys_create_time     TEXT NOT NULL
                        DEFAULT (datetime('now', 'localtime')),      -- 创建时间，默认当前时间
    sys_update_time     TEXT NOT NULL
                        DEFAULT (datetime('now', 'localtime')),      -- 更新时间，默认当前时间
    sys_create_by       TEXT NOT NULL DEFAULT '',                    -- 创建人
    sys_update_by       TEXT NOT NULL DEFAULT '',                    -- 更新人
    bgm_subject_id      INTEGER DEFAULT NULL,                       -- BGM 来源作品 ID，未关联为 NULL
    name                TEXT NOT NULL DEFAULT '',                    -- 作品原名
    name_cn             TEXT NOT NULL DEFAULT '',                    -- 作品中文名
    summary             TEXT NOT NULL DEFAULT '',                    -- 作品概述
    image_url           TEXT NOT NULL DEFAULT '',                    -- 作品图片地址
    air_date            TEXT NOT NULL DEFAULT '',                    -- 放送或发行日期
    total_episodes      INTEGER NOT NULL DEFAULT -1,                 -- 总集数，未知为 -1
    total_volumes       INTEGER NOT NULL DEFAULT -1,                 -- 总卷数，未知为 -1
    score               REAL NOT NULL DEFAULT -1,                    -- 作品评分，保留两位小数
    subject_type        TEXT NOT NULL DEFAULT '',                    -- 作品类型中文描述
    subject_type_code   INTEGER NOT NULL DEFAULT -1                  -- 1书籍、2动画、3音乐、4游戏、6三次元
);

-- 观看记录表：保存菜单状态、观看进度和用户信息
CREATE TABLE IF NOT EXISTS watched_record (
    id                   INTEGER PRIMARY KEY,                        -- 主键，代码生成雪花 ID
    sys_create_time      TEXT NOT NULL
                         DEFAULT (datetime('now', 'localtime')),      -- 创建时间，默认当前时间
    sys_update_time      TEXT NOT NULL
                         DEFAULT (datetime('now', 'localtime')),      -- 更新时间，默认当前时间
    sys_create_by        TEXT NOT NULL DEFAULT '',                   -- 创建人
    sys_update_by        TEXT NOT NULL DEFAULT '',                   -- 更新人
    subject_id           INTEGER NOT NULL DEFAULT -1,                -- 逻辑关联 subject.id
    watched_status       TEXT NOT NULL DEFAULT '',                   -- 观看状态中文描述
    watched_status_code  INTEGER NOT NULL DEFAULT -1,                -- 1想看、2看过、3在看、4搁置、5抛弃
    ep_status            INTEGER NOT NULL DEFAULT -1,                -- 当前已完成集数，未知为 -1
    vol_status           INTEGER NOT NULL DEFAULT -1,                -- 当前已完成卷数，未知为 -1
    rate                 REAL NOT NULL DEFAULT -1,                   -- 用户评分，保留两位小数
    comment              TEXT NOT NULL DEFAULT '',                   -- 用户观看备注
    is_private           INTEGER NOT NULL DEFAULT -1,                -- 是否私密：0否、1是，-1未设置
    UNIQUE (subject_id)                                             -- 一个作品只允许一条观看记录
);

-- 标签表：标签独立管理
CREATE TABLE IF NOT EXISTS tag (
    id                INTEGER PRIMARY KEY,                           -- 主键，代码生成雪花 ID
    sys_create_time   TEXT NOT NULL
                      DEFAULT (datetime('now', 'localtime')),        -- 创建时间，默认当前时间
    sys_update_time   TEXT NOT NULL
                      DEFAULT (datetime('now', 'localtime')),        -- 更新时间，默认当前时间
    sys_create_by     TEXT NOT NULL DEFAULT '',                      -- 创建人
    sys_update_by     TEXT NOT NULL DEFAULT '',                      -- 更新人
    name              TEXT NOT NULL DEFAULT '',                      -- 标签名称
    UNIQUE (name)                                                    -- 标签名称不能重复
);

-- 作品标签关联表：维护作品和标签的多对多逻辑关系
CREATE TABLE IF NOT EXISTS subject_tag (
    id                INTEGER PRIMARY KEY,                           -- 主键，代码生成雪花 ID
    sys_create_time   TEXT NOT NULL
                      DEFAULT (datetime('now', 'localtime')),        -- 创建时间，默认当前时间
    sys_update_time   TEXT NOT NULL
                      DEFAULT (datetime('now', 'localtime')),        -- 更新时间，默认当前时间
    sys_create_by     TEXT NOT NULL DEFAULT '',                      -- 创建人
    sys_update_by     TEXT NOT NULL DEFAULT '',                      -- 更新人
    subject_id        INTEGER NOT NULL DEFAULT -1,                   -- 逻辑关联 subject.id
    tag_id            INTEGER NOT NULL DEFAULT -1,                   -- 逻辑关联 tag.id
    UNIQUE (subject_id, tag_id)                                     -- 同一作品不能重复关联同一标签
);

-- 作品 staff 表：保存制作人员及职务
CREATE TABLE IF NOT EXISTS subject_staff (
    id                INTEGER PRIMARY KEY,                           -- 主键，代码生成雪花 ID
    sys_create_time   TEXT NOT NULL
                      DEFAULT (datetime('now', 'localtime')),        -- 创建时间，默认当前时间
    sys_update_time   TEXT NOT NULL
                      DEFAULT (datetime('now', 'localtime')),        -- 更新时间，默认当前时间
    sys_create_by     TEXT NOT NULL DEFAULT '',                      -- 创建人
    sys_update_by     TEXT NOT NULL DEFAULT '',                      -- 更新人
    subject_id        INTEGER NOT NULL DEFAULT -1,                   -- 逻辑关联 subject.id
    person_id         INTEGER NOT NULL DEFAULT -1,                   -- 人员逻辑 ID
    name              TEXT NOT NULL DEFAULT '',                      -- 人员姓名
    role              TEXT NOT NULL DEFAULT '',                      -- 担任职务
    UNIQUE (subject_id, person_id, role)                             -- 同一作品、同一人员、同一职务只保存一次
);

-- 作品 cast 表：保存角色和配音演员
CREATE TABLE IF NOT EXISTS subject_cast (
    id                INTEGER PRIMARY KEY,                           -- 主键，代码生成雪花 ID
    sys_create_time   TEXT NOT NULL
                      DEFAULT (datetime('now', 'localtime')),        -- 创建时间，默认当前时间
    sys_update_time   TEXT NOT NULL
                      DEFAULT (datetime('now', 'localtime')),        -- 更新时间，默认当前时间
    sys_create_by     TEXT NOT NULL DEFAULT '',                      -- 创建人
    sys_update_by     TEXT NOT NULL DEFAULT '',                      -- 更新人
    subject_id        INTEGER NOT NULL DEFAULT -1,                   -- 逻辑关联 subject.id
    character_id      INTEGER NOT NULL DEFAULT -1,                   -- 角色逻辑 ID
    character_name    TEXT NOT NULL DEFAULT '',                      -- 角色名称
    actor_id          INTEGER NOT NULL DEFAULT -1,                   -- 配音演员逻辑 ID
    actor_name        TEXT NOT NULL DEFAULT ''                       -- 配音演员姓名
);

-- 按观看状态查询记录，并按更新时间倒序
CREATE INDEX IF NOT EXISTS idx_watched_record_status_update
    ON watched_record (watched_status_code, sys_update_time DESC);

-- 按标签统计引用该标签的作品数量
CREATE INDEX IF NOT EXISTS idx_subject_tag_tag_subject
    ON subject_tag (tag_id, subject_id);

-- 按作品查询 staff
CREATE INDEX IF NOT EXISTS idx_subject_staff_subject
    ON subject_staff (subject_id);

-- 按作品查询 cast
CREATE INDEX IF NOT EXISTS idx_subject_cast_subject
    ON subject_cast (subject_id);
