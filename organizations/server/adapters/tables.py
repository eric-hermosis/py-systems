from sqlalchemy import (
    BigInteger, CheckConstraint, Column, ForeignKey, Identity, Index, Integer,
    MetaData, Table, Text, func, text,
)
from sqlalchemy.dialects.postgresql import BYTEA, TIMESTAMP, UUID

from organizations.server.settings import SCHEMA

schema_functions = getattr(func, SCHEMA)
metadata = MetaData(schema=SCHEMA)

organizations = Table(
    "organizations_table", metadata,
    Column("organization_pk", Integer, Identity(always=True), primary_key=True),
    Column("organization_id", UUID(as_uuid=True), nullable=False, unique=True, server_default=func.gen_random_uuid()),
    Column("organization_name", Text, CheckConstraint("length(btrim(organization_name)) BETWEEN 1 AND 80"), nullable=False),
    Column("organization_created_at", TIMESTAMP(timezone=True), nullable=False, server_default=func.statement_timestamp()),
)

members = Table(
    "members_table", metadata,
    Column("member_pk", BigInteger, Identity(always=True), primary_key=True),
    Column("member_id", UUID(as_uuid=True), nullable=False, unique=True, server_default=func.gen_random_uuid()),
    Column("organization_pk", Integer, ForeignKey(organizations.columns.organization_pk, ondelete="CASCADE"), nullable=False),
    Column("account_id", UUID(as_uuid=True), nullable=False),
    Column("member_name", Text, CheckConstraint("length(btrim(member_name)) BETWEEN 1 AND 80"), nullable=False),
    Column("member_email", Text, nullable=False),
    Column("member_role", Text, nullable=False),
    Column("member_status", Text, CheckConstraint("member_status IN ('active', 'suspended', 'removed')"),
           nullable=False, server_default=text("'active'")),
    Column("member_joined_at", TIMESTAMP(timezone=True), nullable=False, server_default=func.statement_timestamp()),
    CheckConstraint("member_role <> 'Owner' OR member_status = 'active'"),
)
Index("one_owner_index", members.columns.organization_pk, unique=True,
      postgresql_where=members.columns.member_role == "Owner")
Index("members_by_account_index", members.columns.account_id, members.columns.organization_pk,
      unique=True, postgresql_where=members.columns.member_status != "removed")
Index("members_by_email_index", members.columns.organization_pk, members.columns.member_email,
      unique=True, postgresql_where=members.columns.member_status != "removed")

invitations = Table(
    "invitations_table", metadata,
    Column("invitation_pk", BigInteger, Identity(always=True), primary_key=True),
    Column("invitation_id", UUID(as_uuid=True), nullable=False, unique=True, server_default=func.gen_random_uuid()),
    Column("organization_pk", Integer, ForeignKey(organizations.columns.organization_pk, ondelete="CASCADE"), nullable=False),
    Column("invitation_name", Text, nullable=False),
    Column("invitation_email", Text, nullable=False),
    Column("invitation_role", Text, CheckConstraint("invitation_role <> 'Owner'"), nullable=False),
    Column("invitation_hash", BYTEA, CheckConstraint("octet_length(invitation_hash) = 32"), nullable=False, unique=True),
    Column("invitation_created_at", TIMESTAMP(timezone=True), nullable=False, server_default=func.statement_timestamp()),
    Column("invitation_expires_at", TIMESTAMP(timezone=True), nullable=False),
    Column("invitation_accepted_at", TIMESTAMP(timezone=True)),
    Column("invitation_revoked_at", TIMESTAMP(timezone=True)),
    CheckConstraint("invitation_expires_at > invitation_created_at"),
    CheckConstraint("invitation_accepted_at IS NULL OR invitation_revoked_at IS NULL"),
)
Index("invitations_by_organization_index", invitations.columns.organization_pk)

entries = Table(
    "entries_table", metadata,
    Column("entry_pk", BigInteger, Identity(always=True), primary_key=True),
    Column("organization_pk", Integer, ForeignKey(organizations.columns.organization_pk, ondelete="CASCADE"), nullable=False),
    Column("actor_id", UUID(as_uuid=True), nullable=False),
    Column("actor_name", Text, nullable=False),
    Column("entry_action", Text, nullable=False),
    Column("entry_subject", Text, nullable=False),
    Column("entry_created_at", TIMESTAMP(timezone=True), nullable=False, server_default=func.clock_timestamp()),
)
Index("entries_by_organization_index", entries.columns.organization_pk, entries.columns.entry_pk)
