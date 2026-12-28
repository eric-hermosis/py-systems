BEGIN;
CREATE SCHEMA organizations_schema;
REVOKE ALL ON SCHEMA organizations_schema FROM PUBLIC;
SET LOCAL search_path = organizations_schema, pg_catalog;

CREATE TABLE organizations_table (
    organization_pk integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    organization_name text NOT NULL CHECK (length(btrim(organization_name)) BETWEEN 1 AND 80),
    organization_created_at timestamptz NOT NULL DEFAULT statement_timestamp()
);

CREATE TABLE members_table (
    member_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    member_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    organization_pk integer NOT NULL REFERENCES organizations_table(organization_pk) ON DELETE CASCADE,
    account_id uuid NOT NULL,
    member_name text NOT NULL CHECK (length(btrim(member_name)) BETWEEN 1 AND 80),
    member_email text NOT NULL,
    member_role text NOT NULL,
    member_status text NOT NULL DEFAULT 'active' CHECK (member_status IN ('active', 'suspended', 'removed')),
    member_joined_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    CHECK (member_role <> 'Owner' OR member_status = 'active')
);
CREATE UNIQUE INDEX one_owner_index ON members_table(organization_pk) WHERE member_role = 'Owner';
CREATE UNIQUE INDEX members_by_account_index
    ON members_table(account_id, organization_pk) WHERE member_status <> 'removed';
CREATE UNIQUE INDEX members_by_email_index
    ON members_table(organization_pk, member_email) WHERE member_status <> 'removed';

CREATE TABLE invitations_table (
    invitation_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invitation_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    organization_pk integer NOT NULL REFERENCES organizations_table(organization_pk) ON DELETE CASCADE,
    invitation_name text NOT NULL,
    invitation_email text NOT NULL,
    invitation_role text NOT NULL CHECK (invitation_role <> 'Owner'),
    invitation_hash bytea NOT NULL UNIQUE CHECK (octet_length(invitation_hash) = 32),
    invitation_created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    invitation_expires_at timestamptz NOT NULL,
    invitation_accepted_at timestamptz,
    invitation_revoked_at timestamptz,
    CHECK (invitation_expires_at > invitation_created_at),
    CHECK (invitation_accepted_at IS NULL OR invitation_revoked_at IS NULL)
);
CREATE INDEX invitations_by_organization_index ON invitations_table(organization_pk);

CREATE TABLE entries_table (
    entry_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_pk integer NOT NULL REFERENCES organizations_table(organization_pk) ON DELETE CASCADE,
    actor_id uuid NOT NULL,
    actor_name text NOT NULL,
    entry_action text NOT NULL,
    entry_subject text NOT NULL,
    entry_created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX entries_by_organization_index ON entries_table(organization_pk, entry_pk);
COMMIT;
