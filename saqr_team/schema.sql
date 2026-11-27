-- Saqr AI Social Team - persistent schema (SQLite / libSQL dialect).
-- Local dev and Turso run this exact SQL; no divergence between environments.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS settings (
  key        TEXT PRIMARY KEY,
  value      TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS agents (
  id           TEXT PRIMARY KEY,
  name         TEXT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'idle',   -- idle | working | failed
  last_run_at  TEXT,
  health       TEXT NOT NULL DEFAULT 'unknown', -- ok | degraded | failed | unknown
  updated_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS tasks (
  id             TEXT PRIMARY KEY,
  type           TEXT NOT NULL,                 -- trend_scan | daily_plan | produce | publish | analytics | render_video
  payload_json   TEXT NOT NULL DEFAULT '{}',
  status         TEXT NOT NULL DEFAULT 'queued', -- queued | running | done | failed | cancelled
  checkpoint_json TEXT NOT NULL DEFAULT '{}',
  attempts       INTEGER NOT NULL DEFAULT 0,
  max_attempts   INTEGER NOT NULL DEFAULT 3,
  agent          TEXT,
  content_id     TEXT,
  error          TEXT,
  created_at     TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, type);

CREATE TABLE IF NOT EXISTS content_items (
  id            TEXT PRIMARY KEY,               -- CNT-YYYYMMDD-0007 (never reused)
  version       INTEGER NOT NULL DEFAULT 1,
  parent_id     TEXT,                            -- set when an item is re-versioned after revision
  pillar        TEXT NOT NULL,
  topic         TEXT NOT NULL,
  platform      TEXT NOT NULL DEFAULT 'facebook', -- facebook | instagram | both
  format        TEXT NOT NULL DEFAULT 'post',     -- post | carousel | reel | video | story | question
  objective     TEXT NOT NULL DEFAULT '',
  audience      TEXT NOT NULL DEFAULT '',
  hook          TEXT NOT NULL DEFAULT '',
  body          TEXT NOT NULL DEFAULT '',
  visual_spec   TEXT NOT NULL DEFAULT '',
  duration_s    INTEGER,
  scheduled_at  TEXT,
  priority      INTEGER NOT NULL DEFAULT 3,      -- 1 = urgent, 5 = backlog
  status        TEXT NOT NULL DEFAULT 'IDEA',
  approval      TEXT NOT NULL DEFAULT 'none',     -- none | required | approved | rejected | revision
  approval_mode TEXT NOT NULL DEFAULT 'C',        -- A | B | C effective for this item
  source_refs   TEXT NOT NULL DEFAULT '[]',      -- [{url, title, published_at, verified}]
  qc_json       TEXT NOT NULL DEFAULT '{}',
  created_at    TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_content_status ON content_items(status, scheduled_at);

CREATE TABLE IF NOT EXISTS content_versions (
  content_id TEXT NOT NULL,
  version     INTEGER NOT NULL,
  body        TEXT NOT NULL,
  hook        TEXT NOT NULL DEFAULT '',
  edited_by   TEXT NOT NULL DEFAULT 'agent',
  reason      TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (content_id, version)
);

-- Duplicate publishing guard: UNIQUE on the dedupe key is the real protection,
-- even if a workflow is re-run after a partial failure.
CREATE TABLE IF NOT EXISTS publish_log (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  content_id   TEXT NOT NULL,
  platform     TEXT NOT NULL,
  external_id  TEXT,
  published_at TEXT NOT NULL DEFAULT (datetime('now')),
  dedupe_key   TEXT NOT NULL UNIQUE,
  status       TEXT NOT NULL DEFAULT 'published', -- published | dry_run | failed
  response     TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_publish_content ON publish_log(content_id);

CREATE TABLE IF NOT EXISTS telegram_commands (
  update_id   INTEGER PRIMARY KEY,
  chat_id     TEXT NOT NULL,
  from_user   TEXT NOT NULL DEFAULT '',
  text        TEXT NOT NULL DEFAULT '',
  payload    TEXT NOT NULL DEFAULT '{}',
  status      TEXT NOT NULL DEFAULT 'pending', -- pending | running | done | rejected | failed
  result      TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS telegram_replies (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id   TEXT NOT NULL,
  text      TEXT NOT NULL,
  sent_at   TEXT,
  status    TEXT NOT NULL DEFAULT 'pending'
);

CREATE TABLE IF NOT EXISTS trends (
  id           TEXT PRIMARY KEY,
  title        TEXT NOT NULL,
  source_url   TEXT NOT NULL,
  published_at TEXT,
  retrieved_at TEXT NOT NULL DEFAULT (datetime('now')),
  verified     TEXT NOT NULL DEFAULT 'RUMOR',    -- CONFIRMED | RUMOR
  relevance    INTEGER NOT NULL DEFAULT 0,        -- 0-100
  education    INTEGER NOT NULL DEFAULT 0,        -- 0-100
  potential    INTEGER NOT NULL DEFAULT 0,        -- 0-100
  summary      TEXT NOT NULL DEFAULT '',
  status       TEXT NOT NULL DEFAULT 'new',       -- new | evaluated | planned | rejected
  content_id   TEXT
);

CREATE TABLE IF NOT EXISTS analytics_daily (
  platform     TEXT NOT NULL,
  content_id   TEXT,
  metric       TEXT NOT NULL,
  value        REAL NOT NULL,
  collected_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (platform, content_id, metric, collected_at)
);

CREATE TABLE IF NOT EXISTS decisions (
  id             TEXT PRIMARY KEY,
  agent          TEXT NOT NULL,
  decision       TEXT NOT NULL,
  justification  TEXT NOT NULL,
  refs           TEXT NOT NULL DEFAULT '[]',
  created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS errors (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  component    TEXT NOT NULL,
  message      TEXT NOT NULL,
  context_json TEXT NOT NULL DEFAULT '{}',
  resolved     INTEGER NOT NULL DEFAULT 0,
  created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
