-- Batch 4: owner-local held-stock automation. Additive only. Existing decision revisions, notification history and
-- read state remain authoritative; these tables add processing state, material change events, price-zone state,
-- briefings, owner preferences and matured-outcome records. No broker, payment or external-service data.

-- Decision history is immutable. Only checked_at may advance (revalidation of an unchanged plan).
CREATE FUNCTION held_stock_decision_immutable() RETURNS trigger AS $$
BEGIN
  IF NEW.user_id<>OLD.user_id OR NEW.methodology<>OLD.methodology OR NEW.owner_inputs<>OLD.owner_inputs
     OR NEW.evidence_fingerprint<>OLD.evidence_fingerprint OR NEW.generated_at<>OLD.generated_at
     OR NEW.plan IS DISTINCT FROM OLD.plan OR NEW.checked_at<OLD.checked_at THEN
    RAISE EXCEPTION 'held-stock decision revisions are immutable';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER held_stock_decision_immutable_update BEFORE UPDATE ON held_stock_decision_revisions
  FOR EACH ROW EXECUTE FUNCTION held_stock_decision_immutable();

CREATE TABLE held_stock_automation_state (
  user_id uuid PRIMARY KEY REFERENCES atlas_users(id) ON DELETE CASCADE,
  last_processed_revision bigint,
  last_run_at timestamptz,
  last_success_at timestamptz,
  consecutive_failures integer NOT NULL DEFAULT 0 CHECK (consecutive_failures>=0),
  next_attempt_at timestamptz,
  last_error_class varchar(80),
  health varchar(20) NOT NULL DEFAULT 'OK' CHECK (health IN ('OK','STALE','OUTAGE')),
  health_since timestamptz,
  health_notified_date date
);

CREATE TABLE held_stock_change_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES atlas_users(id) ON DELETE CASCADE,
  holding_id bigint,
  identity_key varchar(80) NOT NULL,
  kind varchar(40) NOT NULL,
  severity varchar(10) NOT NULL CHECK (severity IN ('URGENT','MATERIAL','INFO')),
  signature varchar(64) NOT NULL,
  dedupe_key varchar(120) NOT NULL,
  from_revision bigint,
  to_revision bigint NOT NULL,
  detected_at timestamptz NOT NULL,
  summary jsonb NOT NULL,
  group_key varchar(120),
  state varchar(24) NOT NULL DEFAULT 'OPEN'
    CHECK (state IN ('OPEN','PENDING_REVALIDATION','ACKNOWLEDGED','SUPERSEDED','RECOVERED','EXPIRED')),
  notified_at timestamptz,
  notification_id uuid,
  acknowledged_at timestamptz,
  cooldown_until timestamptz,
  superseded_by bigint,
  recovered_at timestamptz,
  UNIQUE (user_id,dedupe_key)
);
CREATE INDEX held_stock_events_owner_open ON held_stock_change_events(user_id,detected_at DESC)
  WHERE state IN ('OPEN','PENDING_REVALIDATION');
CREATE INDEX held_stock_events_holding_kind ON held_stock_change_events(user_id,identity_key,kind,id DESC);

CREATE TABLE held_stock_zone_states (
  user_id uuid NOT NULL REFERENCES atlas_users(id) ON DELETE CASCADE,
  identity_key varchar(80) NOT NULL,
  zone varchar(20) NOT NULL CHECK (zone IN ('ENTRY','TARGET','RISK')),
  side varchar(8) NOT NULL CHECK (side IN ('INSIDE','OUTSIDE')),
  changed_at timestamptz NOT NULL,
  cooldown_until timestamptz,
  last_revision bigint NOT NULL,
  PRIMARY KEY (user_id,identity_key,zone)
);

CREATE TABLE held_stock_briefings (
  user_id uuid NOT NULL REFERENCES atlas_users(id) ON DELETE CASCADE,
  kind varchar(8) NOT NULL CHECK (kind IN ('DAILY','WEEKLY')),
  period_start date NOT NULL,
  content jsonb NOT NULL,
  notification_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id,kind,period_start)
);

CREATE TABLE held_stock_automation_preferences (
  user_id uuid PRIMARY KEY REFERENCES atlas_users(id) ON DELETE CASCADE,
  immediate_enabled boolean NOT NULL DEFAULT true,
  daily_briefing_enabled boolean NOT NULL DEFAULT true,
  weekly_summary_enabled boolean NOT NULL DEFAULT false,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Written once when enough sessions have passed. Never edited; the original revision is never changed.
CREATE TABLE held_stock_decision_outcomes (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES atlas_users(id) ON DELETE CASCADE,
  revision_id bigint NOT NULL REFERENCES held_stock_decision_revisions(id) ON DELETE CASCADE,
  holding_id bigint NOT NULL,
  horizon_sessions integer NOT NULL CHECK (horizon_sessions>0),
  primary_action varchar(40) NOT NULL,
  status varchar(24) NOT NULL CHECK (status IN ('MATURED','INSUFFICIENT_PRICE_EVIDENCE')),
  start_date date,
  end_date date,
  start_close numeric(20,6),
  end_close numeric(20,6),
  unchanged_return_pct numeric(12,4),
  benchmark_return_pct numeric(12,4),
  excess_pct numeric(12,4),
  direction varchar(10) NOT NULL CHECK (direction IN ('ADD','REDUCE','NEUTRAL')),
  consistency varchar(14) NOT NULL CHECK (consistency IN ('CONSISTENT','INCONSISTENT','NOT_APPLICABLE')),
  limitation text NOT NULL,
  computed_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id,revision_id,holding_id,horizon_sessions)
);
CREATE FUNCTION held_stock_outcome_immutable() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'held-stock decision outcomes are immutable'; END $$ LANGUAGE plpgsql;
CREATE TRIGGER held_stock_outcome_immutable_update BEFORE UPDATE ON held_stock_decision_outcomes
  FOR EACH ROW EXECUTE FUNCTION held_stock_outcome_immutable();
