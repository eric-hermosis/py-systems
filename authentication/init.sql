BEGIN;
CREATE SCHEMA authentication_schema;
REVOKE ALL ON SCHEMA authentication_schema FROM PUBLIC;
SET LOCAL search_path = authentication_schema, pg_catalog;

-- Browser state is short-lived and separate from the account transaction.
CREATE TABLE challenges_table (
    context_hash bytea PRIMARY KEY CHECK (octet_length(context_hash) = 32),
    challenge bytea NOT NULL CHECK (octet_length(challenge) = 32),
    expires_at timestamptz NOT NULL
);
CREATE INDEX challenges_expiration_index ON challenges_table(expires_at);

CREATE TABLE limits_table (
    subject_hmac bytea PRIMARY KEY CHECK (octet_length(subject_hmac) = 32),
    attempts integer NOT NULL CHECK (attempts > 0),
    expires_at timestamptz NOT NULL
);
CREATE INDEX limits_expiration_index ON limits_table(expires_at);

CREATE TABLE accounts_table (
    account_pk integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    account_created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    account_disabled_at timestamptz,
    CHECK (account_pk <> 0 OR account_disabled_at IS NOT NULL)
);

CREATE TABLE passwords_table (
    password_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    password_version bigint NOT NULL CHECK (password_version > 0),
    password_hash text NOT NULL CHECK (password_hash <> ''),
    password_created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    account_pk integer NOT NULL,
    UNIQUE (account_pk, password_version),
    FOREIGN KEY (account_pk) REFERENCES accounts_table(account_pk) ON DELETE CASCADE
);

-- Reserve account 0 for dummy verification. The random password was discarded.
-- Refresh its hash when the application's Argon2 parameters change.
INSERT INTO accounts_table (account_pk, account_disabled_at)
OVERRIDING SYSTEM VALUE
VALUES (0, clock_timestamp());

INSERT INTO passwords_table (account_pk, password_version, password_hash)
VALUES (0, 1, '$argon2id$v=19$m=65536,t=3,p=4$5xvch0qAPtZjyjToTqgAlA$21FiWBNgGY4lRYFHZZdAli8DMgZzrISF6wHf9VitrXo');

CREATE VIEW current_password_view AS
    SELECT DISTINCT ON (account_pk)
        account_pk, password_version, password_hash
    FROM passwords_table
    ORDER BY account_pk, password_version DESC;

CREATE TABLE providers_table (
    provider_name text PRIMARY KEY CHECK (btrim(provider_name) <> ''),
    provider_enabled boolean NOT NULL DEFAULT true,
    provider_code_format text CHECK (provider_code_format IN ('token', 'numeric')),
    provider_login_codes boolean NOT NULL DEFAULT false,
    CHECK (NOT provider_login_codes OR provider_code_format IS NOT NULL)
);

INSERT INTO providers_table (provider_name, provider_code_format, provider_login_codes)
VALUES ('username', NULL, false), ('email', 'token', false), ('phone', 'numeric', true);

CREATE TABLE identifiers_table (
    identifier_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_pk integer NOT NULL CHECK (account_pk <> 0)
        REFERENCES accounts_table(account_pk) ON DELETE CASCADE,
    provider_name text NOT NULL REFERENCES providers_table(provider_name),
    identifier_hmac bytea NOT NULL CHECK (octet_length(identifier_hmac) = 32),
    identifier_value bytea,
    identifier_created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    identifier_verified_at timestamptz,
    identifier_version bigint,
    identifier_retired_at timestamptz,
    CONSTRAINT identifier_shape CHECK (
        (provider_name = 'username'
            AND identifier_value IS NULL
            AND identifier_verified_at IS NULL
            AND identifier_version IS NOT NULL
            AND identifier_version > 0)
        OR
        (provider_name <> 'username'
            AND identifier_value IS NOT NULL
            AND octet_length(identifier_value) > 0
            AND identifier_version IS NULL
            AND identifier_retired_at IS NULL)
    )
);

CREATE UNIQUE INDEX username_version_index
    ON identifiers_table(account_pk, identifier_version)
    WHERE identifier_version IS NOT NULL;

CREATE UNIQUE INDEX identifiers_current_username_per_account_index
    ON identifiers_table(account_pk)
    WHERE identifier_version IS NOT NULL AND identifier_retired_at IS NULL;

CREATE UNIQUE INDEX distinct_identifier_per_account_index
    ON identifiers_table(account_pk, provider_name, identifier_hmac)
    WHERE identifier_version IS NULL;

