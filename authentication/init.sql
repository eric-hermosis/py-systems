BEGIN;
CREATE SCHEMA authentication_schema;
REVOKE ALL ON SCHEMA authentication_schema FROM PUBLIC;
SET LOCAL search_path = authentication_schema, pg_catalog;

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

CREATE TABLE usernames_table (
    username_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, 
    username_version bigint NOT NULL CHECK (username_version > 0),
    username_hmac bytea NOT NULL CHECK (octet_length(username_hmac) = 32),
    username_created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    username_retired_at timestamptz,
    account_pk integer NOT NULL CHECK (account_pk <> 0),
    UNIQUE (account_pk, username_version),
    FOREIGN KEY (account_pk) REFERENCES accounts_table(account_pk) ON DELETE CASCADE
);

CREATE UNIQUE INDEX current_username_per_account_index ON usernames_table(account_pk)
    WHERE username_retired_at IS NULL;

CREATE UNIQUE INDEX current_username_owner_index ON usernames_table(username_hmac)
    WHERE username_retired_at IS NULL;

CREATE VIEW current_usernames_view AS
    SELECT account_pk, username_version, username_hmac
    FROM usernames_table
    WHERE username_retired_at IS NULL;

CREATE TABLE emails_table (
    email_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email_address bytea NOT NULL
        CHECK (octet_length(email_address) > 0),
    email_hmac bytea NOT NULL
        CHECK (octet_length(email_hmac) = 32),
    email_created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    email_verified_at timestamptz,
    account_pk integer NOT NULL CHECK (account_pk <> 0),

    UNIQUE (account_pk, email_pk),
    UNIQUE (account_pk, email_hmac),

    FOREIGN KEY (account_pk)
        REFERENCES accounts_table(account_pk) ON DELETE CASCADE
);

CREATE UNIQUE INDEX verified_email_owner_index
    ON emails_table(email_hmac)
    WHERE email_verified_at IS NOT NULL;

CREATE VIEW verified_emails_view AS
    SELECT account_pk, email_pk, email_hmac
    FROM emails_table
    WHERE email_verified_at IS NOT NULL;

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
    SELECT session.*
    FROM sessions_table AS session
    JOIN accounts_table USING (account_pk)
    WHERE account_disabled_at IS NULL
      AND session_revoked_at IS NULL
      AND session_expires_at > statement_timestamp();
 
CREATE TABLE codes_table (
    code_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code_id uuid NOT NULL UNIQUE, 
    code_hmac bytea NOT NULL CHECK (octet_length(code_hmac) = 32),
    code_attempts integer NOT NULL DEFAULT 0 CHECK (code_attempts BETWEEN 0 AND 5),
    code_created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    code_expires_at timestamptz NOT NULL,
    code_used_at timestamptz,
    code_revoked_at timestamptz,
    account_pk integer NOT NULL,
    email_pk bigint NOT NULL,
    CHECK (code_expires_at > code_created_at),
    CHECK (code_used_at IS NULL OR code_revoked_at IS NULL),
    FOREIGN KEY (account_pk, email_pk)
        REFERENCES emails_table(account_pk, email_pk) ON DELETE CASCADE
);

CREATE INDEX codes_by_email_index ON codes_table(account_pk, email_pk);
CREATE UNIQUE INDEX one_open_code_per_email_index ON codes_table(email_pk)
    WHERE code_used_at IS NULL AND code_revoked_at IS NULL;
 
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

    SELECT coalesce(max(username_version), 0)
    INTO current_username_version
    FROM usernames_table
    WHERE account_pk = target_account_pk;

    IF current_username_version IS DISTINCT FROM expected_username_version THEN
        RAISE EXCEPTION 'Stale username version';
    END IF;

    UPDATE usernames_table
    SET username_retired_at = clock_timestamp()
    WHERE account_pk = target_account_pk
      AND username_retired_at IS NULL;

    -- A uniqueness failure rolls back retirement as part of the same call.
    INSERT INTO usernames_table(account_pk, username_version, username_hmac)
        VALUES (target_account_pk, current_username_version + 1, new_username_hmac);
    RETURN current_username_version + 1;
END;
$$;

CREATE FUNCTION issue_email_code_function(
    target_account_pk integer,
    target_email_pk bigint,
    new_code_id uuid,
    new_code_hmac bytea
)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, authentication_schema, pg_temp
AS $$
DECLARE
    issued_at timestamptz;
