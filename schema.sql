-- Gold layer: star schema. Run automatically by pipeline/load.py,
-- or by hand:  mysql -u retail -p retail < schema.sql

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_key   INT          NOT NULL,
    customer_id    VARCHAR(20)  NOT NULL,
    is_placeholder TINYINT(1)   NOT NULL DEFAULT 0,   -- 1 for the CASH customer (R3)
    PRIMARY KEY (customer_key),
    UNIQUE KEY uq_customer_id (customer_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_product (
    product_key    INT          NOT NULL,
    stock_code     VARCHAR(20)  NOT NULL,             -- upper case, so 85123a and 85123A are one product
    description    VARCHAR(255) NOT NULL DEFAULT '',  -- most common description for the code
    is_non_product TINYINT(1)   NOT NULL DEFAULT 0,   -- postage, fees, adjustments (R4)
    PRIMARY KEY (product_key),
    UNIQUE KEY uq_stock_code (stock_code)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_country (
    country_key  INT          NOT NULL,
    country_raw  VARCHAR(50)  NOT NULL,               -- as typed in the source
    country_name VARCHAR(50)  NOT NULL,
    region       VARCHAR(50)  NOT NULL,
    PRIMARY KEY (country_key),
    UNIQUE KEY uq_country_raw (country_raw),
    KEY ix_region (region)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_date (
    date_key   INT         NOT NULL,                  -- 20101224
    full_date  DATE        NOT NULL,
    year       SMALLINT    NOT NULL,
    month      TINYINT     NOT NULL,
    day        TINYINT     NOT NULL,
    month_label CHAR(7)    NOT NULL,                  -- '2010-12'
    day_name   VARCHAR(10) NOT NULL,
    PRIMARY KEY (date_key),
    UNIQUE KEY uq_full_date (full_date),
    KEY ix_month_label (month_label)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS fact_invoice_line (
    line_id        BIGINT        NOT NULL AUTO_INCREMENT,
    source_file    VARCHAR(100)  NOT NULL,
    source_row     INT           NOT NULL,            -- row number in the source, for tracing
    invoice        VARCHAR(20)   NOT NULL,
    invoice_ts     DATETIME      NOT NULL,
    date_key       INT           NOT NULL,
    customer_key   INT           NOT NULL,
    product_key    INT           NOT NULL,
    country_key    INT           NOT NULL,
    quantity       INT           NOT NULL,
    price          DECIMAL(12,3) NOT NULL,            -- GBP per unit
    gross_gbp      DECIMAL(18,3) NOT NULL,            -- quantity * price, exact (R6)
    fx_rate        DECIMAL(10,4) NOT NULL,            -- GBP -> USD used (R7)
    fx_rate_date   DATE          NOT NULL,            -- day that rate belongs to (R7)
    gross_usd      DECIMAL(22,7) NOT NULL,            -- gross_gbp * fx_rate, exact
    is_cancellation TINYINT(1)   NOT NULL,            -- R2
    is_writeoff     TINYINT(1)   NOT NULL,            -- R2
    is_cash_sale    TINYINT(1)   NOT NULL,            -- R3
    is_non_product  TINYINT(1)   NOT NULL,            -- R4
    is_zero_price   TINYINT(1)   NOT NULL,            -- R5
    is_revenue      TINYINT(1)   NOT NULL,            -- counts towards product revenue
    PRIMARY KEY (line_id),
    UNIQUE KEY uq_source_row (source_file, source_row),
    KEY ix_date (date_key),
    KEY ix_customer (customer_key),
    KEY ix_product_date (product_key, date_key),
    KEY ix_country (country_key),
    KEY ix_invoice (invoice),
    CONSTRAINT fk_fact_date     FOREIGN KEY (date_key)     REFERENCES dim_date (date_key),
    CONSTRAINT fk_fact_customer FOREIGN KEY (customer_key) REFERENCES dim_customer (customer_key),
    CONSTRAINT fk_fact_product  FOREIGN KEY (product_key)  REFERENCES dim_product (product_key),
    CONSTRAINT fk_fact_country  FOREIGN KEY (country_key)  REFERENCES dim_country (country_key)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS data_quality_issue (
    issue_id    BIGINT       NOT NULL AUTO_INCREMENT,
    rule        VARCHAR(10)  NOT NULL,                -- R1 ... R8, PARSE
    action      VARCHAR(10)  NOT NULL,                -- removed, rejected, flagged, filled
    source_file VARCHAR(100) NOT NULL,
    source_row  INT          NOT NULL,
    detail      VARCHAR(255) NOT NULL,
    PRIMARY KEY (issue_id),
    KEY ix_rule (rule),
    KEY ix_source (source_file, source_row)
) ENGINE=InnoDB;
