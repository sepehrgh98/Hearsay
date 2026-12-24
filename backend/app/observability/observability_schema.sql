CREATE TABLE IF NOT EXISTS llm_calls (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    review_id uuid,
    version integer,
    source text NOT NULL CHECK (source IN ('review', 'assistant', 'quick_check', 'mcp', 'eval')),
    agent text NOT NULL,
    provider text NOT NULL,
    model text NOT NULL,
    tier text NOT NULL CHECK (tier IN ('fast', 'strong')),
    input_tokens integer,
    output_tokens integer,
    latency_ms double precision NOT NULL,
    cost_usd double precision,
    cache_hit boolean NOT NULL DEFAULT false,
    ok boolean NOT NULL,
    error_kind text,
    created_at timestamptz NOT NULL,
    CHECK ((review_id IS NULL) = (version IS NULL)),
    CHECK (ok = (error_kind IS NULL))
);

CREATE INDEX IF NOT EXISTS llm_calls_review_version_idx ON llm_calls (review_id, version)
    WHERE review_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS llm_calls_created_at_idx ON llm_calls (created_at);

CREATE TABLE IF NOT EXISTS step_timings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    review_id uuid,
    version integer,
    source text NOT NULL CHECK (source IN ('review', 'assistant', 'quick_check', 'mcp', 'eval')),
    agent text NOT NULL,
    step text NOT NULL CHECK (step IN ('retrieval', 'reranking')),
    latency_ms double precision NOT NULL,
    created_at timestamptz NOT NULL,
    CHECK ((review_id IS NULL) = (version IS NULL))
);

ALTER TABLE step_timings ADD COLUMN IF NOT EXISTS cache_hit boolean;

CREATE INDEX IF NOT EXISTS step_timings_review_version_idx ON step_timings (review_id, version)
    WHERE review_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS step_timings_created_at_idx ON step_timings (created_at);

-- Upgrade existing ledgers once, under the schema initialization lock.
DO $$
DECLARE
    target text;
BEGIN
    FOREACH target IN ARRAY ARRAY['llm_calls', 'step_timings'] LOOP
        IF EXISTS (SELECT FROM pg_constraint WHERE conrelid = target::regclass
                   AND conname = target || '_source_check'
                   AND pg_get_constraintdef(oid) NOT LIKE '%business%') THEN
            EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', target, target || '_source_check');
            EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I CHECK
                (source IN (''review'', ''assistant'', ''quick_check'', ''mcp'', ''eval'', ''business''))',
                target, target || '_source_check');
        END IF;
    END LOOP;
END $$;

ALTER TABLE llm_calls ADD COLUMN IF NOT EXISTS business_id uuid,
    ADD COLUMN IF NOT EXISTS business_job_id uuid;
CREATE INDEX IF NOT EXISTS llm_calls_business_job ON llm_calls (business_id,business_job_id)
    WHERE business_id IS NOT NULL;
