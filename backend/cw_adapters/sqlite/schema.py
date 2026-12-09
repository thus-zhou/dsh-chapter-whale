"""SQL schemas for the workspace ledger and per-book stores."""

from __future__ import annotations

WORKSPACE_SCHEMA = 3
WORKSPACE_MIGRATIONS = {
    1: """
CREATE TABLE books (
  book_id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  root_path TEXT NOT NULL,
  created_utc TEXT NOT NULL,
  legacy_id TEXT,
  aliases_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE sessions (
  session_id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL,
  book_id TEXT,
  label TEXT NOT NULL DEFAULT '',
  revision INTEGER NOT NULL DEFAULT 0,
  created_utc TEXT NOT NULL
);
CREATE TABLE messages (
  message_id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
  client_message_id TEXT,
  role TEXT NOT NULL,
  text TEXT NOT NULL DEFAULT '',
  attachments_json TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'completed',
  request_digest TEXT,
  response_json TEXT,
  created_utc TEXT NOT NULL,
  UNIQUE (session_id, client_message_id)
);
CREATE TABLE events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL UNIQUE,
  workspace_id TEXT NOT NULL,
  session_id TEXT NOT NULL,
  book_id TEXT,
  occurred_at TEXT NOT NULL,
  type TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  scope_json TEXT NOT NULL DEFAULT '{}',
  durable INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX idx_events_session ON events(session_id, seq);
CREATE INDEX idx_events_book ON events(book_id, seq);
CREATE TABLE runs (
  run_id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  book_id TEXT,
  subject TEXT NOT NULL DEFAULT 'author:local',
  state TEXT NOT NULL,
  plan_rev INTEGER NOT NULL DEFAULT 0,
  rev INTEGER NOT NULL DEFAULT 0,
  created_utc TEXT NOT NULL,
  updated_utc TEXT NOT NULL,
  budget_json TEXT NOT NULL DEFAULT '{}',
  purpose TEXT NOT NULL DEFAULT '',
  lease_owner TEXT,
  lease_until_utc TEXT,
  fence INTEGER NOT NULL DEFAULT 0,
  amendment_json TEXT
);
CREATE INDEX idx_runs_session ON runs(session_id);
CREATE TABLE steps (
  step_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL,
  kind TEXT NOT NULL,
  status TEXT NOT NULL,
  plan_rev INTEGER NOT NULL DEFAULT 0,
  payload_json TEXT NOT NULL DEFAULT '{}',
  created_utc TEXT NOT NULL,
  updated_utc TEXT NOT NULL,
  UNIQUE (run_id, ordinal)
);
CREATE TABLE tool_calls (
  call_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
  step_id TEXT NOT NULL,
  tool_id TEXT NOT NULL,
  tool_version TEXT NOT NULL,
  op_id TEXT NOT NULL UNIQUE,
  input_digest TEXT NOT NULL,
  args_json TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'planned',
  plan_rev INTEGER NOT NULL DEFAULT 0,
  dispatch_started INTEGER NOT NULL DEFAULT 0,
  result_json TEXT,
  error_json TEXT,
  created_utc TEXT NOT NULL,
  updated_utc TEXT NOT NULL
);
CREATE INDEX idx_calls_run ON tool_calls(run_id);
CREATE TABLE grants (
  grant_id TEXT PRIMARY KEY,
  subject TEXT NOT NULL,
  effect TEXT NOT NULL CHECK (effect IN ('allow','deny')),
  tool_pattern TEXT NOT NULL,
  family TEXT NOT NULL DEFAULT '',
  risk_ceiling INTEGER NOT NULL,
  scope_json TEXT NOT NULL,
  constraints_json TEXT NOT NULL DEFAULT '{}',
  policy_rev INTEGER NOT NULL,
  expires_at TEXT,
  uses_remaining INTEGER,
  revoked_at TEXT,
  created_utc TEXT NOT NULL
);
CREATE INDEX idx_grants_subject ON grants(subject, revoked_at);
CREATE TABLE approvals (
  approval_id TEXT PRIMARY KEY,
  subject TEXT NOT NULL,
  tool_id TEXT NOT NULL,
  args_digest TEXT NOT NULL,
  scope_json TEXT NOT NULL,
  risk INTEGER NOT NULL,
  op_id TEXT NOT NULL,
  policy_rev INTEGER NOT NULL,
  nonce TEXT NOT NULL UNIQUE,
  state TEXT NOT NULL DEFAULT 'pending',
  run_id TEXT,
  decision_json TEXT,
  created_utc TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  decided_utc TEXT
);
CREATE TABLE providers (
  provider_id TEXT PRIMARY KEY,
  protocol TEXT NOT NULL,
  display_name TEXT NOT NULL,
  base_url TEXT,
  secret_ref TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE model_profiles (
  provider_id TEXT NOT NULL REFERENCES providers(provider_id) ON DELETE CASCADE,
  model_id TEXT NOT NULL,
  tool_mode TEXT NOT NULL DEFAULT 'native',
  efforts_json TEXT NOT NULL DEFAULT '["auto","off","low","medium","high","max"]',
  usage_protocol TEXT NOT NULL DEFAULT 'openai-chat',
  reasoning_included_in_output INTEGER,
  stream_usage TEXT NOT NULL DEFAULT 'complete',
  display_name TEXT NOT NULL DEFAULT '',
  revision INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (provider_id, model_id)
);
CREATE TABLE routing_config (
  workspace_id TEXT PRIMARY KEY,
  revision INTEGER NOT NULL,
  default_binding_json TEXT NOT NULL,
  default_effort TEXT NOT NULL,
  scenes_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE price_versions (
  price_id TEXT PRIMARY KEY,
  provider_id TEXT NOT NULL,
  model_id TEXT NOT NULL,
  effective_from_utc TEXT NOT NULL,
  effective_to_utc TEXT,
  currency TEXT NOT NULL CHECK (currency IN ('CNY','USD')),
  unit INTEGER NOT NULL DEFAULT 1000000,
  input_rate TEXT NOT NULL,
  output_rate TEXT NOT NULL,
  cache_read_rate TEXT,
  cache_write_rate TEXT,
  reasoning_rate TEXT,
  inherit_json TEXT NOT NULL DEFAULT '[]',
  fx_id TEXT,
  rev INTEGER NOT NULL,
  created_utc TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_price_unique ON price_versions(provider_id, model_id, effective_from_utc);
CREATE INDEX idx_price_lookup ON price_versions(provider_id, model_id, effective_from_utc);
CREATE TABLE model_attempts (
  attempt_id TEXT PRIMARY KEY,
  logical_call_id TEXT NOT NULL,
  ordinal INTEGER NOT NULL,
  run_id TEXT NOT NULL DEFAULT '',
  step_id TEXT NOT NULL DEFAULT '',
  scope TEXT NOT NULL,
  book_id TEXT,
  chapter_id TEXT,
  scene TEXT NOT NULL,
  provider_id TEXT NOT NULL,
  model_id TEXT NOT NULL,
  config_rev INTEGER NOT NULL,
  price_id TEXT,
  effort_requested TEXT NOT NULL,
  effort_effective TEXT NOT NULL,
  started_utc TEXT NOT NULL,
  finished_utc TEXT,
  provider_request_id TEXT,
  status TEXT NOT NULL,
  usage_state TEXT NOT NULL,
  agent_id TEXT,
  UNIQUE (logical_call_id, ordinal)
);
CREATE INDEX idx_attempt_cost ON model_attempts(book_id, chapter_id, started_utc);
CREATE INDEX idx_attempt_model ON model_attempts(provider_id, model_id, started_utc);
CREATE TABLE usage_parts (
  attempt_id TEXT PRIMARY KEY REFERENCES model_attempts(attempt_id) ON DELETE CASCADE,
  uncached_input INTEGER,
  cache_read INTEGER,
  cache_write INTEGER,
  output_total INTEGER,
  reasoning INTEGER,
  reasoning_included_in_output INTEGER,
  protocol TEXT NOT NULL,
  source TEXT NOT NULL,
  raw_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE charge_entries (
  entry_id TEXT PRIMARY KEY,
  attempt_id TEXT NOT NULL,
  charge_kind TEXT NOT NULL,
  currency TEXT,
  amount TEXT,
  adjustment TEXT NOT NULL DEFAULT 'charge',
  source_ref TEXT NOT NULL,
  price_id TEXT,
  fx_id TEXT,
  rev INTEGER NOT NULL,
  created_utc TEXT NOT NULL
);
CREATE INDEX idx_charge_attempt ON charge_entries(attempt_id);
CREATE TABLE bill_lines (
  provider_id TEXT NOT NULL,
  invoice_id TEXT NOT NULL,
  line_id TEXT NOT NULL,
  amount TEXT NOT NULL,
  currency TEXT NOT NULL,
  matching_attempt_id TEXT,
  imported_utc TEXT NOT NULL,
  raw_json TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY (provider_id, invoice_id, line_id)
);
CREATE TABLE budget_reservations (
  reservation_id TEXT PRIMARY KEY,
  budget_group TEXT NOT NULL,
  attempt_id TEXT NOT NULL,
  amount TEXT NOT NULL,
  currency TEXT NOT NULL,
  state TEXT NOT NULL,
  created_utc TEXT NOT NULL
);
CREATE TABLE secrets (
  secret_ref TEXT PRIMARY KEY,
  cipher TEXT NOT NULL,
  nonce TEXT NOT NULL,
  created_utc TEXT NOT NULL,
  updated_utc TEXT NOT NULL
);
CREATE TABLE jobs (
  job_id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  principal_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  schedule_json TEXT NOT NULL,
  tz TEXT NOT NULL,
  misfire_policy TEXT NOT NULL,
  grants_json TEXT NOT NULL DEFAULT '[]',
  budget_group TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  revision INTEGER NOT NULL DEFAULT 0,
  created_utc TEXT NOT NULL
);
CREATE TABLE job_slots (
  slot_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  slot_key TEXT NOT NULL UNIQUE,
  book_id TEXT NOT NULL,
  local_occurrence TEXT NOT NULL,
  tz TEXT NOT NULL,
  instant_utc TEXT NOT NULL,
  job_revision INTEGER NOT NULL,
  state TEXT NOT NULL,
  lease_owner TEXT,
  lease_until_utc TEXT,
  fence INTEGER NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0,
  updated_utc TEXT NOT NULL
);
CREATE TABLE comments (
  comment_id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  chapter_ref TEXT,
  platform_comment_id TEXT,
  fingerprint TEXT NOT NULL,
  author_hash TEXT,
  body TEXT NOT NULL,
  posted_utc TEXT,
  observed_utc TEXT NOT NULL,
  sentiment TEXT,
  deleted INTEGER NOT NULL DEFAULT 0,
  raw_json TEXT NOT NULL DEFAULT '{}',
  UNIQUE (book_id, fingerprint)
);
CREATE TABLE ranking_snapshots (
  snapshot_id TEXT PRIMARY KEY,
  genre TEXT NOT NULL,
  list_id TEXT NOT NULL,
  window TEXT NOT NULL,
  source_url TEXT NOT NULL,
  observed_utc TEXT NOT NULL,
  rows_json TEXT NOT NULL,
  page_fingerprint TEXT
);
CREATE TABLE briefs (
  brief_id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  brief_type TEXT NOT NULL,
  window_start TEXT NOT NULL,
  window_end TEXT NOT NULL,
  policy_rev INTEGER NOT NULL,
  payload_json TEXT NOT NULL,
  created_utc TEXT NOT NULL,
  updated_utc TEXT NOT NULL,
  UNIQUE (book_id, brief_type, window_start, window_end, policy_rev)
);
CREATE TABLE brief_suggestions (
  suggestion_id TEXT PRIMARY KEY,
  brief_id TEXT NOT NULL REFERENCES briefs(brief_id) ON DELETE CASCADE,
  text TEXT NOT NULL,
  evidence_json TEXT NOT NULL DEFAULT '[]',
  state TEXT NOT NULL DEFAULT 'proposed',
  adopted_op_id TEXT,
  adopted_version_id TEXT
);
CREATE TABLE config_proposals (
  proposal_id TEXT PRIMARY KEY,
  op_id TEXT NOT NULL UNIQUE,
  diff_json TEXT NOT NULL,
  redacted_json TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'proposed',
  expected_rev INTEGER NOT NULL,
  created_utc TEXT NOT NULL,
  applied_utc TEXT
);
CREATE TABLE inbox (
  item_id TEXT PRIMARY KEY,
  book_id TEXT,
  kind TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_utc TEXT NOT NULL,
  read_utc TEXT,
  UNIQUE (kind, item_id)
);
CREATE TABLE adoptions (
  adoption_id TEXT PRIMARY KEY,
  suggestion_id TEXT NOT NULL,
  book_id TEXT NOT NULL,
  op_id TEXT NOT NULL UNIQUE,
  expected_version_id TEXT,
  proposal_kind TEXT NOT NULL,
  proposal_json TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'adopted',
  created_utc TEXT NOT NULL,
  revoked_utc TEXT
);
CREATE TABLE publication_intents (
  intent_id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  account_id TEXT NOT NULL,
  remote_book_id TEXT NOT NULL,
  remote_chapter_slot TEXT NOT NULL,
  version_id TEXT NOT NULL,
  body_sha256 TEXT NOT NULL,
  policy_rev INTEGER NOT NULL,
  mode TEXT NOT NULL,
  scheduled_utc TEXT,
  op_id TEXT NOT NULL,
  state TEXT NOT NULL,
  remote_state TEXT NOT NULL DEFAULT 'unknown',
  receipt_ref TEXT,
  created_utc TEXT NOT NULL,
  updated_utc TEXT NOT NULL,
  UNIQUE (account_id, remote_book_id, remote_chapter_slot)
);
CREATE TABLE publication_receipts (
  receipt_id TEXT PRIMARY KEY,
  intent_id TEXT NOT NULL,
  remote_state TEXT NOT NULL,
  remote_body_sha256 TEXT,
  observed_utc TEXT NOT NULL,
  evidence_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE outbox (
  outbox_id TEXT PRIMARY KEY,
  topic TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_utc TEXT NOT NULL,
  delivered_utc TEXT
);
""",
    2: "ALTER TABLE runs ADD COLUMN run_mode TEXT NOT NULL DEFAULT 'interactive';",
    3: "ALTER TABLE budget_reservations ADD COLUMN release_reason TEXT;",
}
