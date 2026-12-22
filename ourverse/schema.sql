-- OurVerse 数据结构 0.1 / 2026-10-04
-- 面向新数据库的建表定义；不包含真实照片、虚构经历或生产数据。
-- 主键由本地服务生成稳定 UUID；示例校验可使用便于阅读的文本 ID。
-- 每次数据库连接均需执行 PRAGMA foreign_keys=ON。
-- 时间的原始值及精度是事实；UTC 检索界限由服务计算，不冒充真实发生时刻。
-- 复杂业务校验（日期解析、人物子集、地理层级、发布完整性）见唯一 MD。
-- 创建/编辑/确认/删除关联应由本地服务在一个事务中执行。
PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

-- 01 地点：重复到访共用同一个地点；上级地点构成城市/学校/景点层级。
CREATE TABLE places (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    kind TEXT NOT NULL CHECK (kind IN ('country','province','city','campus','spot','route_point','other')),
    parent_id TEXT REFERENCES places(id) ON DELETE RESTRICT,
    canonical_key TEXT UNIQUE,
    latitude REAL CHECK (latitude BETWEEN -90 AND 90),
    longitude REAL CHECK (longitude BETWEEN -180 AND 180),
    coordinate_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (coordinate_precision IN ('unknown','exact','approximate','city_center')),
    coordinate_source TEXT,
    confirmation TEXT NOT NULL DEFAULT 'suggested'
        CHECK (confirmation IN ('suggested','confirmed')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT,
    CHECK (parent_id IS NULL OR parent_id <> id),
    CHECK ((latitude IS NULL) = (longitude IS NULL)),
    CHECK ((latitude IS NULL) = (coordinate_precision = 'unknown'))
);
CREATE INDEX places_parent_idx ON places(parent_id);

-- 02 人物资料：参与者、照片人物、摄影者、备注作者均引用此表。
-- 人物档案不是登录账户；后续身份验证须另行映射账户与权限。
CREATE TABLE people (
    id TEXT PRIMARY KEY NOT NULL,
    display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    role TEXT NOT NULL DEFAULT 'other' CHECK (role IN ('me','partner','other')),
    home_place_id TEXT REFERENCES places(id) ON DELETE RESTRICT,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT
);
CREATE UNIQUE INDEX people_protagonist_role_idx ON people(role) WHERE role IN ('me','partner');

-- 03 生活阶段：例如示例生活阶段。表示生活背景，不是逐日所在地。
CREATE TABLE life_periods (
    id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    usual_place_id TEXT REFERENCES places(id) ON DELETE RESTRICT,
    description TEXT NOT NULL DEFAULT '',
    time_kind TEXT NOT NULL DEFAULT 'span' CHECK (time_kind IN ('point','span')),
    time_start TEXT,
    time_start_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_start_precision IN ('unknown','year','month','day','minute','second')),
    time_end TEXT,
    time_end_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_end_precision IN ('unknown','year','month','day','minute','second')),
    time_zone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
    is_ongoing INTEGER NOT NULL DEFAULT 0 CHECK (is_ongoing IN (0,1)),
    time_source TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_source IN ('unknown','manual','folder_name','exif','context')),
    time_confirmation TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_confirmation IN ('unknown','suggested','confirmed')),
    time_range_start_utc TEXT,
    time_range_end_utc TEXT,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
    cover_asset_id TEXT REFERENCES assets(id) ON DELETE RESTRICT,
    created_by TEXT REFERENCES people(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT,
    CHECK ((time_start IS NULL) = (time_start_precision = 'unknown')),
    CHECK ((time_end IS NULL) = (time_end_precision = 'unknown')),
    CHECK (time_end IS NULL OR time_start IS NOT NULL),
    CHECK (time_kind = 'span' OR (time_end IS NULL AND is_ongoing = 0)),
    CHECK (is_ongoing = 0 OR time_end IS NULL),
    CHECK (time_range_start_utc IS NULL OR time_start IS NOT NULL),
    CHECK (time_range_end_utc IS NULL OR time_range_start_utc IS NOT NULL),
    CHECK (time_range_start_utc IS NULL OR length(time_range_start_utc) = 20),
    CHECK (time_range_end_utc IS NULL OR
        (length(time_range_end_utc) = 20 AND time_range_end_utc > time_range_start_utc)),
    CHECK (is_ongoing = 0 OR time_range_end_utc IS NULL)
);
CREATE TABLE life_period_people (
    life_period_id TEXT NOT NULL REFERENCES life_periods(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
    PRIMARY KEY (life_period_id, person_id)
);

-- 04 活动：长旅行、骑行、小出行、各自返乡都使用同一容器。
-- 活动不存一个主城市；路线由有序的停留站表达。
CREATE TABLE activities (
    id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    kind TEXT NOT NULL CHECK (kind IN ('travel','cycling','day_outing','home_visit','other')),
    life_period_id TEXT REFERENCES life_periods(id) ON DELETE RESTRICT,
    description TEXT NOT NULL DEFAULT '',
    time_kind TEXT NOT NULL DEFAULT 'span' CHECK (time_kind IN ('point','span')),
    time_start TEXT,
    time_start_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_start_precision IN ('unknown','year','month','day','minute','second')),
    time_end TEXT,
    time_end_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_end_precision IN ('unknown','year','month','day','minute','second')),
    time_zone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
    is_ongoing INTEGER NOT NULL DEFAULT 0 CHECK (is_ongoing IN (0,1)),
    time_source TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_source IN ('unknown','manual','folder_name','exif','context')),
    time_confirmation TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_confirmation IN ('unknown','suggested','confirmed')),
    time_range_start_utc TEXT,
    time_range_end_utc TEXT,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
    cover_asset_id TEXT REFERENCES assets(id) ON DELETE RESTRICT,
    created_by TEXT REFERENCES people(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT,
    CHECK ((time_start IS NULL) = (time_start_precision = 'unknown')),
    CHECK ((time_end IS NULL) = (time_end_precision = 'unknown')),
    CHECK (time_end IS NULL OR time_start IS NOT NULL),
    CHECK (time_kind = 'span' OR (time_end IS NULL AND is_ongoing = 0)),
    CHECK (is_ongoing = 0 OR time_end IS NULL),
    CHECK (time_range_start_utc IS NULL OR time_start IS NOT NULL),
    CHECK (time_range_end_utc IS NULL OR time_range_start_utc IS NOT NULL),
    CHECK (time_range_start_utc IS NULL OR length(time_range_start_utc) = 20),
    CHECK (time_range_end_utc IS NULL OR
        (length(time_range_end_utc) = 20 AND time_range_end_utc > time_range_start_utc)),
    CHECK (is_ongoing = 0 OR time_range_end_utc IS NULL)
);
CREATE TABLE activity_people (
    activity_id TEXT NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
    PRIMARY KEY (activity_id, person_id)
);

