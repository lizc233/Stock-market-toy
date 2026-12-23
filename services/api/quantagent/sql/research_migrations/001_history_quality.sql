CREATE TABLE IF NOT EXISTS research_instruments (
    instrument_id VARCHAR(64) NOT NULL PRIMARY KEY,
    symbol VARCHAR(32) NOT NULL UNIQUE,
    metadata JSON NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS research_data_batches (
    batch_id CHAR(32) NOT NULL PRIMARY KEY,
    instrument_id VARCHAR(64) NOT NULL,
    dataset_id CHAR(64) NOT NULL,
    data_revision CHAR(64) NOT NULL,
    source VARCHAR(32) NOT NULL,
    requested_start DATE NOT NULL,
    requested_end DATE NOT NULL,
    expected_trade_date DATE NULL,
    last_complete_trade_date DATE NULL,
    quality_status VARCHAR(24) NOT NULL,
    config_hash CHAR(64) NOT NULL,
    computed_at DATETIME(6) NOT NULL,
    stored_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    payload_sha256 CHAR(64) NOT NULL,
    payload JSON NOT NULL,
    KEY idx_history_lookup (instrument_id, requested_start, requested_end, stored_at),
    KEY idx_history_dataset (dataset_id),
    CONSTRAINT fk_history_instrument FOREIGN KEY (instrument_id) REFERENCES research_instruments(instrument_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS research_daily_bars (
    batch_id CHAR(32) NOT NULL,
    trade_date DATE NOT NULL,
    open DOUBLE NULL,
    high DOUBLE NULL,
    low DOUBLE NULL,
    close DOUBLE NULL,
    volume DOUBLE NULL,
    is_complete BOOLEAN NOT NULL,
    quality_status VARCHAR(24) NOT NULL,
    quality_issues JSON NOT NULL,
    PRIMARY KEY (batch_id, trade_date),
    CONSTRAINT fk_daily_batch FOREIGN KEY (batch_id) REFERENCES research_data_batches(batch_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
