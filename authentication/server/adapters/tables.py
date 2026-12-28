from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    and_,
    or_,
    column,
    func,
    table,
    text,
)
from sqlalchemy.dialects.postgresql import BYTEA, TIMESTAMP, UUID

from server.settings import SCHEMA

schema_functions = getattr(func, SCHEMA)
metadata = MetaData(schema=SCHEMA)

challenges = Table(
    "challenges_table",
    metadata,
    Column("context_hash", BYTEA, CheckConstraint("octet_length(context_hash) = 32"), primary_key=True),
    Column("challenge", BYTEA, CheckConstraint("octet_length(challenge) = 32"), nullable=False),
    Column("expires_at", TIMESTAMP(timezone=True), nullable=False),
)
Index("challenges_expiration_index", challenges.columns.expires_at)

limits = Table(
    "limits_table",
    metadata,
    Column("subject_hmac", BYTEA, CheckConstraint("octet_length(subject_hmac) = 32"), primary_key=True),
    Column("attempts", Integer, CheckConstraint("attempts > 0"), nullable=False),
    Column("expires_at", TIMESTAMP(timezone=True), nullable=False),
)
Index("limits_expiration_index", limits.columns.expires_at)

accounts = Table(
    "accounts_table",
    metadata,
    Column("account_pk", Integer, Identity(always=True), primary_key=True),
    Column(
        "account_id",
        UUID(as_uuid=True),
        nullable=False,
        unique=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "account_created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    Column("account_disabled_at", TIMESTAMP(timezone=True)),
    CheckConstraint("account_pk <> 0 OR account_disabled_at IS NOT NULL"),
)

passwords = Table(
    "passwords_table",
    metadata,
    Column("password_pk", BigInteger, Identity(always=True), primary_key=True),
    Column("password_version", BigInteger, CheckConstraint("password_version > 0"), nullable=False),
    Column("password_hash", Text, CheckConstraint("password_hash <> ''"), nullable=False),
    Column(
        "password_created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    Column("account_pk", Integer, ForeignKey(accounts.columns.account_pk, ondelete="CASCADE"), nullable=False),
    UniqueConstraint("account_pk", "password_version"),
)

providers = Table(
    "providers_table",
    metadata,
    Column("provider_name", Text, primary_key=True),
    Column("provider_enabled", Boolean, nullable=False, server_default=text("true")),
    Column("provider_code_format", Text),
    Column("provider_login_codes", Boolean, nullable=False, server_default=text("false")),
    CheckConstraint("btrim(provider_name) <> ''"),
    CheckConstraint("provider_code_format IN ('token', 'numeric')"),
    CheckConstraint("NOT provider_login_codes OR provider_code_format IS NOT NULL"),
)

identifiers = Table(
    "identifiers_table",
    metadata,
    Column("identifier_pk", BigInteger, Identity(always=True), primary_key=True),
    Column("account_pk", Integer, ForeignKey(accounts.columns.account_pk, ondelete="CASCADE"), nullable=False),
    Column("provider_name", Text, ForeignKey(providers.columns.provider_name), nullable=False),
    Column("identifier_hmac", BYTEA, nullable=False),
    Column("identifier_value", BYTEA),
    Column("identifier_created_at", TIMESTAMP(timezone=True), nullable=False, server_default=func.clock_timestamp()),
    Column("identifier_verified_at", TIMESTAMP(timezone=True)),
    Column("identifier_version", BigInteger),
    Column("identifier_retired_at", TIMESTAMP(timezone=True)),
    CheckConstraint("account_pk <> 0"),
    CheckConstraint("octet_length(identifier_hmac) = 32"),
    CheckConstraint(
        "(provider_name = 'username' AND identifier_value IS NULL "
        "AND identifier_verified_at IS NULL AND identifier_version IS NOT NULL AND identifier_version > 0) "
        "OR (provider_name <> 'username' AND identifier_value IS NOT NULL "
        "AND octet_length(identifier_value) > 0 AND identifier_version IS NULL AND identifier_retired_at IS NULL)",
        name="identifier_shape",
    ),
)

Index(
    "username_version_index", identifiers.columns.account_pk, identifiers.columns.identifier_version,
    unique=True, postgresql_where=identifiers.columns.identifier_version.is_not(None),
)
Index(
    "identifiers_current_username_per_account_index", identifiers.columns.account_pk, unique=True,
    postgresql_where=and_(identifiers.columns.identifier_version.is_not(None), identifiers.columns.identifier_retired_at.is_(None)),
)
Index(
    "distinct_identifier_per_account_index",
    identifiers.columns.account_pk, identifiers.columns.provider_name, identifiers.columns.identifier_hmac,
    unique=True, postgresql_where=identifiers.columns.identifier_version.is_(None),
)
Index(
    "identifier_owner_index", identifiers.columns.provider_name, identifiers.columns.identifier_hmac, unique=True,
    postgresql_where=and_(
        identifiers.columns.identifier_retired_at.is_(None),
        or_(identifiers.columns.identifier_version.is_not(None), identifiers.columns.identifier_verified_at.is_not(None)),
    ),
)

sessions = Table(
    "sessions_table",
    metadata,
    Column("session_pk", BigInteger, Identity(always=True), primary_key=True),
    Column(
        "session_id",
        UUID(as_uuid=True),
        nullable=False,
        unique=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "session_token_hash",
        BYTEA,
        CheckConstraint("octet_length(session_token_hash) = 32"),
        nullable=False,
        unique=True,
    ),
    Column(
        "session_created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.statement_timestamp(),
    ),
    Column(
        "session_last_used_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.statement_timestamp(),
    ),
    Column("session_expires_at", TIMESTAMP(timezone=True), nullable=False),
    Column("session_revoked_at", TIMESTAMP(timezone=True)),
    Column("account_pk", Integer, ForeignKey(accounts.columns.account_pk, ondelete="CASCADE"), nullable=False),
    CheckConstraint("account_pk <> 0"),
    CheckConstraint("session_expires_at > session_created_at"),
)

Index("sessions_by_account_index", sessions.columns.account_pk)
Index("sessions_expiration_index", sessions.columns.session_expires_at)

codes = Table(
    "codes_table",
    metadata,
    Column("code_pk", BigInteger, Identity(always=True), primary_key=True), 
    Column("code_id", UUID(as_uuid=True), nullable=False, unique=True),
    Column("identifier_pk", BigInteger, ForeignKey(identifiers.columns.identifier_pk, ondelete="CASCADE"), nullable=False),
    Column("code_purpose", Text, CheckConstraint("code_purpose IN ('verification', 'login')"), nullable=False),
    Column("code_hmac", BYTEA, CheckConstraint("octet_length(code_hmac) = 32"), nullable=False),
    Column("code_binding_hash", BYTEA, CheckConstraint("octet_length(code_binding_hash) = 32")),
    CheckConstraint("code_binding_hash IS NULL OR code_purpose = 'verification'"),
    Column(
        "code_attempts",
        Integer,
        CheckConstraint("code_attempts BETWEEN 0 AND 5"),
        nullable=False,
        server_default=text("0"),
    ),
    Column(
        "code_created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.statement_timestamp(),
    ),
    Column("code_expires_at", TIMESTAMP(timezone=True), nullable=False),
    Column("code_used_at", TIMESTAMP(timezone=True)),
    Column("code_revoked_at", TIMESTAMP(timezone=True)),
    CheckConstraint("code_expires_at > code_created_at"),
    CheckConstraint("code_used_at IS NULL OR code_revoked_at IS NULL"),
)

Index("codes_by_identifier_index", codes.columns.identifier_pk)
Index(
    "one_open_code_per_identifier_index",
    codes.columns.identifier_pk,
    unique=True,
    postgresql_where=and_(codes.columns.code_used_at.is_(None), codes.columns.code_revoked_at.is_(None)),
)
Index(
    "code_binding_index",
    codes.columns.code_binding_hash,
    unique=True,
    postgresql_where=codes.columns.code_binding_hash.is_not(None),
)

open_verifications_view = table(
    "open_verifications_view",
    column("account_id", accounts.columns.account_id.type),
    column("account_pk", accounts.columns.account_pk.type),
    column("identifier_pk", identifiers.columns.identifier_pk.type),
    column("provider_name", providers.columns.provider_name.type),
    column("code_binding_hash", codes.columns.code_binding_hash.type),
    schema=SCHEMA,
)

current_password_view = table(
    "current_password_view",
    column("account_pk", passwords.columns.account_pk.type),
    column("password_version", passwords.columns.password_version.type),
    column("password_hash", passwords.columns.password_hash.type),
    schema=SCHEMA,
)

identifiers_view = table(
    "identifiers_view",
    column("identifier_pk", identifiers.columns.identifier_pk.type),
    column("account_pk", identifiers.columns.account_pk.type),
    column("provider_name", providers.columns.provider_name.type),
    column("identifier_value", identifiers.columns.identifier_value.type),
    column("identifier_hmac", identifiers.columns.identifier_hmac.type),
    column("identifier_created_at", identifiers.columns.identifier_created_at.type),
    column("identifier_verified_at", identifiers.columns.identifier_verified_at.type),
    schema=SCHEMA,
)

login_identifiers_view = table(
    "login_identifiers_view",
    column("account_pk", accounts.columns.account_pk.type),
    column("account_id", accounts.columns.account_id.type),
    column("account_disabled_at", accounts.columns.account_disabled_at.type),
    column("identifier_pk", identifiers.columns.identifier_pk.type),
    column("provider_name", providers.columns.provider_name.type),
    column("provider_enabled", providers.columns.provider_enabled.type),
    column("identifier_hmac", identifiers.columns.identifier_hmac.type),
    column("identifier_version", identifiers.columns.identifier_version.type),
    schema=SCHEMA,
)

active_sessions_view = table(
    "active_sessions_view",
    *(column(field.name, field.type) for field in sessions.c),
    column("account_id", accounts.columns.account_id.type),
    schema=SCHEMA,
)