-- 05 停留站：同一活动可重复出现同一城市；站次 ID 和地点 ID 独立。
CREATE TABLE activity_stops (
    id TEXT PRIMARY KEY NOT NULL,
    activity_id TEXT NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    place_id TEXT NOT NULL REFERENCES places(id) ON DELETE RESTRICT,
    place_confirmation TEXT NOT NULL DEFAULT 'suggested'
        CHECK (place_confirmation IN ('suggested','confirmed')),
    sequence_no INTEGER NOT NULL CHECK (sequence_no > 0),
    title TEXT,
    note TEXT NOT NULL DEFAULT '',
    time_kind TEXT NOT NULL DEFAULT 'span' CHECK (time_kind IN ('point','span')),
    time_start TEXT,
    time_start_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_start_precision IN ('unknown','year','month','day','minute','second')),
    time_end TEXT,
    time_end_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_end_precision IN ('unknown','year','month','day','minute','second')),
    time_zone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
    is_ongoing INTEGER NOT NULL DEFAULT 0 CHECK (is_ongoing IN (0,1)),
    time_source TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_source IN ('unknown','manual','folder_name','exif','context')),
    time_confirmation TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_confirmation IN ('unknown','suggested','confirmed')),
    time_range_start_utc TEXT,
    time_range_end_utc TEXT,
    created_by TEXT REFERENCES people(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT,
    UNIQUE (activity_id, sequence_no),
    UNIQUE (id, activity_id),
    CHECK ((time_start IS NULL) = (time_start_precision = 'unknown')),
    CHECK ((time_end IS NULL) = (time_end_precision = 'unknown')),
    CHECK (time_end IS NULL OR time_start IS NOT NULL),
    CHECK (time_kind = 'span' OR (time_end IS NULL AND is_ongoing = 0)),
    CHECK (is_ongoing = 0 OR time_end IS NULL),
    CHECK (time_range_start_utc IS NULL OR time_start IS NOT NULL),
    CHECK (time_range_end_utc IS NULL OR time_range_start_utc IS NOT NULL),
    CHECK (time_range_start_utc IS NULL OR length(time_range_start_utc) = 20),
    CHECK (time_range_end_utc IS NULL OR
        (length(time_range_end_utc) = 20 AND time_range_end_utc > time_range_start_utc)),
    CHECK (is_ongoing = 0 OR time_range_end_utc IS NULL)
);
CREATE INDEX activity_stops_place_idx ON activity_stops(place_id,activity_id);
CREATE TABLE stop_people (
    stop_id TEXT NOT NULL,
    activity_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    PRIMARY KEY (stop_id, person_id),
    FOREIGN KEY (stop_id,activity_id) REFERENCES activity_stops(id,activity_id) ON DELETE CASCADE,
    FOREIGN KEY (activity_id,person_id) REFERENCES activity_people(activity_id,person_id) ON DELETE RESTRICT
);

