from decimal import Decimal
from typing import Any, Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Service configuration, read from ``UNFRET_``-prefixed environment variables or a git-ignored ``.env``.

    Secrets default to empty so the app can be imported (e.g. in tests) without them; each feature that needs
    one fails closed while it is unset.
    """

    model_config = SettingsConfigDict(env_prefix="UNFRET_", env_file=".env", extra="ignore")

    # LLM: any OpenAI-compatible chat completions API (Scaleway Generative APIs by default; config/deploy.*.yml set
    # the provider each environment uses). Every model below (llm_model, claim_audit_model, photo_claims_model,
    # report_second_opinion_model) is a model name at this one provider.
    llm_api_key: SecretStr = SecretStr("")
    llm_base_url: str = "https://api.scaleway.ai/v1"
    llm_model: str = "mistral-small-3.2-24b-instruct-2506"
    # Sent as the OpenAI "reasoning_effort" with llm_model's calls: "none" stops a model that reasons by default
    # (GLM-5.3 Flash) from thinking before every short answer; "": not sent (the model's default).
    llm_reasoning_effort: str = ""
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 1
    # The judge's LLM writes a headline from the band's reasons. Off by default: the card's headline is the risk
    # level's own sentence (unfret.card.follow_level), which replaces it on every result, so the call only cost money.
    llm_explanations: bool = False
    # Embeddings for review/title similarity. "remote": embedding_model at an OpenAI-compatible endpoint,
    # embedding_base_url and embedding_api_key (empty: llm_base_url and llm_api_key). "local": a small multilingual
    # model run in-process on the CPU (unfret.text_embeddings; nothing leaves the server), from text_model_path
    # (`python -m unfret.text_embeddings <path>` downloads it; the container image doesn't carry it).
    embedding_provider: Literal["local", "remote"] = "remote"
    embedding_model: str = "bge-multilingual-gemma2"
    embedding_base_url: str = ""
    text_model_path: str = "models/multilingual-e5-small-int8.onnx"
    text_model_threads: int = Field(default=1, ge=1, le=8)
    embedding_api_key: SecretStr = SecretStr("")
    # At most this many LLM/embedding calls in flight per process; a rate-limited (429) call is retried after a
    # jittered exponential backoff (base seconds), up to llm_max_retries times (as are dropped connections, 5xx).
    llm_max_concurrency: int = Field(default=8, ge=1)
    llm_backoff_base_s: float = Field(default=1.0, ge=0)

    # Analysis limits
    max_page_bytes: int = 2 * 1024 * 1024
    skill_timeout_s: float = 45.0
    # One attempt of the content read (the page text's LLM call). It normally answers in 2-14 s, but now and then the
    # model gets lost in its JSON and writes whitespace until it is cut off; the attempt is abandoned after this and
    # tried once more (llm_max_retries), so two attempts and the backoff between them fit within skill_timeout_s
    # instead of one runaway using it all up and degrading the assessment.
    content_attempt_timeout_s: float = Field(default=20.0, gt=0)
    # One attempt of every other LLM call: the classification (one or two calls), the triage's question, the headline,
    # the LLM judge (without a scorer) and the review embeddings. Each asks for a short answer (a page type, a yes/no,
    # one sentence) and normally takes a few seconds (the headline 4-8 s on dev); a runaway attempt is abandoned and
    # tried once more, so two attempts and the backoff fit within skill_timeout_s, and within analysis_timeout_s
    # alongside a skill round that runs to its own limit.
    llm_attempt_timeout_s: float = Field(default=15.0, gt=0)
    analysis_timeout_s: float = 90.0
    # The claim audit (unfret.graph.skills.claim_audit), deep checks only: every checkable claim on a product page
    # (specs, counts, materials, certifications, origin, reference prices) and the ones that clearly don't add up, read
    # by a stronger model than llm_model from the same OpenAI-compatible provider. Off: the skill reports nothing and
    # costs nothing. A problem the model is less sure of (0-1) than claim_audit_min_confidence is dropped. One attempt
    # may take claim_audit_attempt_timeout_s and is tried once more (llm_max_retries) within skill_timeout_s. The
    # prices (euros per million tokens, the provider's list prices for the model) are only for the cost it logs.
    # The level judge (unfret.level_judge): the claim audit's model sets the overall risk level of a deep check from
    # the page, the findings, the scorer's risk and a few labelled examples (a private JSON-lines file, mounted like
    # the scorer). Off: the level is the band translated (unfret.levels.from_band). Any failure keeps that.
    # On, it runs only when the classifier is unsure or disagrees with the findings (unfret.level_judge.gate): the
    # scorer's confidence is below level_judge_below_confidence (0.5: the judge ran on 56% of 32 corpus pages), or the
    # most serious level a finding that fired points at is level_judge_disagreement_levels or more above the
    # classifier's level. A page without a scorer (peer-to-peer ads, service providers) counts as unsure.
    level_judge: bool = False
    # "gated": the judge runs only when the gate above lets it; "always": on every complete deep check, the
    # classifier's risk a hint in its prompt (the plan's judge-always; the gate's reason is still given when it fires).
    level_judge_mode: Literal["gated", "always"] = "gated"
    # Findings' strength (unfret.levels.FINDING_LEVELS, strength_on): a weak finding (a brand-new domain, no imprint)
    # bears out its level only next to a strong one or a scorer sure the page is bad; combining to level 4 needs a
    # strong finding; the level judge sees strengths (prompt level-judge-v6). Off: every finding bears out its level,
    # the combining step, the judge's prompt (level-judge-v6-no-strength) and gate, and the card's marks are as before
    # strengths.
    # Production keeps it off until the retrain settles the "no supported finding" fallback (config/deploy.*.yml).
    finding_strength: bool = True
    level_judge_below_confidence: float = Field(default=0.5, ge=0, le=1)
    level_judge_disagreement_levels: int = Field(default=2, ge=1, le=4)
    level_judge_examples_path: str | None = None
    # The judge's whole answer, its one retry included, within this many seconds; past it the band's level stands.
    level_judge_timeout_s: float = Field(default=30.0, gt=0)
    claim_audit: bool = True
    claim_audit_model: str = "glm-5.3"
    claim_audit_min_confidence: float = Field(default=0.85, ge=0, le=1)
    claim_audit_attempt_timeout_s: float = Field(default=20.0, gt=0)
    claim_audit_max_output_tokens: int = Field(default=3_000, ge=256)
    # Sent as the OpenAI "reasoning_effort" for a model that reasons before it answers: "none" (GLM-5.3 then answers
    # in 1-5 s, as well on the measured pages as with its reasoning); "": the model's default.
    claim_audit_reasoning_effort: str = "none"
    # The variant check (unfret.graph.skills.variant_check), deep checks only: whether a listing's options are one
    # product or different products grouped as its sizes, and whether the price shown is a different item's. One call
    # to the claim audit's model, only for pages whose options aren't plainly sizes, amounts and colours; a grouping
    # the model is less sure of than variant_check_min_confidence is dropped. Off: it reports nothing, costs nothing.
    variant_check: bool = True
    variant_check_min_confidence: float = Field(default=0.85, ge=0, le=1)
    claim_audit_input_eur_per_mtok: Decimal = Field(default=Decimal("1.80"), ge=0)
    claim_audit_output_eur_per_mtok: Decimal = Field(default=Decimal("5.50"), ge=0)
    # On a web shop's own site, the claim audit also reads the shop's returns, shipping, about and contact pages (at
    # most four, unfret.shop_pages) and holds the claims against them; off reads the product page only.
    claim_audit_shop_pages: bool = True
    # Pages the server fetches per account per minute for requests that send only a URL (the web link checker);
    # a page it can't read is free, so this bounds the free fetches.
    analyze_fetch_per_minute: int = Field(default=10, ge=1)
    # Attempts (including the first) for graph nodes that call the LLM or fetch outside data, when they fail with a
    # transient error (dropped connection, provider 5xx, rate limit): LangGraph's RetryPolicy. 1 turns retries off.
    graph_retry_attempts: int = Field(default=2, ge=1, le=5)

    # Leave the text a page hides from people (unfret.hidden_html: display:none, a 1px font, text in the background's
    # colour, …) out of everything the AI reads (content read, classifier, claim audit, variant check, level judge)
    # and out of the text signals (imprint, VAT number, fees, stock). The injection check still reads it. Off: as
    # before. Dev turns it on; production keeps it off while its scorer is the one trained on reads that saw hidden
    # text (config/deploy.*.yml).
    strip_hidden_text: bool = False

    # The page classes beyond product pages: peer-to-peer listings (Marktplaats, Vinted, eBay private sellers),
    # service providers on a platform (Werkspot, Thumbtack) and service companies' own sites. Off: classification
    # behaves exactly as before, and those pages are treated as they always were (as a product page, or not analysed).
    # Dev and production turn it on (config/deploy.*.yml).
    expansion_classes: bool = False

    # Shopper verdict bands (0–100 reliability score): reliable ≥ this, concerns ≥, careful ≥, else junk_or_scam
    verdict_reliable_min: int = 80
    verdict_concerns_min: int = 50
    verdict_careful_min: int = 25
    # Below this scorer confidence, a page whose only reasons are things missing from it (no imprint, no return
    # policy, …) is shown as "concerns", never "careful" or worse (0 turns this off)
    verdict_absence_only_min_confidence: float = Field(default=0.2, ge=0, le=1)
    # "Serious concerns" (junk_or_scam) only when the scorer is at least this sure (its ``confidence``, 0–1); below it
    # a page scored as junk_or_scam is shown as "Think twice" (careful), still a warning. One per scorer, since their
    # confidences differ: the deep tier's and the quick tier's (model-quick.json). 0 turns the rule off. Set where
    # "Serious concerns" is right more often, not less (corpus replay with URLs, all 1,582 product pages: deep 0.937
    # → 0.947, legit pages called "Serious concerns" 25 → 15; quick, its scorer on the same pages' features, 0.717 →
    # 0.950, 26 → 1). See shopper.build.
    verdict_serious_min_confidence: float = Field(default=0.6, ge=0, le=1)
    verdict_serious_min_confidence_quick: float = Field(default=0.7, ge=0, le=1)
    # An LLM judgement (0–1) this strong is shown to the shopper as a reason, whatever its model weight
    verdict_llm_signal_min: float = 0.6
    # Tell the content read which policy pages a shop's page links to (returns, contact, …): its text has the footer
    # stripped. Off until measured: it changes the prompt (every recorded eval response for those pages misses) and
    # the meaning of content.missing_trust_info, which the shipped scorer was trained on without it.
    content_policy_links: bool = False
    # The content read's prompt (unfret.graph.skills.content.PROMPTS): v2 lists only claims that can't be true as
    # implausible (not product features, spec ranges, warranty terms or sales talk) and only text written to an AI
    # assessing the page as addressing one (not a shop's own AI assistant). Production keeps v1 until the scorer is
    # retrained on v2's reads (config/deploy.production.yml).
    content_prompt: Literal["content-v1", "content-v2"] = "content-v2"

    # Outbound lookups about the shop (RDAP, certificate transparency, EU VIES). Off in offline evaluation, where
    # today's registry data says nothing about a page captured years ago.
    network_lookups: bool = True
    rdap_bootstrap_url: str = "https://rdap.org/domain/"
    crtsh_url: str = "https://crt.sh/"
    vies_url: str = "https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number"
    # The deep check's look at a shop's earlier copies in the web archives (unfret.graph.skills.domain_history):
    # only when its address is old and the page already looks doubtful. Off: the triage never plans it, and no
    # archive is asked for an address's first copy either.
    domain_history: bool = True
    # Common Crawl first (unfret.graph.skills.common_crawl): its per-crawl index and its WARC files. Its servers are
    # shared by everyone: at most this many requests a minute per process (index and data together; a look takes up
    # to seven), and none for this long after a 403, 429 or 503 ("slow down").
    commoncrawl_index_url: str = "https://index.commoncrawl.org"
    commoncrawl_data_url: str = "https://data.commoncrawl.org"
    commoncrawl_per_minute: int = Field(default=20, ge=1)
    commoncrawl_pause_s: float = Field(default=600.0, ge=0)
    # The Internet Archive only when Common Crawl has no usable copy. It blocks clients that ask too often: at most
    # this many requests a minute and a UTC day per process (a look takes up to four; 0 a day: never asked), and none
    # for this long after it refused a connection or said "too many requests".
    wayback_url: str = "https://web.archive.org"
    wayback_per_minute: int = Field(default=3, ge=1)
    wayback_daily_cap: int = Field(default=100, ge=0)
    wayback_pause_s: float = Field(default=900.0, ge=0)

    # Anonymous price observations (unfret.price_store): today's price of every analysed product page (by its public
    # product ID, or else by the page), kept 90 days. The "was price never charged" check needs this many days of
    # observations.
    price_observations: bool = True
    price_history_min_days: int = Field(default=30, ge=1)
    # Anonymous low-stock claims (unfret.scarcity_store): the "only N left" count of every analysed shop page that
    # makes one, per product page and day, kept 90 days, to see whether it ever changes.
    scarcity_observations: bool = True
    # The "was" price history (unfret.was_price): the distinct days a page must have been seen before it says the
    # "was" price was never the price (over price_history_min_days or more), and the span a discount must have been
    # shown on (nearly) every day seen before it counts as one that never ends.
    was_price_min_days: int = Field(default=5, ge=2)
    discount_always_on_days: int = Field(default=45, ge=1)
    # Shop fingerprints (unfret.shop_store): facts about web shops seen by analyses, to link shops of one operator.
    # Contacts are stored as keyed hashes with this key (derived from the session secret when empty; without
    # either, contacts aren't stored).
    fingerprints: bool = True
    # Guardrails for those stores (unfret.observations). A photo, price or review fingerprint seen only in content
    # a client supplied, or only by quick checks of such content, counts in a verdict once observation_min_sources
    # independent sources (a pass and a network; counted in memory, per day, as salted hashes: nothing links a pass
    # to a page) reported the same; one from a page Unfret fetched itself counts at once. Each visitor network
    # records from at most observation_pages_per_network_per_day quick checks or client-supplied pages a day (in
    # memory); past it a check answers as always and records nothing. After a quick check has answered, the page's
    # photo, price and reviews are recorded in the background, at most quick_record_queue pages at a time (more are
    # skipped), with the photo check's own size and time limits.
    observation_min_sources: int = Field(default=3, ge=1, le=1000)
    observation_pages_per_network_per_day: int = Field(default=300, ge=0)
    quick_record_queue: int = Field(default=16, ge=0, le=1000)
    # Unfret's own image index (unfret.image_index): the embedding model file and its CPU threads; the photo
    # check is off while the file is missing (`python -m unfret.image_index <path>` downloads it).
    image_model_path: str = "models/dinov2-small-int8.onnx"
    # The feature scorer (unfret.scoring): a trained artifact of your own instead of the open baseline this
    # repository ships (src/unfret/scoring/model.json, model-quick.json). Empty: the baseline. A path that is set but
    # doesn't hold a valid artifact stops the service at start-up rather than score with something else.
    model_path: str = ""
    model_quick_path: str = ""
    # The shop-template index (unfret.shop_templates): built from the private corpus (`make shop-templates`), so it
    # ships like a retrained scorer, mounted next to it (/app/private-model/shop_templates.json.gz), never in this
    # repository. Empty or missing: the clone-shop check's template part reports nothing.
    shop_templates_path: str = ""
    image_threads: int = Field(default=1, ge=1, le=8)
    # The photo check against the listing's own claims (unfret.graph.skills.photo_claims), deep checks only: when the
    # title or product data states a piece count ("52 pcs") or a size ("30 x 40 cm"), a vision-capable model from the
    # same OpenAI-compatible provider is asked plain questions about the first few product photos (how many of the
    # main items are visible, is there a person or object for scale); when the product is one whose photos may show
    # its result (a microscope, a dashcam, a hair serum), whether a photo shows a result it can't give. Off: the skill
    # reports nothing and costs nothing. The model is Scaleway's Mistral Small 3.2 by default (it reads images; the
    # same model as llm_model), one call per photo and question (at most photo_claims_max_images photos per question,
    # plus one contact sheet to choose them from a bigger gallery), each photo downscaled to photo_claims_image_px on
    # its longest side. The prices (euros per million tokens) are only for the cost the skill logs per check.
    photo_claims: bool = True
    photo_claims_model: str = "mistral-small-3.2-24b-instruct-2506"
    # As llm_reasoning_effort, for photo_claims_model ("": not sent).
    photo_claims_reasoning_effort: str = ""
    photo_claims_max_images: int = Field(default=3, ge=1, le=5)
    photo_claims_image_px: int = Field(default=768, ge=256, le=1536)
    # An answer the model gives with less confidence (0–1) than this is dropped.
    photo_claims_min_confidence: float = Field(default=0.8, ge=0, le=1)
    photo_claims_input_eur_per_mtok: Decimal = Field(default=Decimal("0.15"), ge=0)
    photo_claims_output_eur_per_mtok: Decimal = Field(default=Decimal("0.35"), ge=0)
    contact_hash_key: SecretStr = SecretStr("")

    # Expensive skill runs the triage may spend on one analysis.
    triage_max_expensive_runs: int = 2

    # Database
    postgres_uri: str = "postgresql://unfret:unfret@localhost:5432/unfret"

    # Signs the engine's tokens (deep-check challenges, report, label and share tokens) and checks the B2B service's
    # wallet sessions sent by older store clients (unfret.auth): the same secret as the B2B service's. Free deep checks
    # and reports are off (503) while it is empty.
    session_secret: SecretStr = SecretStr("")
    # Bearer token for the operator endpoints (/v1/admin/…) and the detailed readiness report; off while empty.
    admin_token: SecretStr = SecretStr("")
    # The engine's internal API (/internal/v1/*, unfret.routes.internal) for the B2B service in front of it: a bearer
    # token; off (404) while empty. Requests that came through the edge (CF-Connecting-IP or X-Edge-Peer) are refused.
    internal_token: SecretStr = SecretStr("")
    # Internal checks running at once (paid and developer checks), so they can't crowd out the shoppers' own; a check
    # waits up to internal_check_wait_s for a slot, then gets 503 ENGINE_BUSY.
    internal_max_concurrent_checks: int = 4
    internal_check_wait_s: float = 10.0
    # The price of a deep check over x402, as a quick result's suggestion of a deep check says it (the B2B service's
    # price list is the reference; integer micro-dollars).
    price_per_check_usd: Decimal = Field(default=Decimal("0.10"), gt=0, decimal_places=6)
    # Free checks for shoppers (unfret.routes.analyze, unfret.deep_pow, unfret.spend). Quick checks (rules only, no
    # LLM) and deep checks are free for everyone, with no pass and nothing that names the caller. A free deep check
    # costs the client a proof of work: deep_pow_bits leading zero bits of SHA-256 (each bit doubles the work), a
    # challenge valid for deep_pow_ttl_s and used once. At most free_deep_checks_per_ip_per_hour per visitor network
    # and quick_checks_per_minute quick checks, and challenges_per_ip_per_10_minutes challenges (all in memory, salted
    # hashes; no edge in front of the server limits anything).
    # The free pool (unfret.spend) pays for all free LLM work. The spend is metered from the provider's token counts
    # at llm_prices_eur_per_mtok ("model=input/output" in euros per million tokens, comma-separated); a model not
    # listed costs llm_price_unlisted_eur_per_mtok.
    deep_pow_bits: int = Field(default=20, ge=1, le=32)
    deep_pow_ttl_s: int = Field(default=300, ge=30)
    free_deep_checks_per_ip_per_hour: int = Field(default=30, ge=1)
    challenges_per_ip_per_10_minutes: int = Field(default=60, ge=1)
    # Older store clients (the extension and the Android app before the free-check versions) send a pass with every
    # check and solve no challenge. Their deep check runs as a free one all the same (the pass pays nothing and is not
    # tied to the check), at most legacy_pass_free_deep_per_hour per pass (in memory, hashed) and within the network's
    # limit above; GET /v1/credits shows what is left of that hour as free checks, so those clients offer deep checks.
    legacy_pass_free_deep_per_hour: int = Field(default=10, ge=0)
    # The free pool (unfret.spend): one pot, the developer's daily top-ups and donations (in by hand) together. At each
    # 00:00 UTC rollover the pot gets max(0, min(base, target - pot)), base free_pool_daily_base_eur and target
    # free_pool_target_days days' worth of it (€90): the top-up stops by itself while donations hold the pot at the
    # target. A day may spend max(free_pool_daily_max_multiple × base, funds ÷ free_pool_limit_divisor), never more
    # than the funds (the pot at the day's start plus the day's donations): €9 up to €90, then a tenth. All free LLM
    # spend draws from it (shoppers' and developer passes' free deep checks, background work); paid spend never does.
    # Empty pot or the day's limit spent: free deep checks pause until 00:00 UTC.
    free_pool_daily_base_eur: Decimal = Field(default=Decimal(3), ge=0, decimal_places=2)
    free_pool_daily_max_multiple: int = Field(default=3, ge=1)
    free_pool_target_days: int = Field(default=30, ge=1)
    free_pool_limit_divisor: int = Field(default=10, ge=1)
    llm_prices_eur_per_mtok: str = "mistral-small-3.2-24b-instruct-2506=0.15/0.35,glm-5.3=1.80/5.50"
    llm_price_unlisted_eur_per_mtok: str = "2.00/6.00"
    # Where "Support Unfret" goes: /donate redirects here (Mutual Made's donate page in production; it may change, so
    # clients only ever link to /donate). Empty: /donate says donations aren't open. Donations buy nothing: no
    # checks, no perks.
    donate_url: str = ""
    # The estimated cost of a free deep check, until enough have run to measure it (unfret.spend).
    free_check_cost_eur: Decimal = Field(default=Decimal("0.005"), gt=0, decimal_places=6)
    # The cost of a free deep check as said in public: /v1/pricing's free.deep_checks_left_today (and /live) is the
    # euros the pool and the day's limit still allow ÷ this (€3 → 100), never the measured average.
    public_cost_per_check_eur: Decimal = Field(default=Decimal("0.03"), gt=0, decimal_places=4)
    quick_checks_per_minute: int = Field(default=10, ge=1)

    # Reports of wrong results ("this is wrong", POST /v1/reports). A report can be made within report_window_s of
    # the check, reports_per_month per pass, wallet or API key. Reports pay nothing. A labelled page counts as a
    # training sample when its score was at least report_training_gap points on the wrong side of the label's zone
    # (legit >= 70, junk/scam <= 40).
    reports_per_month: int = Field(default=15, ge=1)
    report_window_s: int = 7 * 24 * 3600
    report_expiry_days: int = 30
    report_known_days: int = 90
    report_training_gap: int = 10
    # Open items in the review queue. When it is full, a new report takes the place of the open item worth least
    # (unfret.reports.value: how far the reporter says the score is off, pages and shops not labelled yet,
    # confirmations), if it is worth more; otherwise it is refused (QUEUE_FULL).
    report_queue_cap: int = Field(default=1000, ge=1)
    # The second opinion (unfret.reports.second_opinion): one call to this model per queued report proposes a label
    # for the operator to confirm or overrule; never a label by itself. A different model from llm_model, or it only
    # grades itself. At most report_second_opinions_per_day calls per UTC day; past it, items wait for the next day
    # (or for a person). Empty model: off.
    report_second_opinion_model: str = "qwen3.5-397b-a17b"
    report_second_opinions_per_day: int = Field(default=200, ge=0)
    report_second_opinion_timeout_s: float = Field(default=120.0, gt=0)
    # Reports ("Wrong result?", both endpoints) per visitor network a day (in memory, salted hashes, never stored), so
    # one network can't use up the day's anonymous reports or second opinions on its own.
    reports_per_network_per_day: int = Field(default=30, ge=0)

    # Shared results ("Share this result", POST /v1/shares). A result's share_token can be used for
    # share_token_ttl_s after the check; a shared result stays up share_days. At most shares_per_visitor_per_day per
    # visitor network (in memory) and shares_daily_cap in total per UTC day.
    share_token_ttl_s: int = 7 * 24 * 3600
    share_days: int = 90
    shares_per_visitor_per_day: int = 20
    shares_daily_cap: int = 1000

    # Labels from the product (unfret.crowd): a result's label token is good for crowd_label_token_ttl_s. Anonymous
    # labels weigh crowd_anonymous_weight and count only where another agrees, at most crowd_anonymous_daily_cap a day
    # in all; a contributor key is on probation (crowd_new_key_weight) until crowd_probation_settled of its labels
    # settled, then weighs its reputation (up crowd_reputation_up per agreement, down crowd_reputation_down per
    # disagreement, at most crowd_max_reputation; under crowd_mute_reputation its labels weigh nothing), with
    # crowd_key_daily_labels a day. A page settles at crowd_settle_weight; a burst over crowd_burst_labels a day that
    # lowers the level is held for a person. Links to contributors go after crowd_link_days, open labels after
    # crowd_open_days.
    crowd_labels: bool = True
    crowd_label_token_ttl_s: int = Field(default=7 * 24 * 3600, ge=60)
    crowd_anonymous_weight: float = Field(default=0.2, ge=0)
    crowd_anonymous_daily_cap: int = Field(default=5_000, ge=0)
    crowd_new_key_weight: float = Field(default=0.5, ge=0)
    crowd_probation_settled: int = Field(default=5, ge=0)
    crowd_key_daily_labels: int = Field(default=50, ge=1)
    crowd_reputation_up: float = Field(default=0.05, ge=0)
    crowd_reputation_down: float = Field(default=0.15, ge=0)
    crowd_max_reputation: float = Field(default=3.0, ge=1)
    crowd_mute_reputation: float = Field(default=0.3, ge=0)
    crowd_settle_weight: float = Field(default=2.0, gt=0)
    crowd_burst_labels: int = Field(default=20, ge=2)
    crowd_link_days: int = Field(default=30, ge=1)
    crowd_open_days: int = Field(default=180, ge=1)

    # Requests from shop owners and sellers (POST /v1/objections, the /objection page): at most
    # objections_per_visitor_per_day per visitor network (in memory) and objections_daily_cap in total per UTC day; an
    # open request is deleted after objection_days at the latest (the operator deletes it once handled).
    objections_per_visitor_per_day: int = Field(default=5, ge=1)
    objections_daily_cap: int = Field(default=200, ge=1)
    objection_days: int = Field(default=90, ge=1)

    # Anonymous usage events (unfret.usage): a time, a kind and coarse enums, nothing that names a person, a pass or a
    # page. Off: nothing is recorded. Deleted after usage_events_retention_days, with the uptime probes.
    usage_events_enabled: bool = True
    usage_events_retention_days: int = Field(default=400, ge=1)

    # The public live stats (/live, GET /v1/stats/live; unfret.live_stats): this month's donations (the free pool's
    # ledger) against live_funding_goal_eur, and the free pool, shown as checks at public_cost_per_check_eur each
    # (the same count as /v1/pricing's free.deep_checks_left_today).
    # The goal: €90 a month is the developer's €3 a day, so at the goal donations carry the free checks (and keep the
    # pot at the target, where the daily top-up stops).
    live_funding_goal_eur: float = Field(default=90.0, gt=0)

    # /terms shows a visible "draft" note at the top, for a new version of the terms that isn't approved yet.
    terms_draft: bool = False

    public_base_url: str = "https://unfret.net"
    # /android also offers Unfret Dev, the Android app's test build of main (unfret.android_dev). On in dev only
    # (config/deploy.dev.yml); production never shows it.
    android_dev_builds: bool = False
    # Links the link checker (/check) offers to try, as [label, address] pairs (an address on this site may be a
    # path). The test shop first, then its sister shop and the clean shop: three verdicts, no real shop.
    check_examples: list[tuple[str, str]] = [
        ("The Unfret test shop, with every trick Unfret catches", "/test-shop"),
        ("Its sister shop: the same product under another brand, for less", "/test-shop/sister-shop"),
        ("A made-up shop with none of the tricks, to compare", "/test-shop/clean-shop"),
    ]
    # Where the home page and /extension send people to install the extension, and the Android app's Play listing
    # (the package ID is the app's applicationId, net.unfret.android).
    play_store_url: str = "https://play.google.com/store/apps/details?id=net.unfret.android"
    chrome_store_url: str = "https://chromewebstore.google.com/detail/unfret/giiengbpechhnphignbicmlcbklmcpjo"
    firefox_store_url: str = "https://addons.mozilla.org/en-US/firefox/addon/unfret/"
    log_json: bool = True  # one JSON object per line (False: human-readable, for local development)
    # The commit the image was built from (the Dockerfile's GIT_SHA build argument), reported by /v1/health so a
    # deploy can tell which build is serving. Empty outside a built image.
    git_sha: str = ""
    # Optional add-ons (unfret.addons): every deep check collects the Environment, Ethics and Data facts (no LLM), and
    # a check that turns an add-on on gets its own level and may get a worse overall level. Off: none are collected
    # and turned-on add-ons have not enough data. The EU energy label is the one lookup per check (EPREL, only when the
    # page shows a registration number); off, it isn't looked up.
    addons: bool = True
    addons_eprel_lookup: bool = True
    addons_eprel_timeout_s: float = Field(default=5.0, gt=0)
    # A link to evidence near a green claim (a report, an LCA, a certificate): one cached request, through
    # fetch_public, to check it resolves and names the product (unfret.addons.green). Off: links back nothing.
    addons_evidence_lookup: bool = True
    # Data: a request that turns it on reads the shop's privacy policy (once per policy, cached a week) for selling or
    # sharing data for marketing and the company behind it (unfret.addons.policy). "llm" reads it with llm_model
    # (about EUR 0.0002 a read), "claims" with claim_audit_model (about EUR 0.003, fewer processors mistaken for
    # marketing partners). Off: the page's own facts only.
    addons_privacy_policy: bool = True
    addons_privacy_policy_model: Literal["claims", "llm"] = "llm"
    addons_privacy_policy_chars: int = Field(default=6_000, ge=1_000)
    # Environment and Ethics: a request that turns either on has llm_model read the page's product text for what is
    # sold (live animals by mail, invasive species, single-use goods, ...; unfret.addons.read), once per page text,
    # cached a week, at most addons_page_read_chars characters. Off: the page facts and official lists only.
    addons_page_read: bool = True
    addons_page_read_chars: int = Field(default=6_000, ge=1_000)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        """
        Refuse settings that contradict each other, at start-up.

        :return: The settings.
        :raises ValueError: Listing every contradiction found.
        """
        if self.analysis_price_usd_micros <= 0:
            raise ValueError("inconsistent settings: prices must be positive")
        return self

    @model_validator(mode="after")
    def _accounts_consistent(self) -> Self:
        """
        Refuse contradictory report, price and donation settings.

        :return: The settings.
        :raises ValueError: Listing every contradiction found.
        """
        problems = []
        if self.report_training_gap <= 0:
            problems.append("need 0 < report_training_gap")
        for name in ("llm_prices_eur_per_mtok", "llm_price_unlisted_eur_per_mtok"):
            value = getattr(self, name)
            pairs = value if name == "llm_prices_eur_per_mtok" else f"x={value}"
            for part in filter(None, (p.strip() for p in pairs.split(","))):
                model, _, price = part.partition("=")
                given, slash, taken = price.partition("/")
                try:
                    ok = bool(model.strip()) and bool(slash) and Decimal(given) >= 0 and Decimal(taken) >= 0
                except ArithmeticError:
                    ok = False
                if not ok:
                    problems.append(f"{name} must read like model=0.15/0.35 (euros per million tokens)")
                    break
        if self.donate_url and not self.donate_url.startswith("https://"):
            problems.append("donate_url must be an https:// address")
        if problems:
            raise ValueError("inconsistent settings: " + "; ".join(problems))
        return self

    def summary(self) -> dict[str, Any]:
        """
        What this instance runs with, for the start-up log: no secrets, only whether each is set.

        :return: A flat dict.
        """
        return {
            "sign_in": bool(self.session_secret.get_secret_value()),
            "admin_token": bool(self.admin_token.get_secret_value()),
            "internal_api": bool(self.internal_token.get_secret_value()),
            "usage_events": self.usage_events_enabled,
            "prices_usd_micros": {"deep": self.x402_price_deep_usd_micros},
        }

    @property
    def analysis_price_usd_micros(self) -> int:
        """
        The price of one check in micro-dollars: an analysis's cost in credits (from :attr:`price_per_check_usd`).

        :return: Micro-dollars.
        """
        return int(self.price_per_check_usd * 1_000_000)

    @property
    def x402_price_deep_usd_micros(self) -> int:
        """
        The x402 deep tier's price: one check (from :attr:`price_per_check_usd`).

        :return: Micro-dollars.
        """
        return self.analysis_price_usd_micros


settings = Settings()
