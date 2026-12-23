from os import getenv

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    and_,
    column,
    func,
    table,
    text,
)
from sqlalchemy.dialects.postgresql import BYTEA, TIMESTAMP, UUID

SCHEMA = getenv("AUTHENTICATION_SCHEMA", "authentication_schema")
schema_functions = getattr(func, SCHEMA)
metadata = MetaData(schema=SCHEMA)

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
    Column("account_pk", Integer, ForeignKey(accounts.c.account_pk, ondelete="CASCADE"), nullable=False),
    UniqueConstraint("account_pk", "password_version"),
)

usernames = Table(
    "usernames_table",
    metadata,
    Column("username_pk", BigInteger, Identity(always=True), primary_key=True), 
    Column("username_version", BigInteger, CheckConstraint("username_version > 0"), nullable=False),
    Column("username_hmac", BYTEA, CheckConstraint("octet_length(username_hmac) = 32"), nullable=False),
    Column(
        "username_created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    Column("username_retired_at", TIMESTAMP(timezone=True)),
    Column("account_pk", Integer, ForeignKey(accounts.c.account_pk, ondelete="CASCADE"), nullable=False),
    CheckConstraint("account_pk <> 0"),
    UniqueConstraint("account_pk", "username_version"),
)
 
Index(
    "current_username_per_account_index",
    usernames.c.account_pk,
    unique=True,
    postgresql_where=usernames.c.username_retired_at.is_(None),
)
Index(
    "current_username_owner_index",
    usernames.c.username_hmac,
    unique=True,
    postgresql_where=usernames.c.username_retired_at.is_(None),
)

emails = Table(
    "emails_table",
    metadata,
    Column("email_pk", BigInteger, Identity(always=True), primary_key=True), 
    Column("email_address", BYTEA, CheckConstraint("octet_length(email_address) > 0"), nullable=False),
    Column("email_hmac", BYTEA, CheckConstraint("octet_length(email_hmac) = 32"), nullable=False),
    Column(
        "email_created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
    ),
    Column("email_verified_at", TIMESTAMP(timezone=True)),
    Column("account_pk", Integer, ForeignKey(accounts.c.account_pk, ondelete="CASCADE"), nullable=False),
    CheckConstraint("account_pk <> 0"),
    UniqueConstraint("account_pk", "email_pk"),
    UniqueConstraint("account_pk", "email_hmac"),
)

Index(
    "verified_email_owner_index",
    emails.c.email_hmac,
    unique=True,
    postgresql_where=emails.c.email_verified_at.is_not(None),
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
    Column("account_pk", Integer, ForeignKey(accounts.c.account_pk, ondelete="CASCADE"), nullable=False),
    CheckConstraint("account_pk <> 0"),
    CheckConstraint("session_expires_at > session_created_at"),
)

Index("sessions_by_account_index", sessions.c.account_pk)
Index("sessions_expiration_index", sessions.c.session_expires_at)

codes = Table(
    "codes_table",
    metadata,
    Column("code_pk", BigInteger, Identity(always=True), primary_key=True), 
    Column("code_id", UUID(as_uuid=True), nullable=False, unique=True),
    Column("account_pk", Integer, nullable=False),
    Column("email_pk", BigInteger, nullable=False),
    Column("code_hmac", BYTEA, CheckConstraint("octet_length(code_hmac) = 32"), nullable=False),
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
    ForeignKeyConstraint(
        ["account_pk", "email_pk"],
        [emails.c.account_pk, emails.c.email_pk],
        ondelete="CASCADE",
    ),
)

Index("codes_by_email_index", codes.c.account_pk, codes.c.email_pk)
Index(
    "one_open_code_per_email_index",
    codes.c.email_pk,
    unique=True,
    postgresql_where=and_(codes.c.code_used_at.is_(None), codes.c.code_revoked_at.is_(None)),
)
 
current_password_view = table(
    "current_password_view",
    column("account_pk", passwords.c.account_pk.type),
    column("password_version", passwords.c.password_version.type),
    column("password_hash", passwords.c.password_hash.type),
    schema=SCHEMA,
)

current_usernames_view = table(
    "current_usernames_view",
    column("account_pk", usernames.c.account_pk.type),
    column("username_version", usernames.c.username_version.type),
    column("username_hmac", usernames.c.username_hmac.type),
    schema=SCHEMA,
)

verified_emails_view = table(
    "verified_emails_view",
    column("account_pk", emails.c.account_pk.type),
    column("email_pk", emails.c.email_pk.type),
    column("email_hmac", emails.c.email_hmac.type),
    schema=SCHEMA,
)

active_sessions_view = table(
    "active_sessions_view",
    *(column(field.name, field.type) for field in sessions.c),
    schema=SCHEMA,
)
