from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, ForeignKey, Identity, Index, MetaData, Table, Text, func,
)
from sqlalchemy.dialects.postgresql import BYTEA, TIMESTAMP, UUID

from authorization.server.settings import SCHEMA

metadata = MetaData(schema=SCHEMA)
schema_functions = getattr(func, SCHEMA)

grants = Table(
    "grants_table",
    metadata,
    Column("grant_pk", BigInteger, Identity(always=True), primary_key=True),
    Column("grant_id", UUID(as_uuid=True), nullable=False, unique=True),
    Column("account_id", UUID(as_uuid=True), nullable=False),
    Column("organization_id", UUID(as_uuid=True), nullable=False),
    Column("member_id", UUID(as_uuid=True), nullable=False),
    Column("context_id", UUID(as_uuid=True), nullable=False),
    Column("client_id", Text, nullable=False),
    Column("grant_redirect_uri", Text, nullable=False),
    Column("grant_scope", Text, nullable=False),
    Column("grant_refreshable", Boolean, nullable=False),
    Column("grant_created_at", TIMESTAMP(timezone=True), nullable=False, server_default=func.statement_timestamp()),
    Column("grant_expires_at", TIMESTAMP(timezone=True), nullable=False),
    Column("grant_revoked_at", TIMESTAMP(timezone=True)),
    Column("code_hash", BYTEA, nullable=False, unique=True),
    Column("code_challenge", Text, nullable=False),
    Column("code_expires_at", TIMESTAMP(timezone=True), nullable=False),
    Column("code_used_at", TIMESTAMP(timezone=True)),
    CheckConstraint("grant_scope <> ''"),
    CheckConstraint("octet_length(code_hash) = 32"),
    CheckConstraint("code_challenge ~ '^[A-Za-z0-9_-]{43}$'"),
    CheckConstraint("grant_created_at < code_expires_at AND code_expires_at <= grant_expires_at"),
    CheckConstraint("code_used_at IS NULL OR code_used_at < code_expires_at"),
)
Index("grants_expiration_index", grants.columns.grant_expires_at)

refresh_tokens = Table(
    "refresh_tokens_table",
    metadata,
    Column("refresh_token_hash", BYTEA, primary_key=True),
    Column("grant_pk", BigInteger, ForeignKey(grants.columns.grant_pk, ondelete="CASCADE"), nullable=False),
    Column("refresh_token_used_at", TIMESTAMP(timezone=True)),
    CheckConstraint("octet_length(refresh_token_hash) = 32"),
)
Index("refresh_tokens_by_grant_index", refresh_tokens.columns.grant_pk)
Index(
    "active_refresh_tokens_index", refresh_tokens.columns.grant_pk, unique=True,
    postgresql_where=refresh_tokens.columns.refresh_token_used_at.is_(None),
)
