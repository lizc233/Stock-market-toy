CREATE TABLE IF NOT EXISTS watchlist_groups (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    name VARCHAR(64) NOT NULL,
    sort_order INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_watchlist_groups_name (name),
    KEY idx_watchlist_groups_order (sort_order, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS watchlist_items (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    group_id BIGINT UNSIGNED NOT NULL,
    symbol VARCHAR(32) NOT NULL,
    name VARCHAR(120) NOT NULL DEFAULT '',
    market VARCHAR(16) NOT NULL DEFAULT 'CN',
    asset_type VARCHAR(16) NOT NULL DEFAULT 'stock',
    sort_order INT NOT NULL DEFAULT 0,
    notes VARCHAR(500) NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_watchlist_group_symbol (group_id, symbol),
    KEY idx_watchlist_items_order (group_id, sort_order, id),
    CONSTRAINT fk_watchlist_items_group
        FOREIGN KEY (group_id) REFERENCES watchlist_groups (id)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS research_news_articles (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    content_hash CHAR(64) NOT NULL,
    source VARCHAR(32) NOT NULL,
    title VARCHAR(500) NOT NULL,
    summary TEXT NOT NULL,
    url VARCHAR(1000) NOT NULL DEFAULT '',
    published_at DATETIME NOT NULL,
    topics TEXT NOT NULL,
    sentiment VARCHAR(16) NOT NULL DEFAULT '中性',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_research_news_hash (content_hash),
    KEY idx_research_news_published (published_at),
    KEY idx_research_news_source (source, published_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS research_topic_heat_daily (
    trade_date DATE NOT NULL,
    topic VARCHAR(64) NOT NULL,
    news_count INT NOT NULL DEFAULT 0,
    source_count INT NOT NULL DEFAULT 0,
    discussion_count INT NOT NULL DEFAULT 0,
    heat_score DECIMAL(6,2) NOT NULL DEFAULT 0,
    sentiment_score DECIMAL(6,3) NOT NULL DEFAULT 0,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (trade_date, topic),
    KEY idx_topic_heat_topic_date (topic, trade_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

