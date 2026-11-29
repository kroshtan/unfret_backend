"""Migrations 49 and 51: the B2B service's tables in its own schema, its role reaching them and nothing else."""

import asyncpg

ROLE = "unfret_b2b_access"
B2B_TABLES = {
    "api_keys",
    "wallets",
    "scan_cursor",
    "fiat_checkouts",
    "fiat_payments",
    "vat_quotes",
    "crypto_sales",
    "x402_audit_cursor",
    "x402_audit_flags",
    "oauth_clients",
    "oauth_codes",
    "oauth_grants",
    "oauth_spent_refresh",
}
ADDS_ONLY = {"usage_events", "usage_counters"}


async def test_the_role_can_not_log_in_and_has_its_schema(pool: asyncpg.Pool) -> None:
    assert not await pool.fetchval("SELECT rolcanlogin FROM pg_roles WHERE rolname = $1", ROLE)
    assert await pool.fetchval("SELECT has_schema_privilege($1, 'b2b', 'CREATE')", ROLE)
    assert await pool.fetchval("SELECT has_schema_privilege($1, 'b2b', 'USAGE')", ROLE)
    assert not await pool.fetchval("SELECT has_schema_privilege($1, 'public', 'CREATE')", ROLE)


async def test_the_b2b_tables_live_in_their_schema_owned_by_the_role(pool: asyncpg.Pool) -> None:
    rows = await pool.fetch("SELECT tablename, tableowner FROM pg_tables WHERE schemaname = 'b2b'")
    moved = {r["tablename"]: r["tableowner"] for r in rows}
    assert set(moved) >= B2B_TABLES
    assert set(moved.values()) == {ROLE}
    public = {r["tablename"] for r in await pool.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    assert not public & B2B_TABLES
    # The engine reads only the legacy pass view, which followed api_keys.
    assert await pool.fetchval("SELECT COUNT(*) FROM b2b.legacy_pass_hashes") == 0


async def test_the_role_reaches_the_b2b_tables_only(pool: asyncpg.Pool) -> None:
    for table in B2B_TABLES:
        assert await pool.fetchval("SELECT has_table_privilege($1, $2, 'UPDATE')", ROLE, f"b2b.{table}"), table
    tables = {r["tablename"] for r in await pool.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    for table in tables:
        readable = await pool.fetchval("SELECT has_table_privilege($1, $2, 'SELECT')", ROLE, f"public.{table}")
        writable = await pool.fetchval("SELECT has_table_privilege($1, $2, 'UPDATE')", ROLE, f"public.{table}")
        if table == "usage_counters":
            assert readable and writable, table
        elif table == "usage_events":
            assert not readable and await pool.fetchval(
                "SELECT has_table_privilege($1, 'public.usage_events', 'INSERT')", ROLE
            )
        else:
            assert not readable and not writable, table


async def test_a_login_member_works_on_a_b2b_table(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(f"SET LOCAL ROLE {ROLE}")
        assert await conn.fetchval("SELECT COUNT(*) FROM b2b.api_keys") >= 0
        try:
            await conn.fetchval("SELECT COUNT(*) FROM reports")
        except asyncpg.InsufficientPrivilegeError:
            pass
        else:
            raise AssertionError("the B2B role read an engine table")