CREATE UNIQUE INDEX identifier_owner_index
    ON identifiers_table(provider_name, identifier_hmac)
    WHERE identifier_retired_at IS NULL
      AND (identifier_version IS NOT NULL OR identifier_verified_at IS NOT NULL);

-- Versioned usernames are writable only through append_username_function.
CREATE VIEW identifiers_view AS
    SELECT identifier_pk, account_pk, provider_name, identifier_value,
           identifier_hmac, identifier_created_at, identifier_verified_at
    FROM identifiers_table
    WHERE identifier_version IS NULL
    WITH LOCAL CHECK OPTION;

-- Keep the lookup stable through session issuance. Expose the current
-- username version even when the provider is disabled for login.
CREATE VIEW login_identifiers_view AS
    SELECT account_pk, account_id, account_disabled_at, identifier_pk,
           provider_name, provider_enabled, identifier_hmac, identifier_version
    FROM identifiers_table AS identifier
    JOIN accounts_table AS account USING (account_pk)
    JOIN providers_table AS provider USING (provider_name)
    WHERE identifier_retired_at IS NULL
      AND (identifier_version IS NOT NULL OR identifier_verified_at IS NOT NULL)
    FOR SHARE OF account, provider
    FOR KEY SHARE OF identifier;

CREATE TABLE sessions_table (
    session_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(), -- management handle  
    session_token_hash bytea NOT NULL UNIQUE CHECK (octet_length(session_token_hash) = 32),
    session_created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    session_last_used_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    session_expires_at timestamptz NOT NULL,
    session_revoked_at timestamptz,
    account_pk integer NOT NULL CHECK (account_pk <> 0),
    FOREIGN KEY (account_pk) REFERENCES accounts_table(account_pk) ON DELETE CASCADE,
    CHECK (session_expires_at > session_created_at)
);

CREATE INDEX sessions_by_account_index ON sessions_table(account_pk);

CREATE INDEX sessions_expiration_index ON sessions_table(session_expires_at);
 
CREATE VIEW active_sessions_view AS
    SELECT session.*, account_id
    FROM sessions_table AS session
    JOIN accounts_table USING (account_pk)
    WHERE account_disabled_at IS NULL
      AND session_revoked_at IS NULL
      AND session_expires_at > statement_timestamp();
 
CREATE TABLE codes_table (
    code_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code_id uuid NOT NULL UNIQUE, 
    code_hmac bytea NOT NULL CHECK (octet_length(code_hmac) = 32),
    code_binding_hash bytea CHECK (octet_length(code_binding_hash) = 32),
    code_attempts integer NOT NULL DEFAULT 0 CHECK (code_attempts BETWEEN 0 AND 5),
    code_created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    code_expires_at timestamptz NOT NULL,
    code_used_at timestamptz,
    code_revoked_at timestamptz,
    code_purpose text NOT NULL CHECK (code_purpose IN ('verification', 'login')),
    CHECK (code_binding_hash IS NULL OR code_purpose = 'verification'),
    identifier_pk bigint NOT NULL REFERENCES identifiers_table(identifier_pk) ON DELETE CASCADE,
    CHECK (code_expires_at > code_created_at),
    CHECK (code_used_at IS NULL OR code_revoked_at IS NULL)
);

CREATE INDEX codes_by_identifier_index ON codes_table(identifier_pk);
CREATE UNIQUE INDEX one_open_code_per_identifier_index ON codes_table(identifier_pk)
    WHERE code_used_at IS NULL AND code_revoked_at IS NULL;

CREATE UNIQUE INDEX code_binding_index ON codes_table(code_binding_hash)
    WHERE code_binding_hash IS NOT NULL;

CREATE VIEW open_verifications_view AS
    SELECT account_id, account_pk, identifier_pk, provider_name, code_binding_hash
    FROM codes_table
    JOIN identifiers_table USING (identifier_pk)
    JOIN accounts_table USING (account_pk)
    WHERE code_purpose = 'verification'
      AND code_binding_hash IS NOT NULL
      AND provider_name IN ('email', 'phone')
      AND account_disabled_at IS NULL
      AND identifier_verified_at IS NULL
      AND code_used_at IS NULL AND code_revoked_at IS NULL
      AND code_expires_at > statement_timestamp();

