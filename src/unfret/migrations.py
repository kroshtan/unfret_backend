"""
Versioned database migrations, applied in order at startup.

Each migration runs once, in its own transaction, recorded in ``schema_migrations``. A Postgres advisory lock makes
concurrent starts (several workers, a rolling deploy) apply them one at a time. Migration 1 reproduces the schema
that earlier versions created ad hoc, idempotently, so an existing database simply adopts version 1.

To change the schema, append a migration; never edit one that has shipped.
"""

import asyncpg
import structlog

logger = structlog.get_logger("unfret")

_LOCK_ID = 0x7E21DE  # advisory lock key for migrations

MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "accounts and analyze log",
        """
        CREATE TABLE IF NOT EXISTS accounts (
            id                      SERIAL PRIMARY KEY,
            username                TEXT UNIQUE NOT NULL CHECK (username = LOWER(username)),
            hashed_password         TEXT NOT NULL,
            contact_email           TEXT UNIQUE NOT NULL,
            subscription_status     TEXT NOT NULL DEFAULT 'free',
            paddle_subscription_id  TEXT,
            created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        ALTER TABLE accounts ADD COLUMN IF NOT EXISTS paddle_subscription_id TEXT;
        CREATE TABLE IF NOT EXISTS analyze_log (
            id          SERIAL PRIMARY KEY,
            username    TEXT NOT NULL REFERENCES accounts(username) ON DELETE CASCADE,
            url         TEXT NOT NULL,
            score       INTEGER NOT NULL,
            explanation TEXT NOT NULL,
            analyzed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS analyze_log_username_analyzed_at_idx ON analyze_log (username, analyzed_at);
        """,
    ),
    (
        2,
        "store-level fact cache",
        """
        -- Facts about shops and images (RDAP, CT, VIES, reverse image by hash). Keyed by fact, never by caller.
        CREATE TABLE fact_cache (
            kind        TEXT NOT NULL,
            key         TEXT NOT NULL,
            value       JSONB,
            expires_at  TIMESTAMPTZ NOT NULL,
            PRIMARY KEY (kind, key)
        );
        CREATE INDEX fact_cache_expires_at_idx ON fact_cache (expires_at);
        """,
    ),
    (
        3,
        "usage counters",
        """
        -- Operational counters per period, e.g. TinEye searches per month for the spending cap.
        CREATE TABLE usage_counters (
            name    TEXT NOT NULL,
            period  TEXT NOT NULL,
            count   INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (name, period)
        );
        """,
    ),
    (
        4,
        "wallet credits replace accounts",
        """
        -- Phase 4: no accounts, emails or analysis log any more. The only user state is a wallet's balance.
        DROP TABLE IF EXISTS analyze_log;
        DROP TABLE IF EXISTS accounts;
        CREATE TABLE wallets (
            pubkey            TEXT PRIMARY KEY,
            balance_lamports  BIGINT NOT NULL CHECK (balance_lamports >= 0)
        );
        -- Operational: the newest hot-wallet transaction the credits scanner has processed.
        CREATE TABLE scan_cursor (
            name        TEXT PRIMARY KEY,
            signature   TEXT NOT NULL,
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
    ),
    (
        5,
        "dollar balances and a trial flag",
        """
        -- Prices and balances move from lamports to micro-dollars (1 USD = 1,000,000). Existing balances keep their
        -- number of checks: a check cost 1,500,000 lamports and costs 150,000 micro-dollars now, so divide by 10.
        ALTER TABLE wallets RENAME COLUMN balance_lamports TO balance_usd_micros;
        UPDATE wallets SET balance_usd_micros = balance_usd_micros / 10;
        -- The trial is recorded explicitly: a row no longer means "trial spent", so a purchase (or a 1-lamport
        -- transfer naming someone) can't use up another wallet's trial.
        ALTER TABLE wallets ADD COLUMN trial_granted BOOLEAN NOT NULL DEFAULT FALSE;
        UPDATE wallets SET trial_granted = TRUE;
        """,
    ),
    (
        6,
        "price observations",
        """
        -- Anonymous price observations (unfret.price_store): a hashed product key, the day and the prices only.
        -- No URL, caller or time of day; one row per product per day; rows older than 90 days are deleted.
        CREATE TABLE price_observations (
            product_key  BYTEA NOT NULL CHECK (octet_length(product_key) = 32),
            day          DATE NOT NULL,
            price        NUMERIC(14, 2) NOT NULL CHECK (price >= 0),
            currency     TEXT NOT NULL CHECK (length(currency) <= 3),
            was_price    NUMERIC(14, 2) CHECK (was_price >= 0),
            PRIMARY KEY (product_key, day)
        );
        CREATE INDEX price_observations_day_idx ON price_observations (day);
        """,
    ),
    (
        7,
        "shop fingerprints",
        """
        -- Web shops seen by analyses (unfret.shop_store): facts about the shop only, days not times; no URL,
        -- caller, score or verdict. Deleted 400 days after last seen.
        CREATE TABLE shops (
            domain      TEXT PRIMARY KEY CHECK (domain = LOWER(domain) AND length(domain) <= 253),
            first_seen  DATE NOT NULL,
            last_seen   DATE NOT NULL,
            platform    TEXT NOT NULL CHECK (length(platform) <= 20),
            apps        TEXT[] NOT NULL DEFAULT '{}',
            skeleton    BIGINT,
            registered  DATE,
            registrar   TEXT CHECK (length(registrar) <= 200),
            first_cert  DATE
        );
        CREATE INDEX shops_last_seen_idx ON shops (last_seen);
        -- Account identifiers per shop. Contacts are personal data: only a keyed hash (64 hex characters) may be
        -- stored, enforced here; they are deleted 180 days after last seen.
        CREATE TABLE shop_links (
            kind        TEXT NOT NULL CHECK (length(kind) <= 20),
            value       TEXT NOT NULL CHECK (length(value) <= 120),
            domain      TEXT NOT NULL REFERENCES shops (domain) ON DELETE CASCADE,
            first_seen  DATE NOT NULL,
            last_seen   DATE NOT NULL,
            PRIMARY KEY (kind, value, domain),
            CHECK (kind NOT IN ('email', 'phone') OR value ~ '^[0-9a-f]{64}$')
        );
        CREATE INDEX shop_links_domain_idx ON shop_links (domain);
        CREATE INDEX shop_links_last_seen_idx ON shop_links (last_seen);
        """,
    ),
    (
        8,
        "api keys and fiat payments",
        """
        -- API keys (unfret.credits.keys): a public id and the SHA-256 of the key and of its recovery code, nothing
        -- else. The balance lives in wallets like any account, under 'key:<id>' (wallet addresses are base58, so
        -- the two never collide).
        CREATE TABLE api_keys (
            id             TEXT PRIMARY KEY CHECK (id ~ '^[a-z2-7]{10}$'),
            key_hash       BYTEA NOT NULL CHECK (octet_length(key_hash) = 32),
            recovery_hash  BYTEA NOT NULL CHECK (octet_length(recovery_hash) = 32),
            created_on     DATE NOT NULL DEFAULT CURRENT_DATE,
            rotated_on     DATE
        );
        -- A fiat refund or chargeback may take back credits already spent: the balance may then go negative, which
        -- blocks paid use (debits need balance >= price) until a top-up.
        ALTER TABLE wallets DROP CONSTRAINT IF EXISTS wallets_balance_lamports_check;
        -- Fiat orders (unfret.credits.fiat): to credit each exactly once, debit the right account on a refund or
        -- chargeback, and for support. Never the buyer's email, name or address. Deleted after 180 days.
        CREATE TABLE fiat_payments (
            provider             TEXT NOT NULL CHECK (length(provider) <= 20),
            order_id             TEXT NOT NULL CHECK (length(order_id) <= 100),
            account              TEXT NOT NULL CHECK (length(account) <= 64),
            amount_cents         BIGINT NOT NULL CHECK (amount_cents > 0),
            credited_usd_micros  BIGINT NOT NULL CHECK (credited_usd_micros > 0),
            refunded_cents       BIGINT NOT NULL DEFAULT 0 CHECK (refunded_cents BETWEEN 0 AND amount_cents),
            disputed             BOOLEAN NOT NULL DEFAULT FALSE,
            debited_usd_micros   BIGINT NOT NULL DEFAULT 0
                CHECK (debited_usd_micros BETWEEN 0 AND credited_usd_micros),
            created_on           DATE NOT NULL DEFAULT CURRENT_DATE,
            PRIMARY KEY (provider, order_id)
        );
        CREATE INDEX fiat_payments_created_on_idx ON fiat_payments (created_on);
        -- Which account a checkout is for, in case the order's webhook doesn't echo the checkout metadata.
        CREATE TABLE fiat_checkouts (
            provider     TEXT NOT NULL CHECK (length(provider) <= 20),
            checkout_id  TEXT NOT NULL CHECK (length(checkout_id) <= 100),
            account      TEXT NOT NULL CHECK (length(account) <= 64),
            created_on   DATE NOT NULL DEFAULT CURRENT_DATE,
            PRIMARY KEY (provider, checkout_id)
        );
        """,
    ),
    (
        9,
        "reports and labelled pages",
        """
        -- Reports of wrong results (unfret.reports), with the reporter's consent to share that check's page data.
        -- One row per page in the review queue; later reports of the same page only raise corroborations. The
        -- account is kept only to pay a reward: the row is deleted once handled (its data moves to labelled_pages
        -- without the account) or after 30 days unhandled.
        CREATE TABLE reports (
            id              BIGSERIAL PRIMARY KEY,
            page_key        TEXT NOT NULL UNIQUE CHECK (length(page_key) <= 400),
            domain          TEXT NOT NULL CHECK (length(domain) <= 253),
            account         TEXT NOT NULL CHECK (length(account) <= 64),
            reason          TEXT NOT NULL CHECK (reason IN ('real_brand', 'scam', 'junk', 'other')),
            score           SMALLINT NOT NULL CHECK (score BETWEEN 0 AND 100),
            corroborations  INTEGER NOT NULL DEFAULT 0,
            payload         JSONB NOT NULL,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX reports_created_at_idx ON reports (created_at);
        -- Who already reported an open item (keyed hashes of accounts), so nobody reports a page twice; deleted
        -- with the item.
        CREATE TABLE report_votes (
            report_id    BIGINT NOT NULL REFERENCES reports (id) ON DELETE CASCADE,
            account_tag  BYTEA NOT NULL CHECK (octet_length(account_tag) = 16),
            PRIMARY KEY (report_id, account_tag)
        );
        -- Reports per account per month (keyed hashes), for the monthly limit; old months are deleted.
        CREATE TABLE report_quota (
            account_tag  BYTEA NOT NULL CHECK (octet_length(account_tag) = 16),
            month        TEXT NOT NULL CHECK (month ~ '^[0-9]{4}-[0-9]{2}$'),
            count        INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (account_tag, month)
        );
        -- Human-labelled pages: training data that belongs to the page, not to whoever reported it.
        CREATE TABLE labelled_pages (
            id           BIGSERIAL PRIMARY KEY,
            page_key     TEXT NOT NULL CHECK (length(page_key) <= 400),
            domain       TEXT NOT NULL CHECK (length(domain) <= 253),
            label        TEXT NOT NULL CHECK (label IN ('legit', 'junk', 'scam')),
            score        SMALLINT NOT NULL CHECK (score BETWEEN 0 AND 100),
            reason       TEXT NOT NULL,
            payload      JSONB NOT NULL,
            labelled_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX labelled_pages_page_key_idx ON labelled_pages (page_key, labelled_at);
        """,
    ),
    (
        10,
        "crypto vat quotes and sales records",
        """
        -- Priced crypto purchases (unfret.credits.vat): the pack, the buyer's stated country and the VAT, and who
        -- to credit. The purchase transaction's memo names the id. Deleted a day after they expire.
        CREATE TABLE vat_quotes (
            id                TEXT PRIMARY KEY CHECK (id ~ '^[a-z2-7]{20}$'),
            checks            INTEGER NOT NULL CHECK (checks > 0),
            country           TEXT NOT NULL CHECK (country ~ '^[A-Z]{2}$'),
            country_mismatch  BOOLEAN NOT NULL,
            vat_rate_bps      INTEGER NOT NULL CHECK (vat_rate_bps BETWEEN 0 AND 10000),
            net_usd_micros    BIGINT NOT NULL CHECK (net_usd_micros > 0),
            vat_usd_micros    BIGINT NOT NULL CHECK (vat_usd_micros >= 0),
            beneficiary       TEXT CHECK (length(beneficiary) <= 64),
            created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX vat_quotes_created_at_idx ON vat_quotes (created_at);
        -- One row per crypto credit purchase, for the bookkeeping: kept ten years. No IP address and no wallet
        -- (the transaction on chain shows who paid); country 'unknown' for a transfer without a quote.
        CREATE TABLE crypto_sales (
            id                BIGSERIAL PRIMARY KEY,
            sold_on           DATE NOT NULL,
            country           TEXT NOT NULL CHECK (country ~ '^[A-Z]{2}$' OR country = 'unknown'),
            country_mismatch  BOOLEAN NOT NULL,
            net_usd_micros    BIGINT NOT NULL CHECK (net_usd_micros >= 0),
            vat_rate_bps      INTEGER NOT NULL CHECK (vat_rate_bps BETWEEN 0 AND 10000),
            vat_usd_micros    BIGINT NOT NULL CHECK (vat_usd_micros >= 0),
            asset             TEXT NOT NULL CHECK (asset IN ('SOL', 'USDC')),
            amount            BIGINT NOT NULL CHECK (amount > 0),
            signature         TEXT NOT NULL CHECK (length(signature) <= 100)
        );
        CREATE INDEX crypto_sales_sold_on_idx ON crypto_sales (sold_on);
        """,
    ),
    (
        11,
        "image index",
        """
        -- Unfret's own image index (unfret.image_store): one main photo per listing, as fingerprints plus the
        -- photo's own address for thumbnails. The listing is a hash (shop + public product ID or page path), never
        -- the page address; days not times. Photos seen in analyses are deleted 400 days after last seen.
        CREATE TABLE image_prints (
            id           BIGSERIAL PRIMARY KEY,
            source       TEXT NOT NULL CHECK (source IN ('seen', 'abo')),
            domain       TEXT NOT NULL CHECK (length(domain) <= 253),
            listing_key  BYTEA NOT NULL CHECK (octet_length(listing_key) = 32),
            phash        BIGINT NOT NULL,
            dhash        BIGINT NOT NULL,
            embedding    BYTEA NOT NULL CHECK (octet_length(embedding) = 384),
            colour       BYTEA NOT NULL CHECK (octet_length(colour) = 48),
            image_url    TEXT NOT NULL CHECK (length(image_url) <= 1000),
            label        TEXT CHECK (length(label) <= 120),
            first_seen   DATE NOT NULL,
            last_seen    DATE NOT NULL,
            UNIQUE (domain, listing_key)
        );
        CREATE INDEX image_prints_seen_idx ON image_prints (last_seen) WHERE source = 'seen';
        """,
    ),
    (
        12,
        "known-listing fast path",
        """
        -- The digest of each shop's latest fingerprint, to tell when a kept answer is out of date.
        ALTER TABLE shops ADD COLUMN fingerprint BYTEA CHECK (octet_length(fingerprint) = 32);
        -- Answers of full /v1/check analyses of pages Unfret fetched itself (unfret.verdict_store), served again for
        -- a day while the shop is unchanged. Keyed by a listing hash; no URL, caller or payer. Never read by a skill.
        CREATE TABLE listing_verdicts (
            listing_key       BYTEA NOT NULL CHECK (octet_length(listing_key) = 32),
            tier              TEXT NOT NULL CHECK (tier IN ('quick', 'deep')),
            day               DATE NOT NULL,
            shop_fingerprint  BYTEA CHECK (octet_length(shop_fingerprint) = 32),
            verdict           JSONB NOT NULL,
            PRIMARY KEY (listing_key, tier)
        );
        """,
    ),
    (
        13,
        "showcase cases",
        """
        -- "Spotted recently" (unfret.showcase): checks the operator ran on public product pages, shown on the site
        -- only once the owner published them. Never a user's check: no account, payer, report or caller column; the
        -- product URL is the operator's own input. A screenshot is kept in the row (the container's files go with
        -- every deploy), capped.
        CREATE TABLE showcase_cases (
            id               BIGSERIAL PRIMARY KEY,
            origin           TEXT NOT NULL CHECK (origin IN ('operator', 'report')),
            title            TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 300),
            host             TEXT NOT NULL CHECK (length(host) BETWEEN 1 AND 253),
            product_url      TEXT NOT NULL CHECK (product_url ~ '^https?://' AND length(product_url) <= 2000),
            checked_at       TIMESTAMPTZ NOT NULL,
            response         JSONB NOT NULL,
            screenshot       BYTEA CHECK (octet_length(screenshot) <= 800000),
            screenshot_type  TEXT CHECK (screenshot_type IN ('image/png', 'image/jpeg', 'image/webp')),
            status           TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'removed')),
            published_at     TIMESTAMPTZ,
            removed_at       TIMESTAMPTZ,
            removed_reason   TEXT CHECK (length(removed_reason) BETWEEN 1 AND 500),
            CHECK ((screenshot IS NULL) = (screenshot_type IS NULL)),
            CHECK (status <> 'published' OR published_at IS NOT NULL),
            CHECK (status <> 'removed' OR (removed_at IS NOT NULL AND removed_reason IS NOT NULL))
        );
        CREATE INDEX showcase_cases_published_idx ON showcase_cases (published_at DESC) WHERE status = 'published';
        """,
    ),
    (
        14,
        "quote payment reference and paid flag",
        """
        -- A Solana Pay reference per quote: a random public key the purchase transaction carries as an extra
        -- read-only account, which identifies the quote even when a wallet drops the memo. NULL for older quotes.
        ALTER TABLE vat_quotes ADD COLUMN reference TEXT CHECK (length(reference) BETWEEN 32 AND 44);
        CREATE UNIQUE INDEX vat_quotes_reference_idx ON vat_quotes (reference);
        -- When the scanner credited a payment for the quote (in the same transaction as the credit), so the
        -- checkout can show that the purchase arrived. Goes with the quote, a day after it expires.
        ALTER TABLE vat_quotes ADD COLUMN paid_at TIMESTAMPTZ;
        """,
    ),
    (
        15,
        "invites",
        """
        -- Invites (unfret.credits.invites): codes a pack comes with, to give away. Only the code's SHA-256 and two
        -- days; no buyer, no redeemer, no IP: nothing links whoever bought it to whoever redeems it. No expiry.
        CREATE TABLE invites (
            code_hash    BYTEA PRIMARY KEY CHECK (octet_length(code_hash) = 32),
            issued_on    DATE NOT NULL,
            redeemed_on  DATE CHECK (redeemed_on >= issued_on)
        );
        -- An account that redeemed an invite (never which one); it can't redeem another.
        ALTER TABLE wallets ADD COLUMN invite_redeemed BOOLEAN NOT NULL DEFAULT FALSE;
        -- Showing a purchase's codes to its buyer once: the hash of a claim token only the buyer's page holds (never
        -- on chain, never sent to the payment provider), and the codes themselves until the first read with that
        -- token wipes them.
        ALTER TABLE vat_quotes ADD COLUMN claim_hash BYTEA CHECK (octet_length(claim_hash) = 32);
        ALTER TABLE vat_quotes ADD COLUMN invite_codes TEXT[];
        ALTER TABLE fiat_checkouts ADD COLUMN checks INTEGER CHECK (checks > 0);
        ALTER TABLE fiat_checkouts ADD COLUMN claim_hash BYTEA CHECK (octet_length(claim_hash) = 32);
        ALTER TABLE fiat_checkouts ADD COLUMN paid_at TIMESTAMPTZ;
        ALTER TABLE fiat_checkouts ADD COLUMN invite_codes TEXT[];
        """,
    ),
    (
        16,
        "shared results",
        """
        -- Results a shopper chose to share (unfret.shares): public at /r/<id> until they expire, are deleted with
        -- the delete code or by the operator. Deliberately no account, wallet, IP address, time of day or view
        -- count: the day of the check only, and an expiry on a day boundary. hidden_reason is set by a shop owner's
        -- objection (hidden at once) until the operator reviews it.
        CREATE TABLE shared_results (
            id             TEXT PRIMARY KEY CHECK (id ~ '^[a-z2-7]{26}$'),
            host           TEXT NOT NULL CHECK (length(host) BETWEEN 1 AND 253),
            product_url    TEXT NOT NULL CHECK (product_url ~ '^https?://' AND length(product_url) <= 2000),
            title          TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 300),
            checked_on     DATE NOT NULL,
            result         JSONB NOT NULL,
            delete_hash    BYTEA NOT NULL CHECK (octet_length(delete_hash) = 32),
            expires_at     TIMESTAMPTZ NOT NULL,
            hidden_reason  TEXT CHECK (length(hidden_reason) BETWEEN 1 AND 600)
        );
        CREATE INDEX shared_results_expires_at_idx ON shared_results (expires_at);
        """,
    ),
    (
        17,
        "intro codes",
        """
        -- Intro codes (unfret.credits.invites): named codes the operator hands out per channel (FRIENDS, DEV, a
        -- newsletter), each usable max_uses times, for new accounts only, like an invite. Counts only: nothing says
        -- who used a code; the account keeps the same invite_redeemed flag an invite sets.
        CREATE TABLE intro_codes (
            code        TEXT PRIMARY KEY CHECK (code ~ '^[A-Z0-9]{3,24}$'),
            checks      INTEGER NOT NULL CHECK (checks > 0),
            max_uses    INTEGER NOT NULL CHECK (max_uses >= 0),
            uses        INTEGER NOT NULL DEFAULT 0 CHECK (uses >= 0),
            active      BOOLEAN NOT NULL DEFAULT TRUE,
            created_on  DATE NOT NULL DEFAULT CURRENT_DATE
        );
        -- Whether an account ever bought checks (crypto or card), so the operator can count buyers who came
        -- through an invite or code against organic ones. Card buyers are known from fiat_payments; earlier crypto
        -- buyers can't be (crypto_sales names no wallet) and start as false.
        ALTER TABLE wallets ADD COLUMN purchased BOOLEAN NOT NULL DEFAULT FALSE;
        UPDATE wallets SET purchased = TRUE WHERE pubkey IN (SELECT account FROM fiat_payments);
        """,
    ),
    (
        18,
        "market prices, review fingerprints and hashed addresses",
        """
        -- What shops charge for the same barcode (unfret.market_prices): a SHA-256 of the barcode and of the shop's
        -- registrable domain, the day and the price only. No URL, caller or time of day; deleted after 90 days.
        CREATE TABLE market_prices (
            product_key  BYTEA NOT NULL CHECK (octet_length(product_key) = 32),
            shop_key     BYTEA NOT NULL CHECK (octet_length(shop_key) = 32),
            day          DATE NOT NULL,
            price        NUMERIC(14, 2) NOT NULL CHECK (price >= 0),
            currency     TEXT NOT NULL CHECK (length(currency) <= 3),
            PRIMARY KEY (product_key, shop_key, day)
        );
        CREATE INDEX market_prices_day_idx ON market_prices (day);
        -- Review texts seen on shops (unfret.review_store): a SHA-256 of the normalised text and of the shop's
        -- registrable domain, first and last day. No text, reviewer, URL or caller; deleted 90 days after last seen.
        CREATE TABLE review_fingerprints (
            review_hash  BYTEA NOT NULL CHECK (octet_length(review_hash) = 32),
            shop_key     BYTEA NOT NULL CHECK (octet_length(shop_key) = 32),
            first_seen   DATE NOT NULL,
            last_seen    DATE NOT NULL,
            PRIMARY KEY (review_hash, shop_key)
        );
        CREATE INDEX review_fingerprints_last_seen_idx ON review_fingerprints (last_seen);
        -- Postal addresses join e-mail addresses and phone numbers in shop_links: a keyed hash only.
        ALTER TABLE shop_links ADD CONSTRAINT shop_links_address_hashed
            CHECK (kind <> 'address' OR value ~ '^[0-9a-f]{64}$');
        """,
    ),
    (
        19,
        "service sites' e-mail domains",
        """
        -- Service companies' own sites are linked on the domain of their e-mail addresses too (one call centre behind
        -- many "local" brands): stored only as a keyed hash, like e-mail addresses and phone numbers.
        ALTER TABLE shop_links ADD CONSTRAINT shop_links_email_domain_hashed
            CHECK (kind <> 'email_domain' OR value ~ '^[0-9a-f]{64}$');
        """,
    ),
    (
        20,
        "peer-to-peer ad fingerprints",
        """
        -- Peer-to-peer ads (unfret.ad_store), to spot the same ad text or phone number behind many ads. Per ad: the
        -- platform, a hash of the listing, a 64-bit simhash of its text (nothing of the text can be read back) and
        -- the day. Contact details written in an ad only as a keyed hash (HMAC) with the listing's hash and the day.
        -- No seller, name, location, price, text, URL, caller or verdict. Deleted 90 days after last seen.
        CREATE TABLE ad_prints (
            platform     TEXT NOT NULL CHECK (length(platform) BETWEEN 1 AND 20),
            listing_key  BYTEA NOT NULL CHECK (octet_length(listing_key) = 32),
            simhash      BIGINT,
            last_seen    DATE NOT NULL,
            PRIMARY KEY (platform, listing_key)
        );
        CREATE INDEX ad_prints_last_seen_idx ON ad_prints (last_seen);
        CREATE TABLE ad_contacts (
            contact_hash  BYTEA NOT NULL CHECK (octet_length(contact_hash) = 32),
            listing_key   BYTEA NOT NULL CHECK (octet_length(listing_key) = 32),
            last_seen     DATE NOT NULL,
            PRIMARY KEY (contact_hash, listing_key)
        );
        CREATE INDEX ad_contacts_last_seen_idx ON ad_contacts (last_seen);
        """,
    ),
    (
        21,
        "card order currency",
        """
        -- Card orders in euros (iDEAL | Wero and cards for euro-area visitors) next to dollars: the currency of
        -- amount_cents and refunded_cents. Every earlier order was in dollars.
        ALTER TABLE fiat_payments ADD COLUMN currency TEXT NOT NULL DEFAULT 'usd' CHECK (currency ~ '^[a-z]{3}$');
        """,
    ),
    (
        22,
        "card purchases picked up in another browser",
        """
        -- collected_at: the buying browser saw the payment (a status poll with the claim token after it was paid).
        -- reissued_at: the buyer came back in another browser, without the pass, and got a fresh one for the
        -- purchase (unfret.credits.fiat.reissue_pass); a checkout can be picked up only one of the two ways.
        -- new_pass: the key had never been credited when the checkout was made (a pass made for this purchase, not
        -- a top-up of one in use); only such a checkout can be reissued. Earlier checkouts can't (FALSE).
        ALTER TABLE fiat_checkouts ADD COLUMN collected_at TIMESTAMPTZ;
        ALTER TABLE fiat_checkouts ADD COLUMN reissued_at TIMESTAMPTZ;
        ALTER TABLE fiat_checkouts ADD COLUMN new_pass BOOLEAN NOT NULL DEFAULT FALSE;
        """,
    ),
    (
        23,
        "x402 outflow audit survives restarts",
        """
        -- The x402 outflow audit (unfret.x402.service) per hot wallet: the newest transaction audited, so a restart
        -- continues there instead of reading the wallet's history again, and every outflow it flagged, so an alarm
        -- stays raised across restarts until the operator clears it (cleared_at). Hot-wallet transactions only:
        -- signatures and the reason (the destination), never a payer or what was checked.
        CREATE TABLE IF NOT EXISTS x402_audit_cursor (
            hot_wallet  TEXT PRIMARY KEY,
            signature   TEXT NOT NULL,
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE TABLE IF NOT EXISTS x402_audit_flags (
            id          BIGSERIAL PRIMARY KEY,
            hot_wallet  TEXT NOT NULL,
            signature   TEXT NOT NULL,
            reason      TEXT NOT NULL CHECK (length(reason) <= 500),
            found_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            cleared_at  TIMESTAMPTZ,
            UNIQUE (hot_wallet, signature, reason)
        );
        CREATE INDEX IF NOT EXISTS x402_audit_flags_raised_idx
            ON x402_audit_flags (hot_wallet) WHERE cleared_at IS NULL;
        """,
    ),
    (
        24,
        "showcase retired",
        """
        -- "Spotted recently" (migration 13) is gone from the site and the API: real shops on Unfret's own pages,
        -- even unnamed, invite disputes, and the pattern cards on the home page teach the same. Its cases (titles,
        -- shop hosts, product addresses, results, screenshots) go with the table.
        DROP TABLE IF EXISTS showcase_cases;
        """,
    ),
    (
        25,
        "free checks on a pass",
        """
        -- The free deep checks left on a pass made with "free": true (unfret.credits.free); spent before its balance.
        -- A count, nothing else: not who made the pass, nor where from.
        ALTER TABLE api_keys ADD COLUMN free_checks INTEGER NOT NULL DEFAULT 0 CHECK (free_checks >= 0);
        """,
    ),
    (
        26,
        "affiliates and bonus codes",
        """
        -- Affiliates (unfret.credits.affiliates): people who bring buyers and earn a share of what those buyers pay.
        -- A name and a payout note for the operator; the stats link's token only as its SHA-256 (NULL: revoked).
        CREATE TABLE affiliates (
            id           SERIAL PRIMARY KEY,
            name         TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
            payout_note  TEXT NOT NULL DEFAULT '' CHECK (length(payout_note) <= 500),
            stats_hash   BYTEA UNIQUE CHECK (octet_length(stats_hash) = 32),
            active       BOOLEAN NOT NULL DEFAULT TRUE,
            created_on   DATE NOT NULL DEFAULT CURRENT_DATE
        );
        -- Codes typed at checkout or carried by an affiliate link (?ref=CODE): an affiliate's own code (bonus_pct
        -- NULL: the first-pack bonus), or an operator's bonus code giving bonus_pct more checks, optionally counted
        -- for an affiliate. Codes give checks, never a lower price. Counts only: nothing says who used a code.
        CREATE TABLE bonus_codes (
            code          TEXT PRIMARY KEY CHECK (code ~ '^[A-Z0-9]{3,24}$'),
            affiliate_id  INTEGER REFERENCES affiliates (id),
            bonus_pct     INTEGER CHECK (bonus_pct BETWEEN 1 AND 200),
            expires_on    DATE,
            max_uses      INTEGER CHECK (max_uses >= 0),
            uses          INTEGER NOT NULL DEFAULT 0 CHECK (uses >= 0),
            active        BOOLEAN NOT NULL DEFAULT TRUE,
            created_on    DATE NOT NULL DEFAULT CURRENT_DATE,
            CHECK (affiliate_id IS NOT NULL OR bonus_pct IS NOT NULL)
        );
        -- Which affiliate a pass came through: one row per pass, ever (the first attribution wins), made only for a
        -- pass that has never bought anything. No IP, no URL, no code, nothing about the browser.
        CREATE TABLE affiliate_passes (
            account         TEXT PRIMARY KEY CHECK (length(account) <= 64),
            affiliate_id    INTEGER NOT NULL REFERENCES affiliates (id),
            attributed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            first_check_on  DATE,
            bonus_used      BOOLEAN NOT NULL DEFAULT FALSE
        );
        CREATE INDEX affiliate_passes_affiliate_idx ON affiliate_passes (affiliate_id);
        -- What an affiliate earned: one row per purchase on an attributed pass (UNIQUE: never counted twice), in the
        -- order's currency's cents. No account: the order id or transaction signature is the reference.
        CREATE TABLE affiliate_earnings (
            id                BIGSERIAL PRIMARY KEY,
            affiliate_id      INTEGER NOT NULL REFERENCES affiliates (id),
            source            TEXT NOT NULL CHECK (source IN ('card', 'crypto')),
            ref               TEXT NOT NULL CHECK (length(ref) <= 200),
            currency          TEXT NOT NULL CHECK (currency IN ('usd', 'eur')),
            net_minor         BIGINT NOT NULL CHECK (net_minor >= 0),
            commission_minor  BIGINT NOT NULL CHECK (commission_minor >= 0),
            reversed_minor    BIGINT NOT NULL DEFAULT 0 CHECK (reversed_minor BETWEEN 0 AND commission_minor),
            fee_estimated     BOOLEAN NOT NULL DEFAULT FALSE,
            earned_on         DATE NOT NULL DEFAULT CURRENT_DATE,
            UNIQUE (source, ref)
        );
        CREATE INDEX affiliate_earnings_affiliate_idx ON affiliate_earnings (affiliate_id, earned_on);
        -- A refund or chargeback taking (part of) a commission back, in the month it happened.
        CREATE TABLE affiliate_reversals (
            id            BIGSERIAL PRIMARY KEY,
            earning_id    BIGINT NOT NULL REFERENCES affiliate_earnings (id),
            amount_minor  BIGINT NOT NULL CHECK (amount_minor > 0),
            reversed_on   DATE NOT NULL DEFAULT CURRENT_DATE
        );
        CREATE INDEX affiliate_reversals_earning_idx ON affiliate_reversals (earning_id);
        -- Payouts made by hand: what was owed up to and including a month, per currency.
        CREATE TABLE affiliate_payouts (
            id            BIGSERIAL PRIMARY KEY,
            affiliate_id  INTEGER NOT NULL REFERENCES affiliates (id),
            month         TEXT NOT NULL CHECK (month ~ '^[0-9]{4}-[0-9]{2}$'),
            currency      TEXT NOT NULL CHECK (currency IN ('usd', 'eur')),
            amount_minor  BIGINT NOT NULL,
            paid_on       DATE NOT NULL DEFAULT CURRENT_DATE,
            note          TEXT NOT NULL DEFAULT '' CHECK (length(note) <= 500)
        );
        CREATE INDEX affiliate_payouts_affiliate_idx ON affiliate_payouts (affiliate_id);
        -- The code a purchase was started with, applied when it is paid.
        ALTER TABLE fiat_checkouts ADD COLUMN code TEXT CHECK (code ~ '^[A-Z0-9]{3,24}$');
        ALTER TABLE vat_quotes ADD COLUMN code TEXT CHECK (code ~ '^[A-Z0-9]{3,24}$');
        -- Bonus checks a card order came with (part of credited_usd_micros, so a refund takes their share back).
        ALTER TABLE fiat_payments ADD COLUMN bonus_usd_micros BIGINT NOT NULL DEFAULT 0 CHECK (bonus_usd_micros >= 0);
        -- A gift code can't go back to the pass that bought it: a keyed hash of that account (never the redeemer).
        ALTER TABLE invites ADD COLUMN buyer_hash BYTEA CHECK (octet_length(buyer_hash) = 32);
        """,
    ),
    (
        27,
        "requests from shop owners",
        """
        -- Requests from shop owners and sellers (unfret.objections, the /objection page): what they wrote and the
        -- day it arrived, nothing else (no IP address, time of day or sign-in). Deleted once handled, or after
        -- objection_days (90) by the housekeeping.
        CREATE TABLE IF NOT EXISTS objections (
            id           BIGSERIAL PRIMARY KEY,
            kind         TEXT NOT NULL CHECK (kind IN ('correction', 'removal', 'other')),
            site         TEXT NOT NULL CHECK (length(site) BETWEEN 4 AND 500),
            message      TEXT NOT NULL CHECK (length(message) <= 2000),
            reply_to     TEXT CHECK (length(reply_to) BETWEEN 3 AND 254),
            received_on  DATE NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')::date
        );
        """,
    ),
    (
        28,
        "one gift code a month",
        """
        -- The month (its first day, UTC) of the latest gift code this account redeemed: one a calendar month
        -- (unfret.credits.invites). Never which code, and nothing about the buyer.
        ALTER TABLE wallets ADD COLUMN IF NOT EXISTS gift_month DATE CHECK (EXTRACT(DAY FROM gift_month) = 1);
        """,
    ),
    (
        29,
        "observation provenance",
        """
        -- Where each photo, price and review fingerprint was seen (unfret.observations): a bit set (1 a page Unfret
        -- fetched, 2 client-supplied content, 4 a quick check, 8 a deep check, 16 recorded before this was kept) and
        -- how many independent sources reported it. Only a count: nothing that names a pass, a network or a caller.
        -- Rows already there are marked 16 and count as before; later writes always say where they came from.
        ALTER TABLE image_prints ADD COLUMN provenance SMALLINT NOT NULL DEFAULT 16,
            ADD COLUMN sources SMALLINT NOT NULL DEFAULT 0 CHECK (sources >= 0);
        ALTER TABLE image_prints ALTER COLUMN provenance SET DEFAULT 9;
        ALTER TABLE price_observations ADD COLUMN provenance SMALLINT NOT NULL DEFAULT 16,
            ADD COLUMN sources SMALLINT NOT NULL DEFAULT 0 CHECK (sources >= 0);
        ALTER TABLE price_observations ALTER COLUMN provenance SET DEFAULT 9;
        ALTER TABLE market_prices ADD COLUMN provenance SMALLINT NOT NULL DEFAULT 16,
            ADD COLUMN sources SMALLINT NOT NULL DEFAULT 0 CHECK (sources >= 0);
        ALTER TABLE market_prices ALTER COLUMN provenance SET DEFAULT 9;
        ALTER TABLE review_fingerprints ADD COLUMN provenance SMALLINT NOT NULL DEFAULT 16,
            ADD COLUMN sources SMALLINT NOT NULL DEFAULT 0 CHECK (sources >= 0);
        ALTER TABLE review_fingerprints ALTER COLUMN provenance SET DEFAULT 9;
        """,
    ),
    (
        30,
        "report values and second opinions",
        """
        -- What an open report is worth (unfret.reports.value): a full queue replaces the item worth least.
        ALTER TABLE reports ADD COLUMN IF NOT EXISTS value SMALLINT NOT NULL DEFAULT 0;
        CREATE INDEX IF NOT EXISTS reports_value_idx ON reports (value, created_at);
        -- The second opinion on an open report (unfret.reports.second_opinion): a model's proposed label for the
        -- operator, never a label by itself. waiting (not asked yet), asked, done or failed: asked once at most.
        ALTER TABLE reports ADD COLUMN IF NOT EXISTS opinion_state TEXT NOT NULL DEFAULT 'waiting'
            CHECK (opinion_state IN ('waiting', 'asked', 'done', 'failed'));
        ALTER TABLE reports ADD COLUMN IF NOT EXISTS llm_label TEXT
            CHECK (llm_label IN ('legit', 'junk', 'scam', 'unsure'));
        ALTER TABLE reports ADD COLUMN IF NOT EXISTS llm_confidence REAL CHECK (llm_confidence BETWEEN 0 AND 1);
        ALTER TABLE reports ADD COLUMN IF NOT EXISTS llm_reason TEXT CHECK (length(llm_reason) <= 300);
        ALTER TABLE reports ADD COLUMN IF NOT EXISTS llm_model TEXT CHECK (length(llm_model) <= 100);
        -- Second-opinion calls per UTC day, for their daily cap; old days are deleted.
        CREATE TABLE IF NOT EXISTS report_opinion_days (
            day    DATE PRIMARY KEY,
            calls  INTEGER NOT NULL DEFAULT 0
        );
        -- How a labelled page was decided: the second opinion it had (if any) and whether the operator confirmed
        -- that proposal in bulk rather than one by one. The label itself is always a person's.
        ALTER TABLE labelled_pages ADD COLUMN IF NOT EXISTS llm_label TEXT;
        ALTER TABLE labelled_pages ADD COLUMN IF NOT EXISTS llm_confidence REAL;
        ALTER TABLE labelled_pages ADD COLUMN IF NOT EXISTS confirmed_in_bulk BOOLEAN NOT NULL DEFAULT FALSE;
        """,
    ),
    (
        31,
        "brand with each seen photo",
        """
        -- The brand each listing names, kept with its photo (unfret.image_store, unfret.brands): the page's brand for
        -- photos seen in analyses (marks and a trailing "Official Store" taken off, at most 60 characters, none when
        -- the page names none), the catalogue's brand for seed rows as before. Rows already there have none: an
        -- unknown brand, never a different one. A brand, never anything about who checked the page.
        COMMENT ON COLUMN image_prints.label IS
            'The brand the listing names: the page''s brand (seen) or the catalogue''s (abo); NULL is unknown';
        ALTER TABLE image_prints ADD CONSTRAINT image_prints_seen_label_len
            CHECK (source <> 'seen' OR label IS NULL OR length(label) <= 60);
        """,
    ),
    (
        32,
        "shop identifier provenance",
        """
        -- Where each shop identifier was seen (unfret.shop_store, unfret.observations), as in migration 29: the same
        -- provenance bits and a count of independent sources, nothing that names a pass, a network or a caller. Rows
        -- already there are marked 16 (recorded before this was kept) and count as before.
        ALTER TABLE shop_links ADD COLUMN provenance SMALLINT NOT NULL DEFAULT 16,
            ADD COLUMN sources SMALLINT NOT NULL DEFAULT 0 CHECK (sources >= 0);
        ALTER TABLE shop_links ALTER COLUMN provenance SET DEFAULT 9;
        """,
    ),
    (
        33,
        "drop intro codes",
        """
        -- Intro codes (migration 17) are gone: every new pass comes with free checks instead. Their table goes, and
        -- with it the day counter of the checks they gave. Gift codes (invites), the purchased flag and the
        -- invite_redeemed flag stay: gift codes still use them.
        DROP TABLE IF EXISTS intro_codes;
        DELETE FROM usage_counters WHERE name = 'intro_checks';
        """,
    ),
    (
        34,
        "developer passes",
        """
        -- A pass made as a developer pass ("developer": true on POST /v1/keys, unfret.credits.free): its free checks
        -- count on /v1/check only (the API, the MCP server, the clients), never on /v1/analyze. A flag, nothing about
        -- who asked. Passes made before this are FALSE and keep working as they did.
        ALTER TABLE api_keys ADD COLUMN developer BOOLEAN NOT NULL DEFAULT FALSE;
        """,
    ),
    (
        35,
        "shop first fetched",
        """
        -- The first day a page Unfret fetched itself showed a shop (unfret.shop_store): Unfret's own "seen since" for
        -- an address's age (unfret.graph.skills.domain_age). The shop's domain and a day, nothing about who checked.
        -- Content a client sent never sets it. Shops already there whose facts a fetched page set (a platform, a
        -- template or a fingerprint: rows from client content alone keep none) start from their first_seen.
        ALTER TABLE shops ADD COLUMN first_fetched DATE;
        UPDATE shops SET first_fetched = first_seen
            WHERE fingerprint IS NOT NULL OR skeleton IS NOT NULL OR platform <> 'generic';
        """,
    ),
    (
        36,
        "oauth for the remote mcp server",
        """
        -- OAuth for /mcp (unfret.oauth): Unfret is its own authorization server and a token stands for a pass. Only
        -- SHA-256 hashes of codes and tokens, the pass's id (and its key's current hash, so replacing the pass from
        -- its backup code ends the grant) and expiry times; nothing about the person or their network. Rows go with
        -- their pass (retiring, ON DELETE CASCADE) and when they expire (housekeeping).
        CREATE TABLE oauth_clients (
            client_id      TEXT PRIMARY KEY,
            client_name    TEXT NOT NULL DEFAULT '',
            redirect_uris  TEXT[] NOT NULL,
            created_on     DATE NOT NULL DEFAULT CURRENT_DATE
        );
        CREATE TABLE oauth_grants (
            id                  BIGSERIAL PRIMARY KEY,
            client_id           TEXT NOT NULL,
            key_id              TEXT NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
            key_hash            BYTEA NOT NULL,
            access_hash         BYTEA NOT NULL UNIQUE,
            access_expires_at   TIMESTAMPTZ NOT NULL,
            refresh_hash        BYTEA NOT NULL UNIQUE,
            refresh_expires_at  TIMESTAMPTZ NOT NULL,
            prev_refresh_hash   BYTEA,
            rotated_at          TIMESTAMPTZ
        );
        CREATE INDEX oauth_grants_key_id_idx ON oauth_grants (key_id);
        CREATE INDEX oauth_grants_prev_refresh_idx ON oauth_grants (prev_refresh_hash);
        CREATE INDEX oauth_grants_client_idx ON oauth_grants (client_id);
        CREATE TABLE oauth_codes (
            code_hash       BYTEA PRIMARY KEY,
            client_id       TEXT NOT NULL,
            key_id          TEXT NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
            key_hash        BYTEA NOT NULL,
            redirect_uri    TEXT NOT NULL,
            code_challenge  TEXT NOT NULL,
            expires_at      TIMESTAMPTZ NOT NULL,
            used            BOOLEAN NOT NULL DEFAULT FALSE,
            grant_id        BIGINT REFERENCES oauth_grants(id) ON DELETE SET NULL
        );
        CREATE INDEX oauth_codes_key_id_idx ON oauth_codes (key_id);
        CREATE INDEX oauth_codes_client_idx ON oauth_codes (client_id);
        """,
    ),
    (
        37,
        "usage events, uptime probes and the stats views",
        """
        -- Anonymous usage events (unfret.usage): a real time, a kind, the route it came in by and coarse enums. No
        -- column for a pass, a key, an address, a wallet, a user agent, an OAuth client or a checked page, and none
        -- may be added (tests/integration/test_usage.py). Deleted after 400 days (housekeeping).
        CREATE TABLE usage_events (
            id     BIGSERIAL PRIMARY KEY,
            at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            kind   TEXT NOT NULL CHECK (kind ~ '^[a-z_]{1,40}$'),
            route  TEXT CHECK (route IN ('api', 'mcp-remote', 'extension', 'site', 'app')),
            attrs  JSONB NOT NULL DEFAULT '{}'::jsonb
                CHECK (jsonb_typeof(attrs) = 'object' AND length(attrs::text) <= 400)
        );
        CREATE INDEX usage_events_at_idx ON usage_events (at);
        CREATE INDEX usage_events_kind_at_idx ON usage_events (kind, at);
        -- Uptime of unfret.net and dev.unfret.net, written by a probe outside the app (on the box that hosts the
        -- dashboards): which of Unfret's endpoints, its HTTP status, how long it took and whether that was healthy.
        CREATE TABLE uptime_probes (
            id          BIGSERIAL PRIMARY KEY,
            at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            target      TEXT NOT NULL CHECK (target IN ('production', 'dev')),
            endpoint    TEXT NOT NULL CHECK (endpoint IN ('ready', 'mcp')),
            status      INTEGER NOT NULL DEFAULT 0,
            latency_ms  INTEGER NOT NULL DEFAULT 0 CHECK (latency_ms >= 0),
            ok          BOOLEAN NOT NULL
        );
        CREATE INDEX uptime_probes_at_idx ON uptime_probes (at);
        -- Read-only views for the dashboards, in their own schema: aggregates only (a count per day and kind of
        -- thing, never a row per pass), plus the two tables above, which name nobody anyway.
        CREATE SCHEMA IF NOT EXISTS stats;
        CREATE VIEW stats.usage_events AS SELECT id, at, kind, route, attrs FROM usage_events;
        CREATE VIEW stats.uptime_probes AS SELECT id, at, target, endpoint, status, latency_ms, ok FROM uptime_probes;
        CREATE VIEW stats.passes_daily AS
            SELECT created_on AS day, developer, COUNT(*) AS passes FROM api_keys GROUP BY created_on, developer;
        -- Passes made each day, and how many of them have used a free check, hold a balance or ever bought checks.
        CREATE VIEW stats.pass_cohorts AS
            SELECT k.created_on AS day, k.developer, COUNT(*) AS passes,
                   COUNT(*) FILTER (WHERE COALESCE(w.balance_usd_micros, 0) > 0) AS with_balance,
                   COUNT(*) FILTER (WHERE COALESCE(w.purchased, FALSE)) AS purchased
            FROM api_keys k LEFT JOIN wallets w ON w.pubkey = 'key:' || k.id
            GROUP BY k.created_on, k.developer;
        CREATE VIEW stats.card_payments_daily AS
            SELECT created_on AS day, provider, currency, COUNT(*) AS purchases, SUM(amount_cents) AS amount_cents,
                   SUM(refunded_cents) AS refunded_cents, COUNT(*) FILTER (WHERE disputed) AS disputed,
                   SUM(credited_usd_micros) AS credited_usd_micros
            FROM fiat_payments GROUP BY created_on, provider, currency;
        CREATE VIEW stats.crypto_sales_daily AS
            SELECT sold_on AS day, asset, COUNT(*) AS sales, SUM(net_usd_micros) AS net_usd_micros,
                   SUM(vat_usd_micros) AS vat_usd_micros
            FROM crypto_sales GROUP BY sold_on, asset;
        -- x402 checks paid, per day, network and tier, with what the tiers cost now (settings are not in the
        -- database, so the dashboards price them; this only counts).
        CREATE VIEW stats.x402_checks_daily AS
            SELECT (at AT TIME ZONE 'UTC')::date AS day, attrs->>'network' AS network, attrs->>'tier' AS tier,
                   COUNT(*) AS checks
            FROM usage_events WHERE kind = 'check' AND attrs->>'payment' = 'x402' AND attrs->>'outcome' = 'ok'
            GROUP BY 1, 2, 3;
        -- The dashboards' role: SELECT on the stats views and nothing else (no table, no other schema). It can't log
        -- in; a login role per environment is made a member of it by hand, its password a secret (README, "Usage
        -- statistics"). The probe's role may only add uptime rows.
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'unfret_stats_read') THEN
                CREATE ROLE unfret_stats_read NOLOGIN;
            END IF;
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'unfret_probe_write') THEN
                CREATE ROLE unfret_probe_write NOLOGIN;
            END IF;
        END
        $$;
        GRANT USAGE ON SCHEMA stats TO unfret_stats_read;
        GRANT SELECT ON ALL TABLES IN SCHEMA stats TO unfret_stats_read;
        GRANT INSERT ON uptime_probes TO unfret_probe_write;
        GRANT USAGE ON SEQUENCE uptime_probes_id_seq TO unfret_probe_write;
        """,
    ),
    (
        38,
        "oauth refresh retries and spent refresh tokens",
        """
        -- A refresh retried inside the grace gets the same tokens again (unfret.oauth.refresh): they are derived from
        -- the presented refresh token and this random nonce, kept for the grace only (housekeeping clears it). Every
        -- rotated-away refresh token's hash is kept with its grant, so presenting any older one revokes the grant.
        ALTER TABLE oauth_grants ADD COLUMN rotation_nonce BYTEA;
        CREATE TABLE oauth_spent_refresh (
            refresh_hash  BYTEA PRIMARY KEY,
            grant_id      BIGINT NOT NULL REFERENCES oauth_grants(id) ON DELETE CASCADE,
            spent_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX oauth_spent_refresh_grant_idx ON oauth_spent_refresh (grant_id);
        """,
    ),
    (
        39,
        "crowd labels and contributors",
        """
        -- Labels from the product (unfret.crowd): no IP address, no account, no time (the day only), no page address
        -- (page_key is a keyed hash of it). contributors.key_hash is a keyed hash of a key made on the device. The
        -- contributor link on a label is dropped once its page settles or after crowd_link_days (housekeeping).
        CREATE TABLE contributors (
            id              BIGSERIAL PRIMARY KEY,
            key_hash        BYTEA NOT NULL UNIQUE,
            handle          TEXT UNIQUE,
            public          BOOLEAN NOT NULL DEFAULT FALSE,
            reputation      REAL NOT NULL DEFAULT 1.0,
            labels          INTEGER NOT NULL DEFAULT 0,
            settled         INTEGER NOT NULL DEFAULT 0,
            agreed          INTEGER NOT NULL DEFAULT 0,
            last_label_day  DATE,
            day_count       INTEGER NOT NULL DEFAULT 0,
            created_on      DATE NOT NULL DEFAULT CURRENT_DATE
        );
        CREATE TABLE crowd_labels (
            id              BIGSERIAL PRIMARY KEY,
            page_key        TEXT NOT NULL,
            contributor_id  BIGINT REFERENCES contributors(id) ON DELETE SET NULL,
            anonymous       BOOLEAN NOT NULL,
            tier            TEXT NOT NULL,
            shown_level     SMALLINT NOT NULL,
            shown_types     TEXT[] NOT NULL DEFAULT '{}',
            level           SMALLINT CHECK (level BETWEEN 0 AND 4),
            disagree        TEXT[] NOT NULL DEFAULT '{}',
            weight          REAL NOT NULL,
            settled         BOOLEAN NOT NULL DEFAULT FALSE,
            created_day     DATE NOT NULL
        );
        CREATE INDEX crowd_labels_open_idx ON crowd_labels (page_key) WHERE NOT settled;
        CREATE INDEX crowd_labels_contributor_idx ON crowd_labels (contributor_id) WHERE contributor_id IS NOT NULL;
        CREATE TABLE crowd_tokens_used (
            token_hash  BYTEA PRIMARY KEY,
            expires_on  DATE NOT NULL
        );
        CREATE TABLE crowd_answers (
            id           BIGSERIAL PRIMARY KEY,
            page_key     TEXT NOT NULL,
            level        SMALLINT NOT NULL,
            shown_level  SMALLINT NOT NULL,
            tier         TEXT NOT NULL,
            disagree     TEXT[] NOT NULL DEFAULT '{}',
            labels       INTEGER NOT NULL,
            weight       REAL NOT NULL,
            held         BOOLEAN NOT NULL DEFAULT FALSE,
            settled_on   DATE NOT NULL
        );
        CREATE INDEX crowd_answers_page_idx ON crowd_answers (page_key);
        """,
    ),
    (
        40,
        "no affiliates, bonus codes or gift codes",
        """
        -- Affiliates, bonus codes and gift codes (invites) are gone. The affiliates' earnings and payouts
        -- are bookkeeping records: their tables stay if any were ever written (nothing reads them any more), and go
        -- with the rest otherwise.
        DROP TABLE affiliate_passes;
        DROP TABLE bonus_codes;
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM affiliate_earnings) AND NOT EXISTS (SELECT 1 FROM affiliate_payouts) THEN
                DROP TABLE affiliate_reversals, affiliate_payouts, affiliate_earnings, affiliates;
            END IF;
        END $$;
        DROP TABLE invites;
        ALTER TABLE wallets DROP COLUMN invite_redeemed, DROP COLUMN gift_month;
        ALTER TABLE vat_quotes DROP COLUMN claim_hash, DROP COLUMN invite_codes, DROP COLUMN code;
        ALTER TABLE fiat_checkouts DROP COLUMN invite_codes, DROP COLUMN code;
        """,
    ),
    (
        41,
        "risk levels: higher is worse",
        """
        -- Risk levels are renumbered so that a higher number is always worse: 0 none, 1 manipulation, 2 overpaying,
        -- 3 doesn't work, 4 won't arrive (was 1 won't arrive ... 4 manipulation). Stored labels and answers flip.
        UPDATE crowd_labels SET
            level = CASE level WHEN 1 THEN 4 WHEN 2 THEN 3 WHEN 3 THEN 2 WHEN 4 THEN 1 ELSE level END,
            shown_level = CASE shown_level
                WHEN 1 THEN 4 WHEN 2 THEN 3 WHEN 3 THEN 2 WHEN 4 THEN 1 ELSE shown_level END;
        UPDATE crowd_answers SET
            level = CASE level WHEN 1 THEN 4 WHEN 2 THEN 3 WHEN 3 THEN 2 WHEN 4 THEN 1 ELSE level END,
            shown_level = CASE shown_level
                WHEN 1 THEN 4 WHEN 2 THEN 3 WHEN 3 THEN 2 WHEN 4 THEN 1 ELSE shown_level END;
        """,
    ),
    (
        42,
        "one report flow: wrong-result reports and labels",
        """
        -- "Wrong result?" reports and in-product labels are one flow (unfret.reports, unfret.crowd). Every report
        -- keeps its label in report_labels (no account, no IP address, the day only) and its page, scrubbed, in the
        -- review queue (reports) until a person labels it; nothing about who sent it is kept.
        ALTER TABLE crowd_labels RENAME TO report_labels;
        ALTER TABLE crowd_answers RENAME TO report_answers;
        ALTER TABLE crowd_tokens_used RENAME TO report_tokens_used;
        ALTER INDEX crowd_labels_open_idx RENAME TO report_labels_open_idx;
        ALTER INDEX crowd_labels_contributor_idx RENAME TO report_labels_contributor_idx;
        ALTER INDEX crowd_answers_page_idx RENAME TO report_answers_page_idx;
        ALTER TABLE report_labels RENAME COLUMN disagree TO wrong;
        ALTER TABLE report_labels ADD COLUMN missing TEXT[] NOT NULL DEFAULT '{}';
        ALTER TABLE report_labels ALTER COLUMN shown_level DROP NOT NULL;
        ALTER TABLE report_answers RENAME COLUMN disagree TO wrong;
        ALTER TABLE report_answers ALTER COLUMN shown_level DROP NOT NULL;
        ALTER TABLE report_answers ADD COLUMN by_person BOOLEAN NOT NULL DEFAULT FALSE;
        -- Labels sent before keyed their page by a hash of its address, which reports can't join: they stay as data,
        -- closed and unlinked.
        UPDATE report_labels SET settled = TRUE, contributor_id = NULL WHERE NOT settled;
        ALTER TABLE reports ADD COLUMN level SMALLINT CHECK (level BETWEEN 0 AND 4);
        ALTER TABLE reports ADD COLUMN shown_level SMALLINT CHECK (shown_level BETWEEN 0 AND 4);
        UPDATE reports SET level = CASE reason WHEN 'real_brand' THEN 0 WHEN 'scam' THEN 4 END,
            created_at = date_trunc('day', created_at);
        -- Each open report and each confirmation of it becomes an anonymous label of its page.
        INSERT INTO report_labels (page_key, anonymous, tier, shown_level, level, weight, created_day)
        SELECT r.page_key, TRUE, COALESCE(r.payload->>'tier', 'deep'), NULL, r.level, 0.2, r.created_at::date
        FROM reports r JOIN report_votes v ON v.report_id = r.id;
        ALTER TABLE reports DROP COLUMN account;
        DROP TABLE report_votes, report_quota;
        ALTER TABLE labelled_pages ADD COLUMN level SMALLINT CHECK (level BETWEEN 0 AND 4);
        UPDATE labelled_pages SET level = CASE label WHEN 'legit' THEN 0 WHEN 'scam' THEN 4 END;
        """,
    ),
    (
        43,
        "LLM spend per month; shoppers' free checks off passes",
        """
        -- The LLM spend a calendar month (UTC), in micro-euros (unfret.spend): one number a month, nothing about a
        -- page, a caller or a model. Free deep checks pause once it reaches the ceiling.
        CREATE TABLE llm_spend (
            month      TEXT PRIMARY KEY CHECK (month ~ '^[0-9]{4}-[0-9]{2}$'),
            micro_eur  BIGINT NOT NULL DEFAULT 0 CHECK (micro_eur >= 0)
        );
        -- Shoppers' deep checks are free without a pass now: a pass's own free checks are a developer pass's only.
        UPDATE api_keys SET free_checks = 0 WHERE NOT developer AND free_checks <> 0;
        DELETE FROM usage_counters WHERE name = 'free_checks';
        """,
    ),
    (
        44,
        "a report's comment",
        """
        -- The shopper's own words with a "Wrong result?" report, scrubbed of personal details like page text
        -- (unfret.reports.scrub), for the reviewer. Nothing about who wrote it.
        ALTER TABLE report_labels ADD COLUMN comment TEXT CHECK (length(comment) <= 600);
        """,
    ),
    (
        45,
        "the free pool, a day at a time",
        """
        -- The free LLM budget is a pool (unfret.spend): each UTC day adds its base, donations go in by hand, all free
        -- LLM spend draws from it. One row; the spend a UTC day (free and paid, and how many free deep checks ran);
        -- the donations' ledger: amount, day, note, nothing about who gave. The month's spend is gone.
        CREATE TABLE free_pool (
            id                 SMALLINT PRIMARY KEY CHECK (id = 1),
            base_micro_eur     BIGINT NOT NULL,
            donated_micro_eur  BIGINT NOT NULL DEFAULT 0,
            credited_day       DATE NOT NULL
        );
        CREATE TABLE llm_spend_days (
            day             DATE PRIMARY KEY,
            free_micro_eur  BIGINT NOT NULL DEFAULT 0 CHECK (free_micro_eur >= 0),
            paid_micro_eur  BIGINT NOT NULL DEFAULT 0 CHECK (paid_micro_eur >= 0),
            free_checks     INTEGER NOT NULL DEFAULT 0 CHECK (free_checks >= 0)
        );
        CREATE TABLE free_pool_donations (
            id        SERIAL PRIMARY KEY,
            day       DATE NOT NULL,
            micro_eur BIGINT NOT NULL CHECK (micro_eur > 0),
            note      TEXT NOT NULL DEFAULT '' CHECK (length(note) <= 200)
        );
        DROP TABLE llm_spend;
        """,
    ),
    (
        46,
        "live stats: checks a day, nicknames reviewed",
        """
        -- Checks that answered, a number a UTC day and tier in usage_counters ('checks_quick' / 'checks_deep', period
        -- 'YYYY-MM-DD'; unfret.usage), for the public /live page: nothing else, kept for good. Filled from the usage
        -- events already recorded.
        INSERT INTO usage_counters (name, period, count)
        SELECT 'checks_' || (attrs->>'tier'), to_char((at AT TIME ZONE 'UTC')::date, 'YYYY-MM-DD'), COUNT(*)
        FROM usage_events
        WHERE kind = 'check' AND attrs->>'outcome' = 'ok' AND attrs->>'tier' IN ('quick', 'deep')
        GROUP BY 1, 2
        ON CONFLICT (name, period) DO UPDATE SET count = usage_counters.count + EXCLUDED.count;
        -- A leaderboard nickname shows on /live only once the operator approved it; a new or changed one is pending.
        ALTER TABLE contributors ADD COLUMN handle_review TEXT NOT NULL DEFAULT 'pending'
            CHECK (handle_review IN ('pending', 'approved', 'rejected'));
        """,
    ),
    (
        47,
        "scarcity claims",
        """
        -- A shop page's "only N left" count per product and day (unfret.scarcity_store): a hash of the shop's domain
        -- and the product, the day and the count, with where it was seen and how many sources reported it. No URL,
        -- caller, pass, IP address or time of day. Kept 90 days.
        CREATE TABLE scarcity_claims (
            product_key BYTEA NOT NULL CHECK (length(product_key) = 32),
            day         DATE NOT NULL,
            count       SMALLINT NOT NULL CHECK (count BETWEEN 1 AND 99),
            provenance  SMALLINT NOT NULL DEFAULT 9,
            sources     SMALLINT NOT NULL DEFAULT 0 CHECK (sources >= 0),
            PRIMARY KEY (product_key, day, count)
        );
        CREATE INDEX scarcity_claims_day_idx ON scarcity_claims (day);
        """,
    ),
    (
        48,
        "the free pool as one pot, its top-ups in a ledger",
        """
        -- The free pool is one pot (unfret.spend): the developer's daily top-up, max(0, min(base, 30 x base - pot)),
        -- and donations go into it, all free LLM spend draws from it. day_funds_micro_eur is the pot at the start of
        -- the UTC day plus the day's donations, what the day's limit is computed on. The old base and donated parts
        -- add up to the pot; their columns stay (unused, defaulting to 0) so a container still on the old code keeps
        -- working during a deploy, and go in a later migration.
        ALTER TABLE free_pool ADD COLUMN micro_eur BIGINT, ADD COLUMN day_funds_micro_eur BIGINT;
        UPDATE free_pool p SET micro_eur = p.base_micro_eur + p.donated_micro_eur,
            day_funds_micro_eur = p.base_micro_eur + p.donated_micro_eur
                + COALESCE((SELECT d.free_micro_eur FROM llm_spend_days d WHERE d.day = p.credited_day), 0);
        ALTER TABLE free_pool ALTER COLUMN micro_eur SET NOT NULL, ALTER COLUMN day_funds_micro_eur SET NOT NULL,
            ALTER COLUMN base_micro_eur SET DEFAULT 0;
        -- The developer's top-ups, one row a UTC day (none once the pot holds the target): apart from the donations.
        CREATE TABLE free_pool_topups (
            day       DATE PRIMARY KEY,
            micro_eur BIGINT NOT NULL CHECK (micro_eur > 0)
        );
        """,
    ),
    (
        49,
        "the B2B service's schema and access role",
        """
        -- The B2B service (kroshtan/unfret_b2b: keys, top-ups, x402, OAuth) shares this database during the split.
        -- It gets its own schema for its own migration track, and a group role with rights on the tables it owns,
        -- which stay in public until the engine's copy of that code is gone (then they move with SET SCHEMA b2b).
        -- The role can't log in; a login role per environment, unfret_b2b, is made a member by hand with a password
        -- from that environment's secret store (README, "The B2B service's database role"). Of the engine's
        -- tables it may only add usage events and counters, which it records for its own checks.
        CREATE SCHEMA IF NOT EXISTS b2b;
        DO $$
        DECLARE
            name TEXT;
            seq TEXT;
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'unfret_b2b_access') THEN
                CREATE ROLE unfret_b2b_access NOLOGIN;
            END IF;
            FOREACH name IN ARRAY ARRAY[
                'api_keys', 'wallets', 'scan_cursor', 'fiat_checkouts', 'fiat_payments', 'vat_quotes',
                'crypto_sales', 'x402_audit_cursor', 'x402_audit_flags', 'oauth_clients', 'oauth_codes',
                'oauth_grants', 'oauth_spent_refresh', 'affiliates', 'affiliate_passes', 'affiliate_earnings',
                'affiliate_payouts', 'affiliate_reversals'
            ] LOOP
                IF to_regclass('public.' || name) IS NOT NULL THEN
                    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.%I TO unfret_b2b_access', name);
                    FOR seq IN
                        SELECT s.relname FROM pg_class s
                        JOIN pg_depend d ON d.objid = s.oid AND d.deptype IN ('a', 'i')
                        JOIN pg_class t ON t.oid = d.refobjid
                        WHERE s.relkind = 'S' AND t.relname = name AND t.relnamespace = 'public'::regnamespace
                    LOOP
                        EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE public.%I TO unfret_b2b_access', seq);
                    END LOOP;
                END IF;
            END LOOP;
        END
        $$;
        GRANT USAGE ON SCHEMA public TO unfret_b2b_access;
        GRANT SELECT, INSERT, UPDATE ON usage_counters TO unfret_b2b_access;
        GRANT INSERT ON usage_events TO unfret_b2b_access;
        GRANT USAGE, SELECT ON SEQUENCE usage_events_id_seq TO unfret_b2b_access;
        GRANT USAGE, CREATE ON SCHEMA b2b TO unfret_b2b_access;
        """,
    ),
    (
        50,
        "the legacy pass lookup for older store clients",
        """
        -- The engine no longer has the passes' code (the B2B service, unfret_b2b, owns them), but older store
        -- clients still send a pass for their free deep checks and their reports. This view is all the engine
        -- reads of them (unfret.legacy_passes): a pass's id and the SHA-256 of its key, nothing about balances,
        -- purchases or anything else. It follows api_keys when that table moves into schema b2b.
        CREATE VIEW b2b.legacy_pass_hashes AS SELECT id, key_hash FROM api_keys;
        """,
    ),
    (
        51,
        "the B2B service's tables move into its schema",
        """
        -- The engine no longer has the B2B code (migration 50's release): the tables it owned move into schema b2b,
        -- owned by unfret_b2b_access (so the B2B service's own migrations may change them), with their rights and
        -- indexes. The legacy pass view (b2b.legacy_pass_hashes) and the stats views follow them. The engine keeps
        -- SELECT on the view only; the tables' other rights for roles other than their owner go.
        DO $$
        DECLARE
            name TEXT;
        BEGIN
            FOREACH name IN ARRAY ARRAY[
                'api_keys', 'wallets', 'scan_cursor', 'fiat_checkouts', 'fiat_payments', 'vat_quotes',
                'crypto_sales', 'x402_audit_cursor', 'x402_audit_flags', 'oauth_clients', 'oauth_codes',
                'oauth_grants', 'oauth_spent_refresh', 'affiliates', 'affiliate_passes', 'affiliate_earnings',
                'affiliate_payouts', 'affiliate_reversals'
            ] LOOP
                IF to_regclass('public.' || name) IS NOT NULL THEN
                    EXECUTE format('ALTER TABLE public.%I SET SCHEMA b2b', name);
                    EXECUTE format('ALTER TABLE b2b.%I OWNER TO unfret_b2b_access', name);
                END IF;
            END LOOP;
        END
        $$;
        ALTER VIEW b2b.legacy_pass_hashes OWNER TO unfret_b2b_access;
        REVOKE ALL ON SCHEMA b2b FROM PUBLIC;
        GRANT USAGE, CREATE ON SCHEMA b2b TO unfret_b2b_access;
        """,
    ),
]


async def migrate(pool: asyncpg.Pool, migrations: list[tuple[int, str, str]] = MIGRATIONS) -> list[int]:
    """
    Apply every migration that hasn't been applied yet.

    :param pool: The connection pool.
    :param migrations: ``(version, name, sql)`` in ascending version order.
    :return: The versions applied by this call.
    """
    applied_now: list[int] = []
    async with pool.acquire() as conn:
        await conn.execute("SELECT pg_advisory_lock($1)", _LOCK_ID)
        try:
            await conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
            )
            done = {r["version"] for r in await conn.fetch("SELECT version FROM schema_migrations")}
            for version, name, sql in migrations:
                if version in done:
                    continue
                async with conn.transaction():
                    await conn.execute(sql)
                    await conn.execute("INSERT INTO schema_migrations (version, name) VALUES ($1, $2)", version, name)
                logger.info("migration_applied", version=version, name=name)
                applied_now.append(version)
        finally:
            await conn.execute("SELECT pg_advisory_unlock($1)", _LOCK_ID)
    return applied_now
