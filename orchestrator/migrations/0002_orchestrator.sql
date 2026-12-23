-- جداول الأوركسترا (الـworker بينشئها لوحده عند أول /step، والملف ده للتوثيق وإعادة البناء)
CREATE TABLE IF NOT EXISTS step_runs (
  ts TEXT, request_id TEXT, step TEXT, provider TEXT,
  status TEXT, http_code INTEGER, ms INTEGER, bytes INTEGER, error TEXT
);
CREATE INDEX IF NOT EXISTS idx_step_runs_ts ON step_runs(ts DESC);

-- قاطع الدورة: مزوّد وقع بصلاحية/فلوس بيتقفل مؤقتًا بدل ما كل طلب يجرّبه
CREATE TABLE IF NOT EXISTS provider_health (
  provider TEXT PRIMARY KEY, status TEXT, until_ts INTEGER, note TEXT, updated_at TEXT
);
