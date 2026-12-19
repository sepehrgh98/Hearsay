CREATE TABLE IF NOT EXISTS businesses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    editor_id uuid REFERENCES editor_accounts (id) ON DELETE CASCADE,
    name text NOT NULL,
    website text NOT NULL,
    business_type text NOT NULL,
    city text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS businesses_owner_idx ON businesses (editor_id, created_at, id);

CREATE TABLE IF NOT EXISTS business_sources (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    address text,
    kind text NOT NULL CHECK (kind IN ('html', 'pdf', 'paste')),
    read_at timestamptz NOT NULL DEFAULT now(),
    fingerprint text,
    title text NOT NULL,
    sentences text[] NOT NULL DEFAULT '{}',
    read_status text NOT NULL,
    warnings text[] NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS business_sources_business_idx ON business_sources (business_id);

CREATE TABLE IF NOT EXISTS business_facts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    category text NOT NULL,
    name text NOT NULL,
    standard_value jsonb NOT NULL,
    display_value text NOT NULL,
    status text NOT NULL CHECK (status IN
        ('found', 'confirmed', 'edited', 'added', 'removed', 'disagreement')),
    citations text[] NOT NULL CHECK (cardinality(citations) > 0),
    changed_at timestamptz NOT NULL DEFAULT now(),
    changed_by text NOT NULL
);
ALTER TABLE business_facts ADD COLUMN IF NOT EXISTS evidence_groups jsonb
    CHECK (evidence_groups IS NULL OR jsonb_typeof(evidence_groups) = 'array');
CREATE INDEX IF NOT EXISTS business_facts_business_idx ON business_facts (business_id);

CREATE TABLE IF NOT EXISTS fact_sheet_versions (
    business_id uuid NOT NULL REFERENCES businesses (id) ON DELETE CASCADE,
    version integer NOT NULL CHECK (version > 0),
    confirmed_at timestamptz NOT NULL DEFAULT now(),
    confirmed_by text NOT NULL,
    facts jsonb NOT NULL CHECK (jsonb_typeof(facts) = 'array'),
    PRIMARY KEY (business_id, version)
);

ALTER TABLE businesses ADD COLUMN IF NOT EXISTS revision bigint NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS business_read_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES businesses ON DELETE CASCADE,
    mode text NOT NULL CHECK (mode IN ('agentic','deterministic')),
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','completed','failed')),
    state jsonb NOT NULL DEFAULT '{}',
    pages_read int NOT NULL DEFAULT 0,
    pages_discovered int NOT NULL DEFAULT 1,
    facts_found int NOT NULL DEFAULT 0,
    model_calls int NOT NULL DEFAULT 0,
    stop_reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS business_active_job ON business_read_jobs(business_id)
    WHERE status IN ('running','queued');
ALTER TABLE business_sources ADD COLUMN IF NOT EXISTS job_id uuid REFERENCES business_read_jobs ON DELETE CASCADE;

CREATE TABLE IF NOT EXISTS business_suggestions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES businesses ON DELETE CASCADE,
    job_id uuid NOT NULL REFERENCES business_read_jobs ON DELETE CASCADE,
    fact_id uuid REFERENCES business_facts ON DELETE CASCADE,
    base_version int NOT NULL,
    suggested_fact jsonb NOT NULL,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','ignored','superseded')),
    created_at timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz
);
CREATE INDEX IF NOT EXISTS suggestions_business ON business_suggestions(business_id,status);

ALTER TABLE businesses ADD COLUMN IF NOT EXISTS selected_location jsonb;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS location_choices jsonb NOT NULL DEFAULT '[]';
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS location_revision bigint NOT NULL DEFAULT 0;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS multiple_locations boolean NOT NULL DEFAULT false;