CREATE FUNCTION append_password_function(
    target_account_pk integer,
    expected_password_version bigint,
    new_password_hash text
)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, authentication_schema, pg_temp
AS $$
DECLARE
    current_password_version bigint;
BEGIN
    PERFORM 1
    FROM accounts_table
    WHERE account_pk = target_account_pk
      AND account_disabled_at IS NULL
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Account unavailable';
    END IF;

    SELECT coalesce(max(password_version), 0)
    INTO current_password_version
    FROM passwords_table
    WHERE account_pk = target_account_pk;

    IF current_password_version IS DISTINCT FROM expected_password_version THEN
        RAISE EXCEPTION 'Stale password version';
    END IF;

    INSERT INTO passwords_table(account_pk, password_version, password_hash)
    VALUES (target_account_pk, current_password_version + 1, new_password_hash);
 
    UPDATE sessions_table
    SET session_revoked_at = clock_timestamp()
    WHERE account_pk = target_account_pk
      AND session_revoked_at IS NULL;

    RETURN current_password_version + 1;
END;
$$;

CREATE FUNCTION append_username_function(
    target_account_pk integer,
    expected_username_version bigint,
    new_username_hmac bytea
)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, authentication_schema, pg_temp
AS $$
DECLARE
    current_username_version bigint;
BEGIN
    PERFORM 1
    FROM accounts_table
    WHERE account_pk = target_account_pk
      AND account_disabled_at IS NULL
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Account unavailable';
    END IF;

    SELECT coalesce(max(identifier_version), 0)
    INTO current_username_version
    FROM identifiers_table
    WHERE account_pk = target_account_pk AND provider_name = 'username';

    IF current_username_version IS DISTINCT FROM expected_username_version THEN
        RAISE EXCEPTION 'Stale username version';
    END IF;

    UPDATE identifiers_table
    SET identifier_retired_at = clock_timestamp()
    WHERE account_pk = target_account_pk
      AND provider_name = 'username'
      AND identifier_retired_at IS NULL;

    -- A uniqueness failure rolls back retirement as part of the same call.
    INSERT INTO identifiers_table(account_pk, provider_name, identifier_version, identifier_hmac)
        VALUES (target_account_pk, 'username', current_username_version + 1, new_username_hmac);
    RETURN current_username_version + 1;
END;
$$;

CREATE FUNCTION issue_code_function(
    target_account_pk integer,
    target_identifier_pk bigint,
    target_provider text,
    purpose text,
    new_code_id uuid,
    new_code_hmac bytea,
    new_binding_hash bytea
)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, authentication_schema, pg_temp
AS $$
DECLARE
    issued_at timestamptz;
BEGIN
    PERFORM 1
    FROM identifiers_table AS identifier
    JOIN accounts_table AS account USING (account_pk)
    JOIN providers_table AS provider USING (provider_name)
    WHERE account_pk = target_account_pk
      AND identifier_pk = target_identifier_pk
      AND provider_name = target_provider
      AND identifier_version IS NULL
      AND provider_enabled AND provider_code_format IS NOT NULL
      AND account_disabled_at IS NULL
      AND (
          (purpose = 'verification' AND identifier_verified_at IS NULL)
          OR (purpose = 'login' AND provider_login_codes AND identifier_verified_at IS NOT NULL)
      )
    FOR SHARE OF account, provider
    FOR NO KEY UPDATE OF identifier;

    IF NOT FOUND THEN
        RETURN false;
    END IF;

    issued_at := clock_timestamp();
    UPDATE codes_table
    SET code_revoked_at = issued_at
    WHERE identifier_pk = target_identifier_pk
      AND code_used_at IS NULL AND code_revoked_at IS NULL;

    INSERT INTO codes_table (
        identifier_pk, code_purpose, code_id, code_hmac, code_binding_hash, code_created_at, code_expires_at
    ) VALUES (
        target_identifier_pk, purpose, new_code_id, new_code_hmac, new_binding_hash,
        issued_at, issued_at + interval '10 minutes'
    );
    RETURN true;
END;
$$;

CREATE FUNCTION verify_code_function(
    target_account_pk integer,
    target_identifier_pk bigint,
    target_provider text,
    purpose text,
    submitted_code_id uuid,
    submitted_code_hmac bytea,
    submitted_binding_hash bytea
)
RETURNS timestamptz LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, authentication_schema, pg_temp
AS $$
DECLARE
    code_format text;
    code_accepted boolean;
    attempted_at timestamptz;
    violated_constraint text;
