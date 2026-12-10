CREATE TABLE IF NOT EXISTS series (
    id BIGINT NOT NULL AUTO_INCREMENT,
    code VARCHAR(64) NOT NULL,
    name VARCHAR(128) NOT NULL,
    description VARCHAR(1000) NOT NULL DEFAULT '',
    status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uk_series_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

INSERT IGNORE INTO series(id, code, name) VALUES (1, 'x', 'X系列');
INSERT IGNORE INTO series(code, name) VALUES ('fengshen', '封神系列');

CREATE TABLE IF NOT EXISTS type_namespaces (
    id BIGINT NOT NULL AUTO_INCREMENT,
    series_id BIGINT NOT NULL DEFAULT 1,
    code VARCHAR(128) NOT NULL,
    display_name VARCHAR(255) NOT NULL DEFAULT '',
    description VARCHAR(1000) NOT NULL DEFAULT '',
    aliases JSON NULL,
    reserved_ranges JSON NULL,
    next_value BIGINT NOT NULL DEFAULT 1,
    min_value BIGINT NULL,
    max_value BIGINT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uk_series_namespace_code (series_id, code),
    CONSTRAINT fk_namespaces_series FOREIGN KEY (series_id) REFERENCES series(id),
    CONSTRAINT chk_namespace_bounds CHECK (min_value IS NULL OR max_value IS NULL OR min_value <= max_value)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS type_entries (
    id BIGINT NOT NULL AUTO_INCREMENT,
    namespace_id BIGINT NOT NULL,
    value BIGINT NOT NULL,
    symbol VARCHAR(191) NULL,
    project VARCHAR(128) NOT NULL DEFAULT '',
    description VARCHAR(1000) NOT NULL DEFAULT '',
    requirement_ref VARCHAR(255) NOT NULL DEFAULT '',
    requester VARCHAR(128) NOT NULL DEFAULT '',
    request_ip VARCHAR(45) NOT NULL DEFAULT '',
    allocation_id VARCHAR(64) NOT NULL DEFAULT '',
    status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
    revoked_by VARCHAR(128) NOT NULL DEFAULT '',
    revoke_ip VARCHAR(45) NOT NULL DEFAULT '',
    revoke_reason VARCHAR(500) NOT NULL DEFAULT '',
    revoked_at TIMESTAMP(6) NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    active_value BIGINT GENERATED ALWAYS AS (
        CASE WHEN status = 'REVOKED' THEN NULL ELSE value END
    ) STORED,
    active_symbol VARCHAR(191) GENERATED ALWAYS AS (
        CASE WHEN status = 'REVOKED' THEN NULL ELSE symbol END
    ) STORED,
    PRIMARY KEY (id),
    UNIQUE KEY uk_namespace_active_value (namespace_id, active_value),
    UNIQUE KEY uk_namespace_active_symbol (namespace_id, active_symbol),
    KEY idx_entries_project (project),
    KEY idx_entries_description (description(191)),
    KEY idx_entries_allocation (allocation_id),
    KEY idx_entries_namespace_status (namespace_id, status),
    CONSTRAINT fk_entries_namespace FOREIGN KEY (namespace_id) REFERENCES type_namespaces(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS projects (
    id BIGINT NOT NULL AUTO_INCREMENT,
    series_id BIGINT NOT NULL DEFAULT 1,
    name VARCHAR(128) NOT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uk_series_project_name (series_id, name),
    CONSTRAINT fk_projects_series FOREIGN KEY (series_id) REFERENCES series(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS allocation_requests (
    series_id BIGINT NOT NULL,
    request_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    fingerprint CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    allocation_id VARCHAR(64) NOT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (series_id, request_id),
    CONSTRAINT fk_allocation_requests_series FOREIGN KEY (series_id) REFERENCES series(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
