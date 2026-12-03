CREATE TABLE portfolio_broker_execution_accounts (
  user_id uuid PRIMARY KEY REFERENCES atlas_users(id) ON DELETE CASCADE,
  account_digest char(64) NOT NULL
);

CREATE TABLE portfolio_broker_execution_days (
  user_id uuid NOT NULL REFERENCES portfolio_broker_execution_accounts(user_id) ON DELETE CASCADE,
  trade_date date NOT NULL,
  receipt_digest char(64) NOT NULL,
  conflict_digest char(64),
  execution_count integer NOT NULL CHECK (execution_count BETWEEN 0 AND 5000),
  acquired_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (user_id,trade_date)
);

CREATE TABLE portfolio_broker_equity_executions (
  user_id uuid NOT NULL,
  trade_date date NOT NULL,
  execution_digest char(64) NOT NULL,
  isin char(12) NOT NULL CHECK (isin ~ '^INE[A-Z0-9]{8}[0-9]$'),
  trade_side varchar(4) NOT NULL CHECK (trade_side IN ('BUY','SELL')),
  quantity numeric(20,6) NOT NULL CHECK (quantity>0),
  price numeric(20,6) NOT NULL CHECK (price>0),
  gross numeric(20,6) NOT NULL CHECK (gross>0),
  PRIMARY KEY (user_id,trade_date,execution_digest),
  FOREIGN KEY (user_id,trade_date) REFERENCES portfolio_broker_execution_days(user_id,trade_date) ON DELETE CASCADE
);

CREATE INDEX portfolio_broker_equity_execution_match_idx
 ON portfolio_broker_equity_executions(user_id,trade_date,isin,trade_side,quantity,price,gross);