BEGIN
    SELECT provider_code_format INTO code_format
    FROM identifiers_table AS identifier
    JOIN accounts_table AS account USING (account_pk)
    JOIN providers_table AS provider USING (provider_name)
    WHERE account_pk = target_account_pk
      AND identifier_pk = target_identifier_pk
      AND provider_name = target_provider
      AND identifier_version IS NULL
      AND provider_enabled AND provider_code_format IS NOT NULL
      AND account_disabled_at IS NULL
      AND (
          (purpose = 'verification' AND identifier_verified_at IS NULL)
          OR (purpose = 'login' AND provider_login_codes AND identifier_verified_at IS NOT NULL)
      )
    FOR SHARE OF account, provider
    FOR NO KEY UPDATE OF identifier;

    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    attempted_at := clock_timestamp();
    UPDATE codes_table
    SET code_attempts = code_attempts + 1,
        code_used_at = CASE
            WHEN code_hmac = submitted_code_hmac
            THEN attempted_at
        END,
        code_revoked_at = CASE
            WHEN code_attempts = 4 AND code_hmac IS DISTINCT FROM submitted_code_hmac
            THEN attempted_at
        END
    WHERE identifier_pk = target_identifier_pk
      AND code_purpose = purpose
      AND code_binding_hash IS NOT DISTINCT FROM submitted_binding_hash
      AND (code_id = submitted_code_id OR (code_format = 'numeric' AND submitted_code_id IS NULL))
      AND code_used_at IS NULL
      AND code_revoked_at IS NULL
      AND code_attempts < 5
      AND code_expires_at > attempted_at
    RETURNING code_used_at IS NOT NULL INTO code_accepted;

    IF code_accepted IS NOT TRUE THEN
        RETURN NULL;
    END IF;

    IF purpose = 'login' THEN
        RETURN attempted_at;
    END IF;

    -- Another account may have already verified this identifier.
    -- Preserve code consumption if the ownership claim fails.
    BEGIN
        UPDATE identifiers_table
        SET identifier_verified_at = attempted_at
        WHERE identifier_pk = target_identifier_pk;
    EXCEPTION
        WHEN unique_violation THEN
            GET STACKED DIAGNOSTICS
                violated_constraint = CONSTRAINT_NAME;

            IF violated_constraint = 'identifier_owner_index' THEN
                RETURN NULL;
            END IF;

            RAISE;
    END;

    RETURN attempted_at;
END;
$$;

REVOKE EXECUTE ON FUNCTION append_password_function(integer,bigint,text),
    append_username_function(integer,bigint,bytea),
    issue_code_function(integer,bigint,text,text,uuid,bytea,bytea),
    verify_code_function(integer,bigint,text,text,uuid,bytea,bytea) FROM PUBLIC;
COMMIT;

-- Example grants for a dedicated, trusted backend role (create it separately).
-- Do not give this role ownership, schema CREATE or direct history writes.
-- GRANT USAGE ON SCHEMA authentication_schema TO auth_app;
-- GRANT SELECT, INSERT, UPDATE, DELETE ON authentication_schema.challenges_table,
--     authentication_schema.limits_table TO auth_app;
-- GRANT SELECT, INSERT (account_id) ON authentication_schema.accounts_table TO auth_app;
-- GRANT SELECT ON authentication_schema.current_password_view, authentication_schema.login_identifiers_view,
--     authentication_schema.active_sessions_view, authentication_schema.providers_table TO auth_app;
-- GRANT SELECT ON authentication_schema.open_verifications_view TO auth_app;
-- GRANT SELECT, DELETE, INSERT (account_pk,provider_name,identifier_value,identifier_hmac)
--     ON authentication_schema.identifiers_view TO auth_app;
-- GRANT INSERT (account_pk,session_token_hash,session_expires_at),
--     SELECT, UPDATE (session_last_used_at,session_revoked_at) ON authentication_schema.sessions_table TO auth_app;
-- GRANT EXECUTE ON FUNCTION authentication_schema.append_password_function(integer,bigint,text),
--     authentication_schema.append_username_function(integer,bigint,bytea),
--     authentication_schema.issue_code_function(integer,bigint,text,text,uuid,bytea,bytea),
--     authentication_schema.verify_code_function(integer,bigint,text,text,uuid,bytea,bytea) TO auth_app;

-- Keep username, email, phone and code keys independent. Hold the login
-- lookup locks until session issuance commits. Only store session token digests.
