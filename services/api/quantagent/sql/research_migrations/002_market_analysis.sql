CREATE TABLE IF NOT EXISTS research_membership_snapshots (
    membership_snapshot_id CHAR(32) NOT NULL PRIMARY KEY,
    universe VARCHAR(32) NOT NULL,
    as_of_trade_date DATE NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    payload JSON NOT NULL,
    stored_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS research_constituent_batches (
    constituent_batch_id CHAR(32) NOT NULL PRIMARY KEY,
    membership_snapshot_id CHAR(32) NOT NULL,
    as_of_trade_date DATE NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    payload JSON NOT NULL,
    stored_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT fk_constituent_membership FOREIGN KEY (membership_snapshot_id) REFERENCES research_membership_snapshots(membership_snapshot_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS research_analysis_snapshots (
    analysis_id CHAR(32) NOT NULL PRIMARY KEY,
    index_batch_id CHAR(32) NOT NULL,
    membership_snapshot_id CHAR(32) NULL,
    constituent_batch_id CHAR(32) NULL,
    as_of_trade_date DATE NOT NULL,
    status VARCHAR(24) NOT NULL,
    request_hash CHAR(64) NOT NULL,
    config_hash CHAR(64) NOT NULL,
    algorithm_hash CHAR(64) NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    payload JSON NOT NULL,
    stored_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    KEY idx_analysis_lookup (as_of_trade_date, request_hash, stored_at),
    CONSTRAINT fk_analysis_index FOREIGN KEY (index_batch_id) REFERENCES research_data_batches(batch_id),
    CONSTRAINT fk_analysis_membership FOREIGN KEY (membership_snapshot_id) REFERENCES research_membership_snapshots(membership_snapshot_id),
    CONSTRAINT fk_analysis_constituent FOREIGN KEY (constituent_batch_id) REFERENCES research_constituent_batches(constituent_batch_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