-- 06 记忆：一颗 US 星和一个 TIME 节点对应一条记忆；可有零张照片。
-- 主归属是活动或生活阶段，二者不同时直接设置；未整理时都可为空。
-- 行程中的小片刻仍可是 piece，不因属于 travel 活动而强制变成旅行大星。
CREATE TABLE memories (
    id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    summary TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'piece' CHECK (kind IN ('piece','travel')),
    activity_id TEXT REFERENCES activities(id) ON DELETE RESTRICT,
    stop_id TEXT,
    life_period_id TEXT REFERENCES life_periods(id) ON DELETE RESTRICT,
    place_id TEXT REFERENCES places(id) ON DELETE RESTRICT,
    place_confirmation TEXT NOT NULL DEFAULT 'unknown'
        CHECK (place_confirmation IN ('unknown','suggested','confirmed')),
    is_treasured INTEGER NOT NULL DEFAULT 0 CHECK (is_treasured IN (0,1)),
    time_kind TEXT NOT NULL DEFAULT 'point' CHECK (time_kind IN ('point','span')),
    time_start TEXT,
    time_start_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_start_precision IN ('unknown','year','month','day','minute','second')),
    time_end TEXT,
    time_end_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_end_precision IN ('unknown','year','month','day','minute','second')),
    time_zone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
    is_ongoing INTEGER NOT NULL DEFAULT 0 CHECK (is_ongoing IN (0,1)),
    time_source TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_source IN ('unknown','manual','folder_name','exif','context')),
    time_confirmation TEXT NOT NULL DEFAULT 'unknown'
        CHECK (time_confirmation IN ('unknown','suggested','confirmed')),
    time_range_start_utc TEXT,
    time_range_end_utc TEXT,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
    created_by TEXT REFERENCES people(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT,
    CHECK (activity_id IS NULL OR life_period_id IS NULL),
    CHECK (stop_id IS NULL OR activity_id IS NOT NULL),
    CHECK ((place_id IS NULL) = (place_confirmation = 'unknown')),
    FOREIGN KEY (stop_id,activity_id) REFERENCES activity_stops(id,activity_id) ON DELETE RESTRICT,
    CHECK ((time_start IS NULL) = (time_start_precision = 'unknown')),
    CHECK ((time_end IS NULL) = (time_end_precision = 'unknown')),
    CHECK (time_end IS NULL OR time_start IS NOT NULL),
    CHECK (time_kind = 'span' OR (time_end IS NULL AND is_ongoing = 0)),
    CHECK (is_ongoing = 0 OR time_end IS NULL),
    CHECK (time_range_start_utc IS NULL OR time_start IS NOT NULL),
    CHECK (time_range_end_utc IS NULL OR time_range_start_utc IS NOT NULL),
    CHECK (time_range_start_utc IS NULL OR length(time_range_start_utc) = 20),
    CHECK (time_range_end_utc IS NULL OR
        (length(time_range_end_utc) = 20 AND time_range_end_utc > time_range_start_utc)),
    CHECK (is_ongoing = 0 OR time_range_end_utc IS NULL)
);
CREATE INDEX memories_activity_idx ON memories(activity_id,stop_id);
CREATE INDEX memories_life_period_idx ON memories(life_period_id);
CREATE INDEX memories_time_idx ON memories(status,time_range_start_utc,time_range_end_utc);
CREATE INDEX memories_place_idx ON memories(place_id);
CREATE TABLE memory_people (
    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
    PRIMARY KEY (memory_id, person_id)
);