BEGIN
    PERFORM 1
    FROM emails_table AS email
    JOIN accounts_table USING (account_pk)
    WHERE account_pk = target_account_pk
      AND email_pk = target_email_pk
      AND email_verified_at IS NULL
      AND account_disabled_at IS NULL
    FOR UPDATE OF email;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Email unavailable';
    END IF;

    issued_at := clock_timestamp();

    UPDATE codes_table
    SET code_revoked_at = issued_at
    WHERE email_pk = target_email_pk
      AND code_used_at IS NULL
      AND code_revoked_at IS NULL;

    INSERT INTO codes_table (
        account_pk, email_pk, code_id, code_hmac, code_created_at, code_expires_at
    ) VALUES (
        target_account_pk, target_email_pk, new_code_id, new_code_hmac,
        issued_at, issued_at + interval '10 minutes'
    );
END;
$$;

CREATE FUNCTION verify_email_code_function(
    submitted_code_id uuid,
    submitted_code_hmac bytea
)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, authentication_schema, pg_temp
AS $$
DECLARE
    target_email_pk bigint;
    code_accepted boolean;
    attempted_at timestamptz;
    violated_constraint text;
BEGIN
    SELECT email_pk INTO target_email_pk
    FROM emails_table AS email
    JOIN accounts_table USING (account_pk)
    JOIN codes_table USING (account_pk, email_pk)
    WHERE code_id = submitted_code_id
      AND email_verified_at IS NULL
      AND account_disabled_at IS NULL
    FOR UPDATE OF email;

    IF NOT FOUND THEN
        RETURN false;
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
    WHERE code_id = submitted_code_id
      AND email_pk = target_email_pk
      AND code_used_at IS NULL
      AND code_revoked_at IS NULL
      AND code_attempts < 5
      AND code_expires_at > attempted_at
    RETURNING code_used_at IS NOT NULL INTO code_accepted;

    IF code_accepted IS NOT TRUE THEN
        RETURN false;
    END IF;

    -- Another account may have already verified this address.
    -- Preserve code consumption if the ownership claim fails.
    BEGIN
        UPDATE emails_table
        SET email_verified_at = attempted_at
        WHERE email_pk = target_email_pk;
    EXCEPTION
        WHEN unique_violation THEN
            GET STACKED DIAGNOSTICS
                violated_constraint = CONSTRAINT_NAME;

            IF violated_constraint = 'verified_email_owner_index' THEN
                RETURN false;
            END IF;

            RAISE;
    END;

    RETURN true;
END;
$$;

REVOKE EXECUTE ON FUNCTION append_password_function(integer,bigint,text),
    append_username_function(integer,bigint,bytea),
    issue_email_code_function(integer,bigint,uuid,bytea),
    verify_email_code_function(uuid,bytea) FROM PUBLIC;
COMMIT;

-- Example grants for a dedicated, trusted backend role (create it separately).
-- Do not give this role ownership, schema CREATE or direct history writes.
-- GRANT USAGE ON SCHEMA authentication_schema TO auth_app;
-- GRANT SELECT, INSERT (account_id) ON authentication_schema.accounts_table TO auth_app;
-- GRANT SELECT ON authentication_schema.current_password_view, authentication_schema.current_usernames_view,
--     authentication_schema.verified_emails_view, authentication_schema.active_sessions_view TO auth_app;
-- GRANT SELECT, INSERT (account_pk,email_address,email_hmac) ON authentication_schema.emails_table TO auth_app; 
-- GRANT INSERT (account_pk,session_token_hash,session_expires_at),
--     SELECT, UPDATE (session_last_used_at,session_revoked_at) ON authentication_schema.sessions_table TO auth_app;
-- GRANT EXECUTE ON FUNCTION authentication_schema.append_password_function(integer,bigint,text),
--     authentication_schema.append_username_function(integer,bigint,bytea),
--     authentication_schema.issue_email_code_function(integer,bigint,uuid,bytea),
--     authentication_schema.verify_email_code_function(uuid,bytea) TO auth_app;
--
-- Application contract
-- * Use separate secrets for username, email and code HMACs. Encode HMACs
--   as raw bytes. Only FastAPI knows how to interpret email_address.
-- * For login, resolve current_usernames_view or verified_emails_view, check account
--   status and verify ONLY current_password_view.password_hash in FastAPI.
--   Recheck the identifier, account status and authenticated version when
--   issuing a session. Use INSERT ... SELECT with those predicates and
--   require one inserted row. Store only SHA-256 of a random 32-byte token.
-- * For each request use active_sessions_view by token hash, enforce idle expiry,
--   update last use and scope logout by authenticated account and session_id.
-- * Disabling an account blocks access. Revoke sessions on disable if they
--   should stay revoked after reactivation. Deleting an account cascades
--   its records. There is no automatic pruning of credential versions.
