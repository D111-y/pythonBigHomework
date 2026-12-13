-- =====================================================================
-- Steam 游戏市场品类偏好调研 —— MySQL 建库脚本
-- 依据：README.md 第四节「MySQL 数据表设计思路」、第五节「队员之间的 MySQL 数据处理方法」
-- 环境：MySQL 8.4 LTS / InnoDB / utf8mb4
-- 用法：mysql --login-path=steam < sql/schema.sql
-- 特性：全部 IF NOT EXISTS，可重复执行，不会删数据
-- =====================================================================

-- ---------------------------------------------------------------------
-- 0. 建库
-- MySQL 没有「schema」和「database」的区分，CREATE SCHEMA 完全等价于 CREATE DATABASE
-- ---------------------------------------------------------------------
CREATE DATABASE IF NOT EXISTS steam
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;

USE steam;

-- ---------------------------------------------------------------------
-- 1. 原始层：采集批次
-- 规则：只追加不覆盖；每次爬虫运行 = 一个 batch，用于追溯「这批数据什么时候、从哪来」
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw_collection_batch (
    batch_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    source_name   VARCHAR(64)     NOT NULL                COMMENT '采集脚本名，如 spider_demo / toplist_import',
    source_type   VARCHAR(32)     NOT NULL                COMMENT '数据类型：toplist / detail / reviews / players',
    started_at    DATETIME        NOT NULL                COMMENT '本批次开始采集时间',
    finished_at   DATETIME        NULL                    COMMENT '结束时间；NULL 表示仍在运行或中断',
    status        ENUM('running','success','partial','failed') NOT NULL DEFAULT 'running',
    record_count  INT UNSIGNED    NOT NULL DEFAULT 0      COMMENT '本批次落盘记录数',
    resume_point  VARCHAR(255)    NULL                    COMMENT '断点信息：已翻页数 / 下一个 app_id',
    note          VARCHAR(255)    NULL                    COMMENT '失败原因、限速说明等',
    created_at    TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (batch_id),
    KEY idx_batch_type_time (source_type, started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='原始层-采集批次';

-- ---------------------------------------------------------------------
-- 2. 原始层：原始记录
-- 规则：raw_json 原样保存，不做任何字段裁剪；不设唯一键，因为原始层只追加
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw_game_record (
    record_id   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    batch_id    BIGINT UNSIGNED NOT NULL,
    app_id      INT UNSIGNED    NULL                      COMMENT 'Steam AppID；toplist 批次可有值，汇总批次可为空',
    source_type VARCHAR(32)     NOT NULL                  COMMENT 'detail / reviews / players / toplist',
    raw_json    JSON            NULL                      COMMENT '接口原始响应或解析前的原始结构',
    raw_file    VARCHAR(255)    NULL                      COMMENT '对应原始 CSV/JSON 文件路径，如 data/reviews.csv',
    captured_at DATETIME        NOT NULL                  COMMENT '采集时刻',
    PRIMARY KEY (record_id),
    KEY idx_raw_batch (batch_id),
    KEY idx_raw_app_time (app_id, captured_at),
    KEY idx_raw_type_time (source_type, captured_at),
    CONSTRAINT fk_raw_batch FOREIGN KEY (batch_id)
        REFERENCES raw_collection_batch (batch_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='原始层-原始记录（只追加）';

-- ---------------------------------------------------------------------
-- 3. 维度层：游戏
-- 规则：只存相对稳定的信息；价格、评价数这类会变的值一律进快照层，不进维度表
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_game (
    app_id           INT UNSIGNED  NOT NULL,
    game_name        VARCHAR(255)  NOT NULL,
    developer        VARCHAR(255)  NULL,
    publisher        VARCHAR(255)  NULL,
    release_date     DATE          NULL                    COMMENT '标准化发行日期；原始中文日期无法解析时为 NULL',
    release_date_raw VARCHAR(64)   NULL                    COMMENT '原始文本，如「2026 年 10 月 28 日」',
    genres_raw       VARCHAR(255)  NULL                    COMMENT 'Steam 原始品类串，如「动作, 角色扮演」',
    short_description TEXT         NULL,
    created_at       TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (app_id),
    KEY idx_dim_game_name (game_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='维度层-游戏';

-- ---------------------------------------------------------------------
-- 4. 维度层：品类
-- 六个品类固定，由 toplist 名单确定
-- steam_tag 留空：六类中文名和 Steam 官方标签不是一对一映射，需人工确认后回填
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_category (
    category_id   TINYINT UNSIGNED NOT NULL AUTO_INCREMENT,
    category_name VARCHAR(64)      NOT NULL,
    steam_tag     VARCHAR(128)     NULL                    COMMENT 'Steam 官方标签，如 Card Game；待确认',
    sort_order    TINYINT UNSIGNED NOT NULL DEFAULT 0      COMMENT '大屏展示顺序',
    PRIMARY KEY (category_id),
    UNIQUE KEY uk_category_name (category_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='维度层-品类';

-- ---------------------------------------------------------------------
-- 5. 维度层：游戏 ↔ 品类 多对多
-- 规则：一个游戏可属多个品类，所以用桥表，不能在 dim_game 里拼逗号字符串
-- top_rank 记录它在某品类 Top50 名单里的名次
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bridge_game_category (
    app_id        INT UNSIGNED     NOT NULL,
    category_id   TINYINT UNSIGNED NOT NULL,
    top_rank      SMALLINT UNSIGNED NULL                  COMMENT '在该品类 Top50 中的排名 1-50',
    source_batch_id BIGINT UNSIGNED NULL                  COMMENT '来源批次，可追溯到导入那次运行',
    PRIMARY KEY (app_id, category_id),
    KEY idx_bridge_cat_rank (category_id, top_rank),
    CONSTRAINT fk_bridge_game FOREIGN KEY (app_id)
        REFERENCES dim_game (app_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_bridge_category FOREIGN KEY (category_id)
        REFERENCES dim_category (category_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='维度层-游戏品类关系';

-- ---------------------------------------------------------------------
-- 6. 快照层：游戏指标快照
-- 规则：
--   · price 为 NULL = 价格缺失；price 为 0 = 免费。二者语义不同，靠 CHECK 保证不出现负数
--   · 在线人数与采集时间必须成对出现，所以同表同行
--   · (app_id, captured_at) 唯一，保证同一游戏同一时刻只有一条快照
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS snapshot_game_metric (
    snapshot_id    BIGINT UNSIGNED  NOT NULL AUTO_INCREMENT,
    app_id         INT UNSIGNED     NOT NULL,
    batch_id       BIGINT UNSIGNED  NULL                   COMMENT '产生本快照的采集批次',
    captured_at    DATETIME         NOT NULL               COMMENT '采集时刻，与在线人数成对',
    price          DECIMAL(10,2)    NULL                   COMMENT 'NULL=缺失, 0=免费',
    currency       CHAR(3)          NOT NULL DEFAULT 'CNY' COMMENT 'ISO 4217 币种，如 CNY / USD',
    review_count   INT UNSIGNED     NULL                   COMMENT '评价总数',
    positive_count INT UNSIGNED     NULL                   COMMENT '好评数',
    online_players INT UNSIGNED     NULL                   COMMENT '同时在线人数',
    PRIMARY KEY (snapshot_id),
    UNIQUE KEY uk_snapshot (app_id, captured_at),
    KEY idx_snapshot_batch (batch_id),
    KEY idx_snapshot_time (captured_at),
    CONSTRAINT fk_snapshot_game FOREIGN KEY (app_id)
        REFERENCES dim_game (app_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_snapshot_batch FOREIGN KEY (batch_id)
        REFERENCES raw_collection_batch (batch_id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT ck_snapshot_price_nonneg CHECK (price IS NULL OR price >= 0),
    CONSTRAINT ck_snapshot_positive_le_total
        CHECK (positive_count IS NULL OR review_count IS NULL OR positive_count <= review_count)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='快照层-游戏指标快照';

-- ---------------------------------------------------------------------
-- 7. 清洗层：清洗后的指标
-- 规则：
--   · source_snapshot_id 指回快照行，任何数字都能追到原始记录（README「清洗结果必须能追溯到原始记录」）
--   · rule_version 必须携带，规则一改就要升版本，旧结果不能被覆盖
--   · positive_rate 全项目统一口径：0—100
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS clean_game_metric (
    clean_id           BIGINT UNSIGNED  NOT NULL AUTO_INCREMENT,
    source_snapshot_id BIGINT UNSIGNED  NOT NULL           COMMENT '追溯到 snapshot_game_metric',
    app_id             INT UNSIGNED     NOT NULL,
    batch_id           BIGINT UNSIGNED  NULL,
    captured_at        DATETIME         NOT NULL,
    price_normalized   DECIMAL(10,2)    NULL               COMMENT '统一币种后的价格',
    price_cny          DECIMAL(10,2)    NULL               COMMENT '折算人民币价格，便于跨游戏比较',
    price_band         VARCHAR(16)      NULL               COMMENT 'free / 0-50 / 50-100 / 100-200 / 200+',
    positive_rate      DECIMAL(5,2)     NULL               COMMENT '好评率，口径 0—100',
    release_year       SMALLINT UNSIGNED NULL              COMMENT '发行年份，从 release_date 提取',
    quality_flag       VARCHAR(16)      NOT NULL DEFAULT 'ok'
                                                        COMMENT 'ok / missing_price / low_sample / suspect',
    rule_version       VARCHAR(16)      NOT NULL           COMMENT '清洗规则版本，如 v1',
    created_at         TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (clean_id),
    UNIQUE KEY uk_clean_snapshot_rule (source_snapshot_id, rule_version),
    KEY idx_clean_app_time (app_id, captured_at),
    KEY idx_clean_band (price_band),
    KEY idx_clean_year (release_year),
    CONSTRAINT fk_clean_snapshot FOREIGN KEY (source_snapshot_id)
        REFERENCES snapshot_game_metric (snapshot_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT ck_clean_rate_range CHECK (positive_rate IS NULL OR (positive_rate >= 0 AND positive_rate <= 100))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='清洗层-清洗后指标';

-- ---------------------------------------------------------------------
-- 8. 分析缓存（可选）：高频聚合结果
-- 用途：大屏六类图表反复查同一批聚合，命中缓存可少扫一遍明细
-- 注意：只是缓存，随时可清空重建；不是事实来源
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS analysis_summary (
    summary_id   BIGINT UNSIGNED  NOT NULL AUTO_INCREMENT,
    metric_key   VARCHAR(64)      NOT NULL                 COMMENT '如 category_positive_rate / price_band_dist',
    category_id  TINYINT UNSIGNED NULL                     COMMENT '品类维度；全品类汇总时为 NULL',
    batch_id     BIGINT UNSIGNED  NULL,
    payload      JSON             NOT NULL                 COMMENT '聚合结果，结构由接口契约约定',
    rule_version VARCHAR(16)      NULL,
    generated_at DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (summary_id),
    UNIQUE KEY uk_summary_key (metric_key, category_id, batch_id),
    CONSTRAINT fk_summary_category FOREIGN KEY (category_id)
        REFERENCES dim_category (category_id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='分析缓存-可选';

-- ---------------------------------------------------------------------
-- 9. 视图：给查询服务层用的宽表（README：前端只消费约定好的视图数据）
-- 把 clean + dim 拼好，FastAPI 直接查视图，不用每次写 4 表 JOIN
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_category_metric AS
SELECT
    g.app_id,
    g.game_name,
    c.category_id,
    c.category_name,
    b.top_rank,
    m.captured_at,
    m.price_cny,
    m.price_band,
    m.positive_rate,
    m.release_year,
    m.quality_flag,
    m.rule_version
FROM clean_game_metric m
JOIN dim_game g              ON g.app_id = m.app_id
JOIN bridge_game_category b  ON b.app_id = g.app_id
JOIN dim_category c          ON c.category_id = b.category_id;

-- ---------------------------------------------------------------------
-- 完成自检
-- ---------------------------------------------------------------------
SELECT '建库完成' AS stage, COUNT(*) AS table_count
FROM information_schema.tables
WHERE table_schema = 'steam' AND table_type = 'BASE TABLE';