-- 07 文字：预览的一句话在 memories.summary；正文/各自感想在这里。
-- 作者不用于推断参与者；AI 草稿保留 origin，不伪装为原始回忆。
CREATE TABLE memory_notes (
    id TEXT PRIMARY KEY NOT NULL,
    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    author_id TEXT REFERENCES people(id) ON DELETE RESTRICT,
    body TEXT NOT NULL CHECK (length(trim(body)) > 0),
    origin TEXT NOT NULL DEFAULT 'manual' CHECK (origin IN ('manual','assistant','imported')),
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0,1)),
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
    created_by TEXT REFERENCES people(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT
);
CREATE UNIQUE INDEX memory_notes_one_main_idx ON memory_notes(memory_id)
    WHERE is_primary = 1 AND deleted_at IS NULL;
CREATE INDEX memory_notes_order_idx ON memory_notes(memory_id,sort_order);

-- 08 原图素材：原件按字节 SHA-256 去重，与故事和使用级别分离。
-- EXIF 原始字段与整理后的拍摄信息各自保留；不覆盖原件。
CREATE TABLE assets (
    id TEXT PRIMARY KEY NOT NULL,
    sha256 TEXT NOT NULL UNIQUE CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    original_relpath TEXT NOT NULL UNIQUE CHECK (
        original_relpath LIKE 'media/originals/%' AND instr(original_relpath,'..') = 0
        AND instr(original_relpath,':') = 0 AND instr(original_relpath,char(92)) = 0),
    original_filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    byte_size INTEGER NOT NULL CHECK (byte_size > 0),
    width INTEGER CHECK (width > 0),
    height INTEGER CHECK (height > 0),
    content_kind TEXT NOT NULL DEFAULT 'unknown'
        CHECK (content_kind IN ('unknown','portrait','scenery','mixed','other')),
    photographer_person_id TEXT REFERENCES people(id) ON DELETE RESTRICT,
    exif_json TEXT,
    exif_datetime_original TEXT,
    exif_offset TEXT,
    exif_gps_latitude REAL CHECK (exif_gps_latitude BETWEEN -90 AND 90),
    exif_gps_longitude REAL CHECK (exif_gps_longitude BETWEEN -180 AND 180),
    captured_at_local TEXT,
    captured_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (captured_precision IN ('unknown','year','month','day','minute','second')),
    capture_time_zone TEXT,
    captured_at_utc TEXT,
    capture_time_source TEXT NOT NULL DEFAULT 'unknown'
        CHECK (capture_time_source IN ('unknown','exif','manual','folder_name')),
    capture_time_confirmation TEXT NOT NULL DEFAULT 'unknown'
        CHECK (capture_time_confirmation IN ('unknown','suggested','confirmed')),
    capture_place_id TEXT REFERENCES places(id) ON DELETE RESTRICT,
    capture_place_confirmation TEXT NOT NULL DEFAULT 'unknown'
        CHECK (capture_place_confirmation IN ('unknown','suggested','confirmed')),
    processing_state TEXT NOT NULL DEFAULT 'original_only'
        CHECK (processing_state IN ('original_only','ready','failed','unsupported')),
    processing_error TEXT,
    created_by TEXT REFERENCES people(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT,
    CHECK ((width IS NULL) = (height IS NULL)),
    CHECK ((exif_gps_latitude IS NULL) = (exif_gps_longitude IS NULL)),
    CHECK ((captured_at_local IS NULL) = (captured_precision = 'unknown')),
    CHECK (captured_at_utc IS NULL OR (captured_at_local IS NOT NULL AND capture_time_zone IS NOT NULL)),
    CHECK ((capture_place_id IS NULL) = (capture_place_confirmation = 'unknown'))
);
CREATE TRIGGER assets_protect_original_identity
BEFORE UPDATE OF sha256, original_relpath, byte_size ON assets
WHEN NEW.sha256 IS NOT OLD.sha256 OR NEW.original_relpath IS NOT OLD.original_relpath
    OR NEW.byte_size IS NOT OLD.byte_size
BEGIN
    SELECT RAISE(ABORT,'Original identity is immutable; import another asset for different bytes.');
END;

-- 可再生成的预览图与缩略图；原图的存在不依赖此表。
CREATE TABLE asset_variants (
    asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('thumbnail','display')),
    relpath TEXT NOT NULL UNIQUE CHECK (relpath LIKE 'media/derived/%' AND instr(relpath,'..') = 0
        AND instr(relpath,':') = 0 AND instr(relpath,char(92)) = 0),
    mime_type TEXT NOT NULL,
    width INTEGER NOT NULL CHECK (width > 0),
    height INTEGER NOT NULL CHECK (height > 0),
    byte_size INTEGER NOT NULL CHECK (byte_size > 0),
    generated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    PRIMARY KEY (asset_id,kind)
);

