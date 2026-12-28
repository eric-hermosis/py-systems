BEGIN;

CREATE SCHEMA authorization_schema;
REVOKE ALL ON SCHEMA authorization_schema FROM PUBLIC;
SET LOCAL search_path = authorization_schema, pg_catalog;

CREATE TABLE grants_table (
    grant_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    grant_id uuid NOT NULL UNIQUE,
    account_id uuid NOT NULL,
    organization_id uuid NOT NULL,
    member_id uuid NOT NULL,
    context_id uuid NOT NULL,
    client_id text NOT NULL,
    grant_redirect_uri text NOT NULL,
    grant_scope text NOT NULL,
    grant_refreshable boolean NOT NULL,
    grant_created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    grant_expires_at timestamptz NOT NULL,
    grant_revoked_at timestamptz,
    code_hash bytea NOT NULL UNIQUE,
    code_challenge text NOT NULL,
    code_expires_at timestamptz NOT NULL,
    code_used_at timestamptz,
    CHECK (grant_scope <> ''),
    CHECK (octet_length(code_hash) = 32),
    CHECK (code_challenge ~ '^[A-Za-z0-9_-]{43}$'),
    CHECK (grant_created_at < code_expires_at AND code_expires_at <= grant_expires_at),
    CHECK (code_used_at IS NULL OR code_used_at < code_expires_at)
);

CREATE INDEX grants_expiration_index ON grants_table (grant_expires_at);

CREATE TABLE refresh_tokens_table (
    refresh_token_hash bytea PRIMARY KEY,
    grant_pk bigint NOT NULL REFERENCES grants_table (grant_pk) ON DELETE CASCADE,
    refresh_token_used_at timestamptz,
    CHECK (octet_length(refresh_token_hash) = 32)
);

CREATE INDEX refresh_tokens_by_grant_index ON refresh_tokens_table (grant_pk);
CREATE UNIQUE INDEX active_refresh_tokens_index ON refresh_tokens_table (grant_pk)
    WHERE refresh_token_used_at IS NULL;

COMMIT;