-- 照片关联：顺序、精选/正文/存档、封面、单张照片备注属于这次使用。
-- 同原图可被别的记忆引用；主归属默认只有一个，原件始终只有一份。
CREATE TABLE memory_assets (
    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE RESTRICT,
    relation_kind TEXT NOT NULL DEFAULT 'primary' CHECK (relation_kind IN ('primary','reference')),
    display_level TEXT NOT NULL DEFAULT 'memory' CHECK (display_level IN ('highlight','memory','archive')),
    is_cover INTEGER NOT NULL DEFAULT 0 CHECK (is_cover IN (0,1)),
    sort_order INTEGER NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
    caption TEXT NOT NULL DEFAULT '',
    caption_author_id TEXT REFERENCES people(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    PRIMARY KEY (memory_id,asset_id),
    CHECK (is_cover = 0 OR display_level = 'highlight')
);
CREATE UNIQUE INDEX memory_assets_one_primary_owner_idx ON memory_assets(asset_id)
    WHERE relation_kind = 'primary';
CREATE UNIQUE INDEX memory_assets_one_cover_idx ON memory_assets(memory_id) WHERE is_cover = 1;
CREATE INDEX memory_assets_order_idx ON memory_assets(memory_id,display_level,sort_order);
CREATE TABLE asset_people (
    asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
    PRIMARY KEY (asset_id,person_id)
);

-- 09 里程碑：首次到访说明是谁的第一次；只有确认后才影响星图装饰。
-- person_id=NULL 代表两位主角的共同里程碑，需明确确认，不按首条照片推断。
CREATE TABLE memory_milestones (
    id TEXT PRIMARY KEY NOT NULL,
    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('first','first_visit','anniversary','other')),
    label TEXT NOT NULL CHECK (length(trim(label)) > 0),
    person_id TEXT REFERENCES people(id) ON DELETE RESTRICT,
    place_id TEXT REFERENCES places(id) ON DELETE RESTRICT,
    is_confirmed INTEGER NOT NULL DEFAULT 0 CHECK (is_confirmed IN (0,1)),
    confirmed_by TEXT REFERENCES people(id) ON DELETE RESTRICT,
    confirmed_at TEXT,
    created_by TEXT REFERENCES people(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT,
    CHECK (kind <> 'first_visit' OR place_id IS NOT NULL),
    CHECK (is_confirmed = 0 OR (confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL))
);
CREATE INDEX memory_milestones_memory_idx ON memory_milestones(memory_id,is_confirmed);

-- 10 导入批次：一个文件夹可有很多照片/记忆；不把文件夹直接当成一颗星。
CREATE TABLE import_batches (
    id TEXT PRIMARY KEY NOT NULL,
    source_label TEXT NOT NULL,
    source_root TEXT,
    target_activity_id TEXT REFERENCES activities(id) ON DELETE RESTRICT,
    target_life_period_id TEXT REFERENCES life_periods(id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','completed','partial','failed')),
    error_message TEXT,
    started_at TEXT,
    finished_at TEXT,
    created_by TEXT REFERENCES people(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    deleted_at TEXT,
    CHECK (target_activity_id IS NULL OR target_life_period_id IS NULL)
);
CREATE TABLE import_items (
    id TEXT PRIMARY KEY NOT NULL,
    batch_id TEXT NOT NULL REFERENCES import_batches(id) ON DELETE CASCADE,
    source_relpath TEXT NOT NULL,
    source_filename TEXT NOT NULL,
    asset_id TEXT REFERENCES assets(id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','copied','duplicate','failed','unsupported')),
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (batch_id,source_relpath),
    CHECK (status NOT IN ('copied','duplicate','unsupported') OR asset_id IS NOT NULL)
);

-- 三个视图共用同一组事件 ID；位置与星图样式从关联数据生成。
-- 地点缺省时可以采用所在停留站，保留来源标记；不沿用生活阶段的常用学校地点。
CREATE VIEW memory_context AS
SELECT m.*,
       a.title AS activity_title,
       COALESCE(m.life_period_id,a.life_period_id) AS effective_life_period_id,
       lp.title AS life_period_title,
       s.sequence_no AS stop_sequence_no,
       COALESCE(m.place_id,s.place_id) AS effective_place_id,
       p.name AS effective_place_name,
       CASE WHEN m.place_id IS NOT NULL THEN 'memory'
            WHEN s.place_id IS NOT NULL THEN 'stop' ELSE 'unknown' END AS effective_place_source,
       CASE WHEN m.place_id IS NOT NULL THEN m.place_confirmation
            WHEN s.place_id IS NOT NULL THEN s.place_confirmation ELSE 'unknown' END AS effective_place_confirmation
FROM memories m
LEFT JOIN activities a ON a.id=m.activity_id
LEFT JOIN life_periods lp ON lp.id=COALESCE(m.life_period_id,a.life_period_id)
LEFT JOIN activity_stops s ON s.id=m.stop_id AND s.activity_id=m.activity_id
LEFT JOIN places p ON p.id=COALESCE(m.place_id,s.place_id)
WHERE m.deleted_at IS NULL;

CREATE VIEW memory_visual_flags AS
SELECT m.id AS memory_id,
       CASE WHEN EXISTS (SELECT 1 FROM memory_milestones k WHERE k.memory_id=m.id
              AND k.kind='first' AND k.is_confirmed=1 AND k.deleted_at IS NULL) THEN 1 ELSE 0 END AS is_first,
       CASE WHEN EXISTS (SELECT 1 FROM memory_milestones k JOIN places kp ON kp.id=k.place_id
              WHERE k.memory_id=m.id AND k.kind='first_visit' AND kp.kind='city'
              AND k.is_confirmed=1 AND k.deleted_at IS NULL) THEN 1 ELSE 0 END AS is_new_city,
       m.is_treasured,
       (SELECT count(*) FROM memory_assets ma JOIN assets aa ON aa.id=ma.asset_id
          WHERE ma.memory_id=m.id AND aa.deleted_at IS NULL) AS photo_count,
       (SELECT ma.asset_id FROM memory_assets ma JOIN assets aa ON aa.id=ma.asset_id
          WHERE ma.memory_id=m.id AND ma.is_cover=1 AND aa.deleted_at IS NULL) AS cover_asset_id
FROM memories m WHERE m.deleted_at IS NULL;

PRAGMA user_version = 1;
COMMIT;
