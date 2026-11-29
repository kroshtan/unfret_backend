# Unfret

[![CI](https://github.com/kroshtan/unfret_backend/actions/workflows/ci.yaml/badge.svg)](https://github.com/kroshtan/unfret_backend/actions/workflows/ci.yaml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.14](https://img.shields.io/badge/python-3.14-blue.svg)

![Unfret checking a test shop, with a fake countdown, a pre-ticked extra and an unbelievable discount](docs/demo.gif)

**Unfret is a free consumer protection tool for online shoppers.** It checks a product on a marketplace or web shop,
a second-hand ad or a tradesperson's website, and gives one risk level from 0 to 4 (higher is worse: pressure and
tricks, may cost more than it's worth, may not work as described, may not arrive or may not be safe) with the reasons
behind it. Shoppers check for free, with no account and no pass; developers and shopping agents pay for theirs
(a developer pass, or x402 per call). This
repository is the service behind it: the API, the website ([unfret.net](https://unfret.net), including the
[link checker](https://unfret.net/check)) and the MCP server for AI agents (remote at `/mcp`, and the local package in
[`mcp/`](mcp/)). The analysis is a
[LangGraph](https://github.com/langchain-ai/langgraph) pipeline of independent "skills" run in parallel; a small
trained model turns their features into a calibrated 0–100 score, and the findings set the risk level with its
reasons (the older four verdicts, Looks fine to Serious concerns, are still in the API while clients move over).

| | |
| --- | --- |
| Website | [unfret.net](https://unfret.net) · [check a link](https://unfret.net/check) · [developers and AI agents](https://unfret.net/developers) · [API reference](https://unfret.net/docs) |
| This repository | [git.kroshtan.com/kroshtan/unfret_backend](https://git.kroshtan.com/kroshtan/unfret_backend) (primary) · [GitHub mirror](https://github.com/kroshtan/unfret_backend) |
| Browser extension | [git.kroshtan.com/kroshtan/unfret_extension](https://git.kroshtan.com/kroshtan/unfret_extension) · [GitHub mirror](https://github.com/kroshtan/unfret_extension) · [Chrome Web Store](https://chromewebstore.google.com/detail/unfret/giiengbpechhnphignbicmlcbklmcpjo) |
| Android app | [git.kroshtan.com/kroshtan/unfret_android](https://git.kroshtan.com/kroshtan/unfret_android) · [GitHub mirror](https://github.com/kroshtan/unfret_android) |

> **Project status: live, run by one person.** Unfret runs at [unfret.net](https://unfret.net) with the
> [Chrome extension](https://chromewebstore.google.com/detail/unfret/giiengbpechhnphignbicmlcbklmcpjo), free checks for
> shoppers (kept running by donations), and for developers prepaid checks (card via Polar, or USDC/SOL with a Solana
> wallet) and pay-per-check x402 on Solana and Base. It is a side project: no
> SLA, and scores are a signal, not a verdict (see [Limitations](#limitations-and-responsible-use)).

## How accurate it is

Measured on Unfret's labelled corpus of **1,762 product pages** (scam shops, junk and dropshipping, and legitimate
shops and listings, among them a golden set of well-known sellers' pages), each replayed through the analysis and
scored by the open model in this repository (the one a self-hosted server runs). **ROC AUC 0.917.**

| Verdict | Pages | Scam or junk among them |
| --- | --- | --- |
| Serious concerns | 278 | 96% |
| Think twice | 415 | 83% |
| Worth a look | 430 | 44% |
| Looks fine | 629 | 5% |

Think twice or Serious concerns catches 73% of the scam and junk pages, and 9% of the legitimate pages get one
(false alarms); Serious concerns alone catches 32%, with 1% false alarms. The corpus includes the pages the model was
trained on, so expect somewhat lower numbers on pages it has never seen. It covers product pages only (not ads or
service providers), and the corpus itself is private (see below). The method, ads and tradespeople, false alarms per
market, the limits and the model's history are on [unfret.net/accuracy](https://unfret.net/accuracy), from
`make accuracy` (aggregates only, in [`static/accuracy.json`](src/unfret/static/accuracy.json)). The page leads with
the numbers of the private model unfret.net runs (see "The model"; in
[`static/accuracy-history.json`](src/unfret/static/accuracy-history.json)), shows the open model's next to them, and
every earlier version of both below.

## The model

The scoring model in this repository ([`src/unfret/scoring/`](src/unfret/scoring/), a logistic regression over the
skills' features) is the **open model** (`v1-20261109-222323-C`, and `v1-quick-20261109-222308-C` for the x402
quick tier, as of v0.12.0). The service at unfret.net runs the **private model**: versions of it retrained on more
labelled pages, not published. The labelled corpus and the duplicate-product image dataset (the photo index's seed)
are private, so the open model can be inspected and run but not retrained from this repository alone. `/v1/health` names the scorers a server runs (`model_version`,
`quick_model_version`).

**Self-hosting uses the open model.** It is in the image; nothing to configure.

**Bring your own scorer.** The training code is here (`evals/train.py`), so you can train on a corpus of your own
(`UNFRET_CORPUS_DIR`, in the layout `evals/corpus.py` reads) and run the result:

```bash
make train TRAIN_ARGS="--ship C"            # → $UNFRET_CORPUS_DIR/models/<version>/model.json and RELEASE.md
make train TRAIN_ARGS="--ship C --quick"    # the quick tier's own scorer (optional)
UNFRET_MODEL_PATH=…/models/<version>/model.json make accuracy   # replay your corpus with it (→ accuracy.json there)
UNFRET_MODEL_PATH=… UNFRET_MODEL_QUICK_PATH=… make golden GOLDEN_ARGS="--replay --split test"   # false alarms
```

The photo check (`reverse_image`) is left out of corpus replays (nothing has been checked by Unfret when a corpus page
is scored). Its brand comparison is replayed separately: `python -m evals.photo_brands --seed <abo-seed.npz>` builds
the index from the corpus pages' own photos and brands (plus the catalogue seed), reports how often "Same photo under
other brand names" and "Photo of another, known brand" fire, their precision and every band they change, and writes
their features for `make train TRAIN_ARGS="--ship C --extra-features <that file>"`.

`make golden` measures both tiers on the corpus's **golden set** (`evals/sources/golden.py`: product pages of
well-known, legitimate sellers, from a seed list kept in the corpus) against a fixed rule: no "Serious concerns", and
under 5% "Worth a look" or worse, with the reasons and flags behind each failure. Every scorer version is run
through it before release.

A scorer you retrain can also say that with it, "Worth a look" needs a reason to show (`--needs-reason`, the artifact's
`verdict_needs_reason`): a page it scores in that band with no reason, or only something missing from the page, then
reads "Looks fine", and the quick tier's needs a concrete reason (`unfret.shopper.build`). Whether that pays is
measured per scorer, on the golden set and the corpus replay; the open model doesn't set it (with its weaker
scorer it would call too many scam pages "Looks fine").

Then point the server at the files: `UNFRET_MODEL_PATH` for analyses and deep checks, `UNFRET_MODEL_QUICK_PATH` for
the quick tier (in Docker, mount them read-only, e.g. `-v /srv/scorer:/app/private-model:ro` and
`UNFRET_MODEL_PATH=/app/private-model/model.json`). Either left empty runs the open model; without a quick scorer of
its own the quick tier keeps the open model's. A path that is set but missing, unreadable or made for features no
skill produces stops the server at start-up instead of letting it score with something else. Retrained models go to
the model store (`UNFRET_MODELS_DIR`, default `<corpus>/models`), never into `src/`: a pre-commit hook
(`scripts/check_scorer_baseline.py`, also run by CI) refuses a changed baseline or any other scorer artifact in the
repository. `static/accuracy.json` holds the open model's replay numbers. The numbers of the private models
unfret.net runs or ran are published as aggregates only, in `static/accuracy-history.json`, with those of the open
models: one entry per published version (`version`, `kind` `private` or `public`, `released`, `measured`,
`corpus_pages`, `metrics`, and the whole replay `summary`). `make accuracy ACCURACY_ARGS="--publish <version>
[--released YYYY-MM-DD]"` adds that version's `accuracy.json` from the model store as its entry (or replaces the one
it has), after checking that it holds nothing but totals, fixed field names and that version (never the model, a
page, a shop or the golden set's seed list); `--kind public` does the same for an earlier open model replayed from
the git history (`evals/accuracy.py` has the steps), and a replay of the open model updates its entry. The `/accuracy`
page names them "Private model (unfret.net)" and "Open model (in the code)", leads with the numbers of the scorer the
server runs, shows the newest private model and the open model side by side, each with its release date and the
number of labelled pages it was measured on, folds every earlier version below them, newest first, and says so when
the server runs a scorer whose numbers aren't published. A private model is measured at its release; an older open
model replayed later says it was measured afterwards. Versions measured on different corpus sizes aren't strictly
comparable.

**Reported results feed the corpus.** A "Wrong result?" report (`POST /v1/labels` with the result's `label_token`;
`POST /v1/reports` is its older form, [`src/unfret/reports/`](src/unfret/reports/), [`src/unfret/crowd.py`](src/unfret/crowd.py))
says which risk level is right and which findings are wrong or missing. It always keeps the page it is about,
scrubbed, never who sent it (no account, IP address or time of day). Its label is weighed (anonymous reports little;
an optional contributor key made on the device earns reputation, points and an opt-in leaderboard place), and the
page goes into a review queue, worth most first (how far the reporter says the score is off, pages and
shops the labelled data lacks, confirmations); a full queue (`UNFRET_REPORT_QUEUE_CAP`, 1000) gives up its least
valuable item for a better one. Each queued report gets one second opinion from a stronger model than the
analysis's own (`UNFRET_REPORT_SECOND_OPINION_MODEL`, at most `UNFRET_REPORT_SECOND_OPINIONS_PER_DAY` calls a day): a
proposed label, a confidence and a reason. `make reports` shows the queue with the proposals, confirms the
confident ones in bulk after a preview and goes through the rest one by one; each decision is written to the corpus
as a human label and becomes a training sample (a report pays nothing). A proposal nobody confirmed is never a label. Reports of the test shop never enter
the queue.

## Run your own

You need Docker and an API key for an OpenAI-compatible LLM API
([Scaleway Generative APIs](https://www.scaleway.com/en/generative-apis/) by default).

```bash
git clone https://git.kroshtan.com/kroshtan/unfret_backend.git && cd unfret_backend
cp .env.example .env       # then set the variables below
docker compose up --build  # website and API on http://localhost:8080, Postgres alongside
```

| Variable | |
| --- | --- |
| `UNFRET_LLM_API_KEY` | Required. With `UNFRET_LLM_BASE_URL` and `UNFRET_LLM_MODEL` for any OpenAI-compatible API (the model must support tool calling) |
| `UNFRET_SESSION_SECRET` | Required for passes and checks (they are off while it is empty): `openssl rand -hex 32` |
| `UNFRET_ADMIN_TOKEN` | Lets you give checks to a pass: `openssl rand -hex 32` |
| `UNFRET_NETWORK_LOOKUPS` | `true` by default: domain registration, certificate and EU VAT lookups about the shop; `false` keeps a check to the page itself |

Payments (card, crypto, x402) stay off until you configure them; the full list is under
[Configuration](#configuration). To run a check:

1. Open `http://localhost:8080/checkout` and choose **Make a new pass**. A pass looks like `ufk_<id>_<secret>`.
2. Give it checks (one check is `200000` micro-dollars):

   ```bash
   curl -X POST localhost:8080/v1/admin/keys/<id>/grant -H "Authorization: Bearer $UNFRET_ADMIN_TOKEN" \
     -H "Content-Type: application/json" -d '{"usd_micros": 2000000}'
   ```

3. Open `http://localhost:8080/check`, paste the pass under "I already have a pass" and check a link, or ask the API
   (the server fetches the page itself):

   ```bash
   curl -X POST localhost:8080/v1/analyze -H "Authorization: Bearer ufk_…" -H "Content-Type: application/json" \
     -d '{"url": "https://unfret.net/test-shop"}'
   ```

   [`/test-shop`](#the-test-shop) is a made-up shop with every trick Unfret catches, so it is a good first check.
   The browser extension can use your instance too: set its API base in the extension's settings.

## How it works

```mermaid
flowchart LR
    A[POST /v1/analyze] --> P[preprocess<br/><sub>PageFacts + text, one parse</sub>]
    P --> C{classify<br/><sub>rules first: known marketplaces<br/>and platforms, page facts; LLM for the rest</sub>}
    C -- article / non-product --> X[early exit<br/><sub>score = -1</sub>]
    C -- marketplace listing / storefront --> PR
    C -. p2p ad .-> PP
    C -. service provider .-> SV
    subgraph PR [product subgraph]
        S[cheap skills<br/><sub>in parallel</sub>] --> T{triage} -- photo check worth it --> R[reverse_image] --> T
        T -- old address, doubtful page --> H[domain_history] --> T
        T --> J[judge<br/><sub>scorer + LLM headline</sub>]
    end
    subgraph PP [p2p subgraph]
        S2[skills for ads] --> T2{photo check} --> J2[ad rules]
    end
    subgraph SV [service subgraph]
        S3[skills for service providers] --> T3{triage<br/><sub>rules</sub>} --> J3[judge<br/><sub>hand-written rules</sub>]
    end
```

Preprocessing parses the page once into typed **`PageFacts`** (title, brand, prices, seller, rating histogram, dated
reviews, hidden text, checkboxes, timers, VAT IDs, policy links, and the business facts: public product IDs,
payment methods, published phone numbers and e-mail addresses, addresses, KvK and licence numbers, founding claims,
Organization/LocalBusiness data, same-site links, a service company's testimonials, a platform profile's track
record, …); a browser extension can send them directly (`page_facts`).
Contacts and addresses are read only from what the business publishes (structured data, `tel:`/`mailto:` links, the
footer and contact, legal or imprint sections), never from forms, account menus, checkout or delivery areas, so
nothing about the visitor ends up in the facts (`facts/business.py`). Each skill reads the facts and reports numeric
**features** plus factual **findings** (evidence, never a verdict). All page content is passed to the LLM as clearly
delimited untrusted data.

**One shared classify step, one LangGraph subgraph per page class.** `preprocess` and `classify` are shared; each
page class then runs in its own subgraph (`src/unfret/graph/__init__.py`), which fans out to the skills whose
`page_types` include the page's type (LangGraph's `Send` API, so they run concurrently), then a triage, then a judge:

- **product** (marketplace listings and storefronts): the cheap skills, the triage (rules first, the LLM only for
  unclear cases) that decides whether the reverse image search is worth it (and, by rules alone, whether to look at
  the shop's earlier copies in Common Crawl or the Internet Archive: `domain_history`), and the judge (the trained scorer's
  band; an LLM writes the headline). The four bands read "Looks fine" (`reliable`), "Worth a look" (`concerns`),
  "Think twice" (`careful`) and "Serious concerns" (`junk_or_scam`); "Serious concerns" only when the scorer is sure
  (`UNFRET_VERDICT_SERIOUS_MIN_CONFIDENCE`, 0.6; the quick tier's scorer 0.7), otherwise "Think twice". Every band
  below "Looks fine" names at least one reason.
- **p2p** (`p2p_listing`: a private seller's ad on Marktplaats, 2dehands, Vinted, Craigslist, Facebook Marketplace,
  or a private seller on eBay) and **service** (`service_listing`: a provider's profile on Werkspot, Thumbtack, Angi,
  HomeAdvisor, …; `service_site`: a service company's own website). These exist only while
  `UNFRET_EXPANSION_CLASSES` is on (default **off**: classification is then exactly as before, and such pages are
  treated as they always were; dev and production set it on in `config/deploy.*.yml`). No scorer is trained for
  them yet:
  - **ads** get a full verdict from cautious hand-written rules (`src/unfret/shopper_p2p.py`): "Looks fine" only
    when nothing fired and the positives are concrete (an account of two years or more with the platform's
    payment protection or pickup, or well rated with a checked normal price); "Serious concerns" only for strong
    combinations (payment pushed off the platform with a new or copied seller, or a bait price; a photo from other
    ads with a bait price); "Think twice" for one serious sign or two middling ones; "Worth a look"
    otherwise. The photo check (reverse image) runs whenever the ad has a photo, within the per-analysis budget.
  - **service providers** get a full verdict from cautious hand-written rules (`graph/services.py`), for the
    Netherlands and the US: "Serious concerns" only for the combinations behind fake local businesses (town
    landing pages without an address plus links to other sites with the same phone numbers or tracking IDs; a
    premium-rate number plus payment up front or cash only; copied photos plus one of those or a brand-new site; a
    page saying its tradesperson isn't necessarily local plus another call-centre mark), "Think twice" for
    one serious or two medium signals, an anonymous local site (named after a trade and a town, or only national
    numbers, with no KvK number or licence and no street address) or a new platform profile without reviews that
    makes emergency, call-out or payment promises, "Looks fine" only with concrete positives (an
    established domain, a complete identity with KvK or licence number, a street address, no doorway pattern, no
    upfront or cash-only terms; on a platform, two years and twenty reviews averaging four stars), and "Worth a
    look" otherwise. Their triage runs the photo search, by rules, when the cheap skills found something copied
    photos would confirm. No register is looked up (no KvK API, Companies House or state licence boards): the
    signals come from the page itself, the fingerprint store and the photo index, plus VIES for a VAT number. Their
    results carry no share token.

Classification is rules first. A known marketplace's product page (Amazon, bol.com, Walmart) or a page with a
product and a price is settled from the facts. With the expansion classes on, a host and path table
(`graph/platforms.py`) comes first: a listing or profile on a known peer-to-peer or service platform is classified
without the LLM (an eBay listing by a seller the page labels a business stays a marketplace listing; otherwise it is
an ad), and the platform's other pages (search, home) go to the LLM rather than count as a shop; after the product
rules, structured data naming a trade (`Plumber`, `Locksmith`, `HomeAndConstructionBusiness`, …) makes a
`service_site`. The LLM classifies whatever is left, with the new types in its prompt only while the flag is on.

Nodes that call the LLM or fetch outside data (classify, the content, reviews, domain_age, domain_history,
eu_registry and reverse_image skills, the triage, the judge) have LangGraph's built-in **RetryPolicy**: a transient error (dropped
connection, provider 5xx, rate limit) gets `UNFRET_GRAPH_RETRY_ATTEMPTS` attempts (default 2) before a skill counts
as unavailable. LangGraph, langchain-core and langchain-openai are pinned to their minor release and upgraded
deliberately; no LangSmith or other hosted LangChain service is used (its tracing is forced off).
`POST /v1/analyze/stream` streams every class's skill steps (`astream(..., subgraphs=True)`).

| Skill | What it checks |
| --- | --- |
| `content` | Every class: one LLM read of the page text: scam copy and fake urgency, generic white-label product, whether the brand is established, implausible claims, missing trust information |
| `listing` | Generated-looking brand names, inflated "was" prices, keyword-stuffed titles, seller ≠ brand, ships from China |
| `reviews` | Reviews per day since the listing appeared, rating shape, duplicate and very short reviews, bursts, and review/title embedding similarity (reviews borrowed from other products) |
| `html_source_signals` | Known dropship apps, supplier CDNs, AliExpress review importers, shipping-protection and countdown apps |
| `dark_patterns` | Product pages and service sites: countdown timers (and whether they reset per visitor), pre-ticked paid add-ons, fee wording, and checkout total vs listed price when the checkout page is supplied |
| `injection` | Every class: hidden text and instructions addressed to an AI, which honest shops have no reason to include |
| `eu_registry` | Storefronts and service sites: VAT ID checked against the EU VIES register (name match) and its check digit (a number that can't exist earns no credit and makes the verdict "careful" at best; a bank account that starts like a VAT ID is ignored), withdrawal right and imprint; outside the EU (a US shop, or one on a non-European country domain or currency) a named company or US business address counts as its imprint, and a missing imprint, VAT ID or return policy is not applicable (neutral), since no law there requires them |
| `us_identity` | US storefronts and service sites: a named company (LLC, Inc.), a US business address and phone number; an address that is only a mailbox (PO Box, PMB). Not in the scorer yet |
| `shop_policies` | Storefronts: delivery ranges of 15+ days, returns sent abroad, a return address given only on request, restocking fees above 20%, and "Made in USA" on goods shipped from overseas. Not in the scorer yet |
| `domain_age` | Storefronts and service sites: domain registration via RDAP and the first certificate in the CT logs; a "since 1998" / "founded 20 years ago" claim about the shop itself on a domain younger than a year by both measures (claims vs facts). On a web shop whose registry gives no date, the address's first sighting, a minimum and never the registration date: Common Crawl's oldest copy among the crawls nearest 10, 5 and 3 years ago, else the Internet Archive's first copy, or Unfret's own first check of the shop (the shop store's `first_fetched`: the first day a page Unfret fetched itself showed it), the oldest counting |
| `domain_history` | Storefronts, deep tier only, when the triage plans it: on an address at least 3 years old (where "Established shop" starts) whose page already looks doubtful by the cheap skills (the verdict they alone would give, by the same scorer and rules as the judge, isn't "Looks fine"), the home page's copies from about 1, 3 and 12 months ago, through `fetch_public`, no LLM: from **Common Crawl** first (the crawls nearest those days from `collinfo.json`, each crawl's index for the home page, and up to three WARC records by byte range from data.commoncrawl.org), and from the **Internet Archive** only when Common Crawl has no usable copy (none, only pages too thin to read, or it can't be asked: its CDX index, then up to three raw `id_` copies). A copy that is a parked page (the address for sale, by its title or a short page saying so) or an empty placeholder ("coming soon" as its title or nearly all it says), or a different site (two of: another language, not a shop, almost no words in common; the shop's own site or company name in the copy makes it the same shop, and with only the address's own name in it all three must hold) becomes the reason "Older address, new shop", naming the archive and linking to the copies (a web.archive.org copy, or the copy's record in Common Crawl's index: Common Crawl has no page viewer); the address's age then no longer counts for the shop ("Established shop" isn't shown, and the verdict is "Worth a look" at best). No copies, or copies too thin to read, say nothing. Planned once, next to the photo search and outside its budget; each archive's answer cached per address for a week. Each archive has a pace of its own, and neither is asked for a while after it refuses us (see "Common Crawl's and the Internet Archive's rules" below). Off with `UNFRET_DOMAIN_HISTORY=false`; not in the scorer |
| `shop_links` | Storefronts and service sites: other web shops (or service sites) with the same analytics/pixel IDs, payment account or (hashed) contact details, one hop, from the shop fingerprint store; how many of them are young (their own registration dates). Service sites are recorded like shops and also linked on their published phone numbers (national formats too) and their e-mail domain (not webmail), hashed: one call centre behind many "local" brands. Another shop's identifiers seen only in client-supplied content count once corroborated (see "What free checks record"). Local lookup, also in the quick tier; not in the scorer yet |
| `payment_methods` | Storefronts: only payments that can't be reversed (bank transfer, crypto, Western Union, MoneyGram; gift cards don't count alone) and no card, PayPal, iDEAL, Klarna or other protected method in the text, logo alt texts or a payment provider's script (Shopify shops never: their checkout takes cards); protected methods offered (a positive). Not in the scorer yet |
| `claims` | Storefronts: claims against the facts: "a Dutch company", "family business in Amsterdam", "based in Germany" while every address the shop gives is in another country (told from the address text: country names, Dutch postcodes, US state and ZIP, UK postcodes; no geocoding); "visit our showroom" with no address, postcode or phone number anywhere. Not in the scorer yet |
| `claim_audit` | Product pages, deep checks only: every checkable claim on the page (counts, sizes and specs, certifications and approvals, materials, origin, awards, warranties, reference prices, sales claims), read by a stronger model (`UNFRET_CLAIM_AUDIT_MODEL`, GLM-5.3 on the same provider) and checked against physics, the rest of the page, the price and what an authority approves (an "FDA approved" phone case). Only clear contradictions are told, quoted, with why, never with words like "scam": a problem the model is less than 85% sure of, or whose quote (and, within the page, the line it contradicts) isn't really on the page, or that sits in text addressed to a checker, is dropped. A piece count and the parts the page lists it as ("91-delig: 80 pens and 12 clips") are checked by arithmetic, not by the model: padded with several of an accessory, or not adding up. A claim physics, the price or an authority rules out makes an unvouched page (no track record, no known brand) "Worth a look" at best; a page that only contradicts itself is told and keeps its band, except a piece count that is padded or doesn't add up: "Worth a look" at best, whoever sells it. Its claims and piece count are shared with other steps (`claim_audit.listing_claims`, one call per page). On a web shop's own site (not a marketplace listing) it also reads the shop's returns, shipping, about and contact pages (`unfret.shop_pages`: at most four, linked from the page on its own domain, 6 s each in parallel, visible text only, at most 4,000 characters a page and 12,000 in all; the contact and terms pages the VAT check reads are fetched once for both) and holds the claims against them, and them against each other ("Proudly made in the USA" against a return address in Shenzhen, "30-day free returns" against "14 days, at the buyer's cost"); both quotes must be on the pages they're told from, and such a contradiction is told and keeps the band. Each contradiction told is then judged for materiality in one small follow-up call (only on pages that have any): who benefits (seller, buyer, nobody, unclear), whether the favourable side is where the buyer sees it (title, price, headline bullets, main photo, as against a buried spec or data field) and whether it is likely a data or extraction slip. Only the seller's, where the buyer sees it and not a likely slip, stays `claim_contradicted`; any other, a slip buried in a data field too (an item weight of 0.023 oz on a phone case: real, not misleading), is a `data_inconsistency` note, which never moves the band. Nothing real is dropped. A piece count that is off stays `claim_contradicted` whatever the judgement. The judgements are features (`claim_audit.benefits_*`, `.buyer_facing`, `.likely_slips`, `.inconsistencies`) for the learned model; no rule reads them. Not in the scorer yet |
| `variant_check` | Product pages, deep checks only: the listing's variant options (`PageFacts.variants`, from Amazon's twister, Walmart, Shopify's product JSON, WooCommerce, a schema.org `ProductGroup` or the page's own picker) checked for different products grouped as its sizes, colours or styles, which then share one star rating and show the cheapest one's price. Options that are plainly one product's sizes, amounts and colour names cost nothing; for the rest one call to the claim audit's model says what the title sells and what each option is (the product, a part, an accessory, a refill, a single unit or a different item). Told only when every option it names is on the page and the grouping is confident (`UNFRET_VARIANT_CHECK_MIN_CONFIDENCE`), with one option that is the title's product and one that isn't: `variants_grouped`, a note that never moves the band; `variant_bait_price` when the price shown (a "from" price, the selected option, or the option it is) belongs to an item that isn't the title's product (at most 60% of its price when both are priced), "Worth a look" at best whoever sells it. Not in the scorer yet |

| `market_price` | Product pages with a barcode (GTIN/EAN): the price against each other shop's median price for the same barcode over 90 days, from Unfret's own anonymous observations (`unfret.market_prices`); far below means at most 40% of the median of at least three other shops in the same currency. Off in evaluation; not in the scorer yet |
| `review_copies` | Product pages: the longer reviews (60+ characters, 10+ words) whose normalised text other shops show too, from the review fingerprint store (`unfret.review_store`: hashes only). Told to the shopper only for an unknown brand with other resale signs, since brands syndicate reviews to their resellers. Off in evaluation; not in the scorer yet |
| `brand_presence` | Product pages: the brand on Wikidata (a business or brand item with that label or alias) and its own `<brand>.com`/`.nl` in RDAP (registered, and how long ago), both cached as store-level facts. "No presence" is told to the shopper only on marketplace listings with other white-label signs. A network lookup: off in evaluation; not in the scorer yet |
| `safety_gate` | Product pages: the product in the EU Safety Gate alerts (dangerous non-food products), from the vendored index: the barcode exactly, or the brand and a whole model number (5+ characters with a letter and a digit, or 6+ digits) in the title, model, MPN or SKU. Local; not in the scorer yet |
| `photo_claims` | Product pages: a piece count ("52 pcs", "set of 52", "12 pack") or a size ("30 x 40 cm", "12" x 16"") stated once in the title or the product's structured data, against three product photos, asked about by a basic vision model (`UNFRET_PHOTO_CLAIMS_MODEL`, one call per photo, its numbers hidden from the title): photo 1 and, from a bigger gallery (an Amazon page's, up to 8 photos), those the model names on one numbered contact sheet as showing a person or common object next to the product (for a size) or the whole set laid out (for a count), then gallery order: a photo of the whole set, out of its packaging, with at most 1/1.6 of the count in main items while caps, a box or a case make up the difference (the padding; lids of containers are pieces by the trade's own count, and a larger count alone means only a photo of a few examples), or the product looking at least 2.5× its stated size (and 30 cm more) next to a person or a common object, on a photo without measurements drawn on it. Low-confidence answers are dropped, and a photo that agrees with the claim outweighs one that doesn't. The cost is logged per check (`photo_claims_usage`). Deep tier only; off without network lookups (evaluation); not in the scorer yet |
| `service_identity` | Service sites, NL and US: what the site says about who it is. NL: a KvK number (Dutch businesses must show it on their website) of eight digits, a VAT number, the company name and legal form, a street address; US: the company name, a street address, and a licence number when the site says it is licensed ("says licensed but shows no licence number", never "unlicensed"); two different company names on one site. Nothing is looked up |
| `doorway_pages` | Service sites: landing pages for five or more towns ("Loodgieter Utrecht", "Plumber Austin", from the site's own links) with no street address, and whether its only number is a central one (national, toll-free, premium): the classic fake local business. On a single page: a site named after a trade and a town rather than a company, the page saying its tradesperson isn't necessarily local, only national numbers, an address in another town |
| `service_terms` | Service sites and profiles: payment in full or a deposit of half or more before the work, cash only, a call-out fee of (almost) nothing, a price set only on the doorstep, prices only on request, "24/7, there within 30 minutes", a premium-rate (0900, 1-900) number; a written quote or fixed price as the positive |
| `testimonials` | Service sites and profiles: testimonials (on a platform, its reviews) that repeat each other with a town or name swapped, all 5 stars, repeated or placeholder names, dates within a week |
| `platform_profile` | Platform profiles (Werkspot, Thumbtack, Angi, …): member since, jobs completed, rating and count, badges, response rate, as the platform shows them |
| `seller_profile` | Ads: the seller's account as the platform shows it (never the name): a new account (under 90 days), no ratings, low ratings, no verification on a new account, many ads on a young account, slow replies; and the positives (two years or more, well rated, verified) |
| `off_platform` | Ads: wording that takes the deal off the platform, in Dutch and English, over the ad's own text (not the platform's safety tips): contact by WhatsApp, Telegram, phone or e-mail; payment by bank transfer or payment link (not when paid at pickup), gift cards, crypto, money transfer or payment apps; a deposit or payment up front; "shipping only, no pickup"; "I'm abroad / on a ship"; refusing the platform's payment. Payments the ad rules out ("never pay in advance") don't count. Each finding quotes the ad; the content read adds its own judgement (`content.off_platform_push`) |
| `price_outlier` | Ads: the asking price against the same product new (an ad naming a barcode: the median shop price in `market_prices` over 90 days, at least two shops) or against a conservative floor for the goods non-delivery ads use most (recent phones, consoles, laptops, graphics cards) and rentals; accessories, broken items, swaps, wanted ads and starting bids are never compared |
| `duplicate_ads` | Ads: the same ad text (a simhash of its words) or the same phone number or e-mail address (keyed hash) in other ads checked in the last 90 days, from the ad store (`src/unfret/ad_store.py`: hashes, the platform and the day only; no seller, text or URL) |
| `reverse_image` | Every class (ads whenever they have a photo; service providers when their triage's rules call for it, on the first photo that isn't a logo): the main photo in Unfret's own image index: the same photo on other shops, or in the ABO catalogue; for an ad also in other ads (a copied ad, or someone else's photo of the item); on a product page also the brand names the same photo is sold under (white-label goods, or a known brand's catalogue photo under another brand). pHash, dHash, a DINOv2-small embedding (run locally) and a colour grid must all agree; own shop and same listing ignored; stock images skipped. See [docs/image-index.md](docs/image-index.md). Deep tier only; in the scorer only its brand comparison, once a retrain has the photo replay (`evals.photo_brands`) |

The skills from `payment_methods` on (`photo_claims` too; and `domain_age`'s founding claim, `shop_links`'s shared address) report new
features that the shipped scorer doesn't use: they reach the shopper as reasons and positives, and the scores stay
exactly as they were until the scorer is retrained with them (`evals.train` already reads them; the store and lookup
skills stay out of training, like `domain_age`).

**EU Safety Gate data.** `src/unfret/safety_gate_index.json.gz` is a compact index of the alerts in the Commission's
Safety Gate weekly reports ([XML list](https://ec.europa.eu/safety-gate-alerts/api/download/weeklyReport/list/xml/en),
the "Weekly Reports - XML format" distribution of the data.europa.eu dataset
[rapex-rapid-alert-system-non-food](https://data.europa.eu/data/datasets/rapex-rapid-alert-system-non-food),
licence CC0 1.0, published by DG Justice and Consumers): alert number, case number, date, brand, product name, model,
barcodes, kind of product, risk type and level, for the alerts a page can be matched on (2005 to now). `make
safety-gate` adds the weekly reports it lacks (reports never change once published); the monthly "Vendored data"
workflow runs `make safety-gate-check`, which fails once a new report is out, so the refresh lands as a PR.

**What free checks record, and why a forged page can't poison it.** Unfret's own stores (the photo index, the price
history, the market prices, the review fingerprints) grow with every check. A quick check looks nothing up, but once
it has answered (in the background, never changing or slowing the answer) it records what a deep check would from
the same product page, through the same record paths: the main photo's fingerprints, today's price, the review
fingerprints (`src/unfret/recording.py`). Bounded: at most `UNFRET_QUICK_RECORD_QUEUE` pages at a time (more are
skipped), the photo check's own size (8 MB) and time (6 s) limits, two photos fingerprinted at a time. Quick checks
are free and anonymous, and the extension and the app send page content Unfret didn't fetch, so every row keeps its
provenance (a page Unfret fetched, client-supplied content; quick or deep) and a count of independent sources, and
counts in a verdict (a reused photo, a price far below market, a "was" price never charged, copied reviews) only
when Unfret fetched a page showing it, or `UNFRET_OBSERVATION_MIN_SOURCES` sources (each a pass and a network)
reported the same (`src/unfret/observations.py`). Which source vouched for which row is known only in memory, for
the current UTC day, as keyed hashes under a salt that is replaced daily and never stored: the database holds a
count, not a link from a pass or network to a page. A different value that doesn't count never overwrites one that
does. Each network records from at most `UNFRET_OBSERVATION_PAGES_PER_NETWORK_PER_DAY` quick checks or
client-supplied pages a day. Rows from before provenance was kept count as before. `GET /v1/admin/observations`
shows the counts. The shop fingerprint store (`shop_links`), which every check feeds too, is guarded the same way
(`src/unfret/shop_store.py`): each shop identifier (analytics/pixel ID, payment account, hashed contact or address)
keeps its provenance and source count, and another shop's identifier links it, counts towards `MAX_SHARE` or counts
as a shop giving the same address only once seen on a page Unfret fetched (or kept from before) or corroborated;
so does a shop's own stored identifier when its links are looked up, so a forged page can't plant one on it. Only a
page Unfret fetched changes a shop's platform, apps, template and digest. The identifiers on the page being checked
count as before.

### Adding a skill

```python
class ShippingTimeSkill(Skill):
    name = "shipping_time"
    description = "Flags multi-week shipping estimates."
    features = ("weeks",)

    async def run(self, state: AnalysisState) -> SkillOutput:
        weeks = ...  # from state["facts"] / state["cleaned_content"]
        return self.output({"weeks": weeks}, [Observation(type="shipping", evidence=f"Ships in {weeks} weeks.")])
```

Register an instance in `SKILLS` in [`src/unfret/graph/__init__.py`](src/unfret/graph/__init__.py). Its
`page_types` decide which page classes run it (default: product pages; `ANALYSED_PAGES`, `P2P_PAGES`,
`SERVICE_PAGES`, `SERVICE_SITES` in `graph/skills/__init__.py`), and `retry = True` marks one that calls the LLM or
fetches outside data, so transient errors are retried.

### The test shop

`/test-shop` is a made-up web shop (Nebulora Home, selling an invented LUMIQZEN star projector, in dollars, laid out
like a US Shopify store) that carries every trick Unfret catches, each one copied from real listings with the names
removed: a countdown that starts again on every load, "someone just bought this" pop-ups, a closing-down story
("everything must go"), a "compare at" price nobody paid (79% off), overseas shipping, returns to China, a withheld
return address, a restocking fee and a "Made in USA" claim in the small print, fees, a pre-ticked paid protection
add-on, dropshipping-app and supplier traces in the source, invented reviews (a burst of 2,847 in three weeks, repeats,
generic one-liners, reviews of other products, a review-import widget), hidden text addressed to AI, a generated
brand name and a keyword-stuffed title, and no company behind it. `/test-shop/checkout` adds the fees that show up
only at checkout. A banner on every view says what it is; the pages are `noindex`, served under the site's Content
Security Policy, and drawn (`scripts/test_shop_images.py`), with no real brand, shop, person or photo. Review dates are
relative to the day the page is served, so the burst stays a burst.

`/test-shop/sister-shop` is its sister shop (Quenvale Deals): the same made-up projector, cheaper ($17.99), under
another made-up brand (VELUNOX), with a re-uploaded copy of the same photo. A deep check of either page finds the
photo on the other ("Looks like the same product, sold elsewhere for $17.99", both photos side by side), there under
another brand name ("Same photo under other brand names": VELUNOX on the one, LUMIQZEN on the other): test shop
pages are looked up only in the test shop's own photo index (`unfret.test_shop_photos`, made in memory from the
static photos, rows with negative IDs, thumbnails at `/v1/images/test-shop/<photo>`), never in the real one, and a real
page is never looked up there, so neither can match the other.

`/test-shop/clean-shop` is the comparison: a made-up workshop (Brackenfold Lighting) selling a made-up oak lamp with
none of the tricks: a plain price, company, address and phone, readable shipping and returns, a handful of ordinary
reviews spread over months. Its banner says so. Unfret's verdict there is "Looks fine" (the open model's quick
scorer says "Worth a look", with no reason).

Use it to demo, screenshot and test: `tests/unit/test_test_shop.py` runs both tiers over it and pins the signals
each trick raises and the verdict. Its tricks are deliberate, so the test shop (by address: `/test-shop` on
`unfret.net`, its subdomains or this service, `unfret.test_shop`) never reaches what Unfret keeps about shops: the
fingerprint store, price history, market prices, review fingerprints, photo index and verdict store skip it, and a
report of it is answered `already_known` without being queued (`tests/integration/test_test_shop_stores.py`).

## API

Interactive docs are served at `/docs` (`/openapi.json`). `/v1/analyze*` takes no `Authorization` for a shopper's
free check, or a pass with bought checks (`Bearer ufk_…`, or a wallet's session token); `/v1/credits` takes either.

### Free checks for shoppers (no pass, no identity)

Shoppers (the browser extension, the Android app, [`/check`](https://unfret.net/check)) check for free, quick and
deep, with **no pass and nothing that names them or their device** (the client API contract:
[`docs/api-contract-v1.md`](docs/api-contract-v1.md), "Free checks"). Abuse is held back without identity:

- **Proof of work** (`src/unfret/deep_pow.py`): a deep check sent without `Authorization` needs a solved challenge
  from `GET /v1/analyze/challenge` as `proof_of_work`: stateless, HMAC-signed, `UNFRET_DEEP_POW_BITS` (20) leading
  zero bits of SHA-256, valid for `UNFRET_DEEP_POW_TTL_S`, used once. Without one: `428 PROOF_OF_WORK_REQUIRED`.
- **A per-network limit** in memory (`UNFRET_FREE_DEEP_CHECKS_PER_IP_PER_HOUR`, salted hashes, never stored), behind
  Cloudflare's edge rate limits, which come first (configured in Cloudflare, not here).
- **The free pool** (`src/unfret/spend.py`): every chat model call is priced from the provider's token counts
  (`UNFRET_LLM_PRICES_EUR_PER_MTOK`, euros per million input/output tokens; a model not listed costs
  `UNFRET_LLM_PRICE_UNLISTED_EUR_PER_MTOK`) and added up a UTC day in `llm_spend_days`: free spend, and apart from it
  what runs for a bought check or x402 (which never counts and never pauses). The pool is one pot: at each 00:00 UTC
  rollover the developer tops it up by `max(0, min(base, 30 × base − pot))` (base `UNFRET_FREE_POOL_DAILY_BASE_EUR`,
  €3; 30 is `UNFRET_FREE_POOL_TARGET_DAYS`), a row a day in `free_pool_topups`, so the top-up stops by itself while
  donations hold the pot at €90; donations go in by hand (`make free-pool ARGS="add 25 10 5 --note '...'"`: one entry
  per donation in the ledger `free_pool_donations`, amount, day and note, never a donor; `spend.donation_count` counts
  them). All free spend draws from it (shoppers' deep checks, developer passes' free checks, background work), at
  most `max(3 × base, funds ÷ 10)` a day (`UNFRET_FREE_POOL_DAILY_MAX_MULTIPLE`, `UNFRET_FREE_POOL_LIMIT_DIVISOR`) and
  never more than the funds, where the funds are the pot at the day's start plus the day's donations: a donation
  raises today's limit at once. Empty pool or the day's limit spent: free
  deep checks answer `429 FREE_CHECKS_PAUSED` (`reason: "spend_ceiling"`, `scope: "day"`, `message_key`,
  `donate_url`) until 00:00 UTC. In public the pool is a number of checks (`/v1/pricing` → `free.deep_checks_left_today`:
  what is left today ÷ `UNFRET_PUBLIC_COST_PER_CHECK_EUR`, €0.03, so €3 shows 100), never euros. Embedding calls are not metered.
- **No report tokens**: a free check carries no `report_token` (reports are per account); its `label_token` and
  `share_token` work as for any result.

A pass with bought checks still pays for a deep check on `/v1/analyze` (and needs no proof of work); a pass without
them is not charged, and the check is a free one: older store clients, which send their pass and solve no challenge,
get it without the work, at most `UNFRET_LEGACY_PASS_FREE_DEEP_PER_HOUR` per pass an hour (in memory), and
`GET /v1/credits` shows them that allowance as free checks. A client that may not link to donations (a Google Play
build) sends `X-Unfret-Donate: off` and gets no donate link. **Donations** ("Support Unfret", `/support`) go through
`/donate`, a redirect to `UNFRET_DONATE_URL`, so the payment link can change without a client release; clicks are
counted as a number a month (`usage_counters` `donate_clicks`), nothing else. A donation buys nothing.

Developers and agents have **three ways in**, all running the same check at the same prices
([`/developers`](https://unfret.net/developers), and [`/llms.txt`](https://unfret.net/llms.txt) for agents):

1. **MCP**: the remote server at `/mcp` with a pass ([below](#remote-mcp-server-mcp)), or the local package
   `uvx unfret-mcp` (PyPI, MCP Registry `net.unfret/mcp`) paying from a pass or a wallet (Solana, or Base from 0.3.0).
2. **The API with a pass**: `POST /v1/check` with `Authorization: Bearer ufk_…`. A developer pass (free deep checks
   for `/v1/check`) comes from `GET /v1/keys/challenge?developer=true` and `POST /v1/keys`; checks are bought at
   `/checkout`; `GET /v1/credits` and `GET /v1/pricing` say what's left and what it costs.
3. **x402 pay-per-call**: `POST /v1/check` without a pass answers `402`; pay in USDC or wSOL on Solana (or USDC on
   Base, [while it is on](#usdc-on-base)) and retry. Discovery: `/.well-known/x402` and `/llms.txt`.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/v1/auth/nonce` | Start a Sign-In With Solana: nonce and message fields |
| `POST` | `/v1/auth/verify` | Finish it: `{address, signed_message, signature}` → session token (30 days) |
| `GET` | `/v1/analyze/challenge` | A proof-of-work challenge for a free deep check (and whether free deep checks are paused) |
| `POST` | `/v1/analyze` | Analyse a page, free (with `proof_of_work` for a deep check) or paid from a pass: `{ "url", "page_content"?, "page_facts"?, "checkout_content"?, "tier"?, "proof_of_work"? }` |
| `POST` | `/v1/analyze/stream` | The same, streamed as server-sent events (`page_type`, `finding`…, `result`) |
| `GET` | `/v1/credits` | The balance of the signed-in wallet or the pass |
| `GET` | `/v1/pricing` | The price of a check, x402 prices, top-ups (`topup`: least amount, bonus tiers), VAT rules, hot wallet |
| `GET` | `/v1/pricing/topup` | What an amount buys: checks, bonus, VAT for a country, the total and a one-line label |
| `POST` | `/v1/credits/purchase-tx` | Unsigned SOL or USDC transfer that tops up by an amount (VAT on top), plus a Solana Pay link |
| `GET` | `/v1/credits/solana-pay.svg` | The same purchase as a Solana Pay QR code |
| `GET` | `/v1/credits/quotes/{id}` | Whether a crypto purchase is paid |
| `GET` | `/v1/schema/page-facts` | JSON schema of `PageFacts`, for clients that extract facts themselves |
| `POST` | `/v1/shares/preview` \| `/v1/shares` | Share a result as a link, anonymously (no `Authorization`), see below |
| `GET` `DELETE` | `/v1/shares/{id}` | A shared result; delete it with `X-Delete-Code` |
| `POST` | `/v1/shares/{id}/object` | A shop owner's objection: hides the shared result until reviewed |
| `GET` | `/v1/health` | Liveness probe (version, commit, and the scorers' `model_version` / `quick_model_version`) |
| `GET` | `/v1/health/ready` | Readiness probe (checks the database; reports x402 and credits status, hot wallet balances, alerts) |
| `GET` | `/v1/keys/challenge` | A proof-of-work challenge for a new pass (`?developer=true`: a developer pass's) |
| `POST` | `/v1/keys` | Make a pass from a solved challenge (`"developer": true`: a developer pass) |
| `POST` | `/v1/check` | A check for AI agents: with a pass, or paid per call over [x402](https://www.x402.org), see below |
| `POST` `GET` | `/mcp` | The remote MCP server, see below |
| `GET` | `/llms.txt` \| `/.well-known/x402` | Machine-readable description of the three ways in, `/v1/check`'s tiers and prices |

### Credits (browser extension and platforms)

There are no accounts. A wallet signs in by signing a plain-text [SIWS](https://github.com/phantom/sign-in-with-solana)
message (no spending rights; the nonce is stateless and expires in five minutes) and gets a session token. **The only
user state stored is `wallet → balance in micro-dollars`**: no emails, no purchase history (the chain is the
ledger), no record of what was analysed.

**Pricing** (for developer passes, and the passes older store clients made; shoppers' checks are free). A check
costs `UNFRET_PRICE_PER_CHECK_USD` ($0.10; `UNFRET_PRICE_PER_CHECK_EUR`, €0.10, by card from the
euro area): an analysis costs one check in credits and an x402 deep check costs one check ($0.10; quick stays $0.01).
After the free ones (shoppers' checks, a developer pass's 20 free deep checks), a pass is **topped up by any amount**
from `UNFRET_TOPUP_MIN_AMOUNT` (10, dollars or euros) **before VAT** (`src/unfret/credits/topup.py`):
`checks = floor(amount ÷ price per check)`, plus a bonus of the checks for larger amounts (`UNFRET_TOPUP_BONUS`,
`50=10,100=15`: +10% from 50, +15% from 100). €100 buys 1,150 checks. VAT is **added at checkout**, by Polar for card
payments (the merchant of record, at the buyer's country's rate) and by the quote for crypto (below); payment fees
are absorbed, never taken off the checks. Pages show both prices once the country is known: "€100.00 → 1,150 checks
(incl. 150 bonus) · €121.00 incl. 21% VAT (NL)" (`GET /v1/pricing/topup?amount=100&currency=eur&country=NL`). A
pass's balance stays in micro-dollars: a top-up credits its checks at the dollar price of a check, whatever currency
paid, so a check costs the same in credits however it was bought. Visitors from the euro area (Cloudflare's country
hint) pay by card in **euros** (`UNFRET_CARD_EUR_ENABLED`, on). The fixed packs (25 and 100 checks) are gone: older
clients that still send `checks` are priced at `checks × price per check` (at least the minimum), and an old
`/checkout?checks=<n>` link fills in that amount. Dutch visitors also get a **"Pay with iDEAL | Wero"** button above
the card one (see *Local payment methods* below).

**VAT on crypto purchases** (`src/unfret/credits/vat.py`). The buyer states their country; the checkout prefills it
from Cloudflare's `CF-IPCountry`, trusted only when Caddy saw the request come from Cloudflare's edge (it forwards
that peer as `X-Edge-Peer`, checked against the vendored ranges). The IP address is never stored or logged. With
`UNFRET_VAT_MODE=nl_under_threshold` (default, while EU cross-border sales stay under €10,000 a year) every EU buyer
pays Dutch VAT (21%) and everyone else none; `per_country` uses each member state's standard rate, vendored from the
EU's TEDB (`make vat-rates-check` compares it and the Cloudflare ranges with their sources, run monthly by
`.forgejo/workflows/vat-rates.yaml`, which fails naming the changed file and the script that rewrites it; the
service logs `vat_rates_stale` 45 days after the table was last rewritten). Card
purchases are sold by the payment provider, which handles their tax.

**Buying.** `/v1/credits/purchase-tx` (and the Solana Pay QR) prices a top-up (`amount` before VAT) for the buyer's
country and stores that as
a quote; the transaction's memo is `unfret:quote:<id>`, so the scanner credits the right account (the payer, another
wallet, or an API key) and records the right VAT. [`/checkout`](https://unfret.net/checkout) does it from a
browser wallet or a phone. A background scanner walks the hot wallet's finalized transactions (a second one its USDC
account) and credits every incoming transfer, top-level or inside a program call: what arrived (USDC at face value,
SOL at its dollar value at crediting time, Pyth SOL/USD, rounded down; it waits rather than guesses while the price is
stale): the checks its value before VAT buys, with the bonus; the VAT is worked out of what arrived at the quote's
rate (the quote added it on top). Each credit
leaves a sales record (day, country, net, rate, VAT, asset, amount, signature; no
IP, no wallet column) in the same database transaction, kept ten years; `GET /v1/admin/sales/<YYYY-Qn>` exports a
quarter as CSV. A transfer without a quote, a manual one, counts as a sale to an unknown country at the Dutch rate;
the older `unfret:credit:<beneficiary>` memo still names who gets it. The cursor moves by compare-and-swap, so each
transfer is credited exactly once. Sweeps, fees and x402 settlements are ignored.

[`/connect`](https://unfret.net/connect) signs a crypto wallet in and hands the session to the browser extension
(`window.postMessage`, relayed by the extension's content script); [`/checkout`](https://unfret.net/checkout) hands
every new API key it shows to the extension the same way (`unfret-key`, API contract), so a new user never pastes a key,
and [`/welcome`](https://unfret.net/welcome) is the page the extension opens once after installing. The pages are static HTML and vanilla JS with a
strict Content Security Policy: no framework, no third-party requests (no external fonts either: the one typeface,
Figtree, is served from `static/fonts/` with its SIL Open Font License, `font-src 'self'`), Wallet Standard
discovery written directly. An analysis costs one check ($0.20),
taken atomically before it runs and refunded when the page can't be analysed (score `-1`) or the analysis fails.

[`/check`](https://unfret.net/check) is the link checker for phones and browsers without the extension: it
sends only the link (`POST /v1/analyze/stream` with `{"url"}`), the server fetches the page itself before charging,
and a page it can't read (an error, a shop that refuses automatic visitors, a bot check, an empty shell that needs a
browser) is a free `422` that the page shows as such, never as a verdict. On a phone it is simply a web page in the
browser (no web app manifest, nothing to install; `/check-sw.js` only removes the service worker of the web app it
used to be); the sign-in is kept in the browser until it's removed, and there is no history.

**Words for shoppers.** The pages call an API key an **Unfret pass** (its ID shown as `ABCDE-FGHIJ`) and its recovery
code a **backup code**; "API key", `ufk_`/`ufr_` and wallets appear only where crypto buyers and developers look. A
pass bought in one browser gets to a phone by [`/my-checks`](https://unfret.net/my-checks) ("My checks": the pass or
wallet on this device, its checks, adding checks, a new pass from the backup code, and the wallet sign-in): "Use on
your phone" shows a QR code (`GET /v1/keys/phone-qr`, the key as `Authorization`) for `<site>/pass#pass=<key>`; the
key sits in the fragment, which browsers never send. On Android with
[Unfret for Android](https://git.kroshtan.com/kroshtan/unfret_android) installed, the link opens the app: a verified
Android App Link, which `/.well-known/assetlinks.json` allows for the app's package (`net.unfret.android`) and its
release signing certificate (`src/unfret/android_app_links.py`; dev serves the same file). Anywhere else (no app, an
iPhone, a computer) `/pass` is a tiny page (`noindex`, `no-store`, no referrer) whose script forwards to
`/check#pass=<key>` with `location.replace`, fragment intact; without a script it explains itself and links to
`/check`. `/check` asks "Use this pass here?" before it keeps the key, and clears the address bar; it still takes
`/check#pass=<key>` straight from codes shown or printed before `/pass`. The app must do the same: accept
`#pass=<key>` (the fragment as URL-encoded parameters; the pass matches `ufk_[a-z2-7]{10}_[a-z2-7]{52}`, nothing
else is in the fragment) and ask before storing it, because any site can link to `/pass`. A page's verdict headline
never repeats its label, which every client shows right above it.

There is no free trial: every new wallet or API key starts at zero bought checks and tops up. Grant an API key credit by
hand (support, a store reviewer's test checks) with `POST /v1/admin/keys/<key_id>/grant` and `{"usd_micros": n}`, at
most $10 a grant, with the admin token.

**Retiring passes** (`src/unfret/credits/retire.py`, an operator command rather than a migration, so dev, the tests
and fixtures are never touched by it): `make retire-passes ARGS="--before <ISO time> [--keep <key_id>]...
[--keep-from <file.json>]... [--confirm]"` (or `python -m unfret.admin_cli retire-passes …`, through
`POST /v1/admin/passes/retire` with the admin token; `UNFRET_URL` and `UNFRET_ADMIN_TOKEN[_FILE]` as for `make reports`,
production by default). Without `--confirm` it is a dry run that changes nothing; either way it prints **counts only**,
never a key, a key id or a wallet: the passes it would retire (made on earlier days, and on the cut-off day), their
balances in checks and free checks left, card checkouts and crypto quotes (reports name no account); wallet (crypto) accounts and those with a non-zero balance;
accounts that bought checks; what is kept. With `--confirm`, in one transaction, it **deletes** those passes and every
row naming them (balance and flags, free checks, checkouts and quotes), every wallet
account (a wallet keeps no date; a wallet sign-in is a signed token, not stored, so a retired wallet signs in again
with nothing on it), and rows still naming passes that no longer exist. Only anonymous counts stay (`usage_counters`
`passes_retired` / `wallets_retired`, a number a UTC day). A second run finds nothing to do. A retired pass then
answers `401 INVALID_API_KEY` like any unknown key (no separate code: nothing is kept to tell it apart), and the
extension, `/check`, `/my-checks` and the Android app drop it and start over with the free pass (the free deep checks
too, if that browser never had them), saying so once: "Unfret has a new free start: your old pass has ended."

A pass keeps only the UTC day it was made, so a `--before` with a time of day retires the passes of earlier days and
the cut-off day's passes **without** free checks: free checks only come with passes from the free-pass flow (0.13.0),
so the day's passes that still hold some were made after the deploy and are kept. A bare date retires the earlier days
only; a moment in the future is refused. It refuses with `--confirm`, changing nothing, when a `--keep` id doesn't
exist (a typo would retire the pass it meant to keep), when a wallet holds a non-zero balance (x402 refunds, crypto)
unless `--include-wallet-balances`, and when an account bought checks (a card order on record, or crypto) unless
`--include-purchases`. `--keep-from` reads the `key_id` field of a JSON file (the store reviewers' pass), never the rest.
Open reports from retired passes are deleted with them: label them first (`make reports`) to keep them as training data.

### Card payments for API keys (Polar)

API keys can also be topped up by card through [Polar](https://polar.sh), the Merchant of Record: Polar sells the top-up,
collects the buyer's details and sales tax/VAT, and issues the invoice; this service only learns that a key was paid
for (`src/unfret/credits/polar.py`, `src/unfret/credits/fiat.py`). Card payments are **off** (`/v1/pricing` says
`fiat.available: false`, `/v1/credits/fiat-checkout` answers 503, readiness says `"fiat": "off"`) until all of these
are set:

| Variable | |
| --- | --- |
| `UNFRET_POLAR_ACCESS_TOKEN` | An **Organization Access Token** (Polar → Settings → Developers) with the single scope **`checkouts:write`**. Nothing else is called: no product, order, customer or refund reads |
| `UNFRET_POLAR_ENVIRONMENT` | `production` (https://api.polar.sh, real money) or `sandbox` (https://sandbox-api.polar.sh; the default, also when empty). The token, products and webhook must come from the same environment |
| `UNFRET_POLAR_TOPUP_PRODUCT` | The top-up product's id: one product with a custom ("pay what you want") price |
| `UNFRET_FIAT_WEBHOOK_SECRET` | The webhook endpoint's `whsec_…` secret |

**In Polar:** one one-time product, "Unfret checks", with a **custom price** ("pay what you want") **in USD**
(minimum $10) **plus a second custom price in EUR** (minimum €10; keep USD as the organisation's default currency),
each with its tax behaviour set to **exclusive** on the price itself (a price left on an inclusive organisation
default refuses its checkouts). A checkout is created for it with `amount` (the amount before VAT, in cents),
`currency: "usd"`, or `"eur"` for visitors from the euro area (or when the page asks for it), discount codes off, our
account id (`key:<id>`) and this site's address (`UNFRET_PUBLIC_BASE_URL`) in its metadata and
`/checkout?paid=1&checkout={CHECKOUT_ID}` as the success URL (Polar fills in the checkout's id); nothing about the
buyer is sent. Polar adds the buyer's VAT or sales tax on top. If Polar answers with another currency or amount, or a
tax-inclusive price, the checkout is refused before anyone pays; a refused euro checkout falls back to the dollar one
(logged as `fiat_checkout_eur_fallback`).

**Local payment methods** (`src/unfret/credits/local_methods.py`). Polar picks the methods its checkout shows from
the checkout's currency and the buyer's billing country, and with no country it shows cards only: iDEAL | Wero
appears only on a EUR checkout whose billing country is the Netherlands. So a visitor whose country has an entry in
`LOCAL_METHODS` (today only `NL` → `wero`, "iDEAL | Wero", billing country `NL`, `eur`) gets a second button on
`/checkout`, and its checkout is created in that currency with `customer_billing_address: {"country": "NL"}`
prefilled (Polar's `AddressInput` needs only the country; checked on dev: the checkout still asks for the country
only, `require_billing_address` stays false). Polar's page then shows an **iDEAL | Wero** tab next to the card tab
(the card tab is still selected first; the API has no way to preselect a method). The buyer can still change the
country on Polar's page. Nothing else differs: the same products,
prices, metadata, crediting and refunds. `/v1/pricing` says which method a visitor gets (`local_payment_method`), so
the page has no country list of its own. **To add a country**, add one entry to `LOCAL_METHODS` (visitor country →
method id, button label, billing country, currency), but first check by hand that Polar really offers that method:
create a checkout in that currency, set that billing country on Polar's page and look. An entry for a method Polar
doesn't show there would only put a card form behind a button that promises something else.

**Prices as shown:** Polar adds VAT on top of a product's price. The pages show each card price with the VAT Polar
will add for the chosen EU country (`/v1/pricing`'s `vat.card_rates_pct`: each country's standard rate, whatever
`UNFRET_VAT_MODE` says about our own crypto sales), so a price never goes up at Polar's checkout; outside the EU they
say that tax is added at checkout where it applies.

**Back in another browser:** the pass (API key) for a card purchase is made in the buying browser and kept only there,
with the claim token that confirms it. A bank app or a phone can return the buyer to another browser,
which has neither. There `/checkout` reads the checkout's id from the return link and calls
`POST /v1/credits/fiat-checkouts/{checkout_id}/pass`, which rotates the paid key (a new key and recovery code, the
same id and balance; the old key stops working): once, within 24 hours of the payment, and
only while the buying browser hasn't picked the purchase up itself (its status poll with the claim token after
payment sets `collected_at`), so an old link in a browser's history can't take over a pass in use. Only a pass made
for the purchase is ever rotated: a checkout whose key had been credited before (a top-up), or got credit since (a
grant, another card order), is refused (`CHECKOUT_TOPPED_UP`), so a pass in use in the extension or on a phone is
never signed out from another browser. The buying browser, opened later, learns from the status (`reissued: true`)
that its key was replaced and forgets it. The page removes the checkout's id from the address bar at once.

**Webhook:** add an endpoint at `https://<host>/v1/webhooks/fiat` (format *Raw*), subscribed to **`order.paid`**,
**`order.refunded`**, **`refund.created`** and **`refund.updated`**. A paid order is credited once, and only if it is
for the top-up product in USD or EUR: the checks its amount before tax (`net_amount`) buys, with the bonus (the
currency is kept in `fiat_payments.currency`); anything else credits nothing and logs `polar_order_not_credited` (order id, reason, currency and
amount; never the buyer) for a person to sort out in Polar. Refunds take back the refunded share of the credits
(`refunded_amount`, before tax); a refund that settles a dispute Polar lost takes back the whole order. Polar has no
webhook for disputes themselves. Other events are acknowledged and ignored.

**Dev and production in one Polar organisation:** each site gets its own webhook endpoint (and secret), and Polar
sends every order to both. A site credits only orders whose checkout it made (its own checkout record, or the
metadata's site); another site's order answers `other_site` and leaves no trace (no balance, no payment row).

### Sharing a result

A shopper can make their own check public as a link (`unfret.shares`, migration 16), and nothing on it says who
they are. Every assessed result carries a `share_token`: an HMAC over the product address (without fragment,
credentials and tracking parameters), a hash of the result as a share shows it, whether the check included the
checkout page, the product title and an expiry (7 days). It names no account. `POST /v1/shares/preview` shows
exactly what would be public; `POST /v1/shares` stores it. Both are sent **without `Authorization`** (a request with
one is refused) and the token must match the url and the result exactly, so a share can only show a verdict Unfret
really gave for that page. A check that included the checkout page is never shared.

What is public, and stored in `shared_results`: the verdict in public wording (`unfret.public_result`: the band as
what Unfret would tell a shopper about the listing, no score, never "scam" or "fraud"), without the page's own words (a reason whose detail quotes the page keeps only its title, a quoting
headline becomes the band's catalogue sentence, flags keep their labels but not their evidence), the product title,
the shop, the product link and the day of the check. Plus a SHA-256 hash of the delete code (shown once), the expiry
(90 days, on a day boundary) and, after an objection, why it is hidden. No account, wallet, IP address, time of day
or view count; expired rows go in the hourly housekeeping. Limits: 20 shares per visitor network per day (in
memory) and a daily cap.

`/r/{id}` shows it in the link checker's presentation (the same renderer, `static/check-render.js`): "Checked by an Unfret user on …; the
page may have changed", a `nofollow` link to the product, `X-Robots-Tag: noindex` and a robots meta tag. The sharer
deletes it with `DELETE /v1/shares/{id}` and `X-Delete-Code`; a shop owner's `POST /v1/shares/{id}/object` hides it
at once, and the operator reviews it under the admin token: `GET /v1/admin/shares` (hidden ones),
`POST /v1/admin/shares/{id}/unhide`, `DELETE /v1/admin/shares/{id}`. On `/check`, "Share this result" shows the
preview, then shares through the phone's share sheet or copies the link, and shows the delete code once.

### Requests from shop owners

`/objection` tells shop owners and sellers what Unfret keeps about shops and lets them object to a result, ask for a
correction, or ask for their site's data to be removed (`unfret.objections`, migration 27). Its form posts to
`POST /v1/objections` without sign-in; what is stored is what they sent (the kind of request, the site as host and
path, the message, a reply address if given) and the day, never an IP address. Limits: 5 per visitor network per
day, in memory, and a daily cap. The operator works through `GET /v1/admin/objections`, answers by e-mail, acts
(`DELETE /v1/admin/shops/{domain}`, `POST /v1/admin/contacts/forget`, or the report queue for a wrong result) and
deletes the request (`DELETE /v1/admin/objections/{id}`); the housekeeping deletes any still open after 90 days.

### Usage statistics

The server writes one **anonymous event** per thing worth counting (`unfret.usage`, table `usage_events`): the exact
time, a `kind`, the `route` it came in by (`api`, `mcp-remote`, `extension`, `site`, `app`) and `attrs`, which may only
hold the coarse values listed per kind in `unfret.usage.KINDS`:

| Kind | Attributes |
| --- | --- |
| `pass_created` | `source` (`extension`, `website`, `android`, `mcp-oauth`, `api`), `developer`, `free_checks` (yes/no) |
| `check` | `tier`, `payment` (`free`, `pass`, `x402`), `network` (x402: `solana`, `base`), `outcome` (`ok`, `refused`, `unreadable`, `error`), `returning` (a pass more than a day old; yes/no) |
| `payment` | `method` (`card`, `solana`, `base`), `purpose` (`pass`, `x402`), `provider` (`polar`), `currency` (`usd`, `eur`, `usdc`, `sol`) |
| `mcp_tools_list`, `mcp_tool_call` | `tool` (the tool's name) |
| `oauth_authorize_shown`, `oauth_pass_created`, `oauth_connected` | none |

Never a pass, key, account or wallet (not even hashed), an IP address, a user agent, an OAuth client, or the URL or
domain of a checked page; `tests/integration/test_usage.py` fails if a column or attribute is added. `returning` is
worked out from the pass's day of creation while the event is written and stored as a yes/no only. `POST /v1/keys`
takes an optional `source` hint (else it is guessed from `Origin`: an extension origin, the site's own origin, the
Android app's user agent); it is counted, never kept with the pass. Real timestamps at Unfret's volume are less
anonymous than daily totals, and the privacy page says so. Recording never slows or fails a request: events go on a
bounded in-process queue that one background task writes in batches; a full queue or a failed write drops them
(counted, and logged as `usage_events_dropped`). Events and uptime probes are deleted after 400 days by the hourly
housekeeping. `UNFRET_USAGE_EVENTS_ENABLED=false` turns recording off.

**Dashboards** read the database through the `stats` schema only: `stats.usage_events`, `stats.uptime_probes`
(written by an uptime probe running outside the app), and aggregates over the other tables with no row per pass
(`passes_daily`, `pass_cohorts`, `card_payments_daily`, `crypto_sales_daily`, `x402_checks_daily`). Migration 37
creates the role `unfret_stats_read` (NOLOGIN, `SELECT` on those views and nothing else) and `unfret_probe_write`
(NOLOGIN, `INSERT` on `uptime_probes` only). Logging in takes a separate LOGIN role per environment, made a member by
hand with a password from that environment's secret store, never committed. On the server, for the destination's
database container (`unfret-dev-db` or `unfret-prod-db`), with the password on standard input:

```bash
# Once per environment: a login role for the dashboards (read-only) and one for the uptime probe (insert only).
read -rs PW   # from the secret store, not typed into history
printf "CREATE ROLE unfret_stats LOGIN PASSWORD '%s' IN ROLE unfret_stats_read;\n" "$PW" \
  | docker exec -i unfret-dev-db psql -q -U unfret -d unfret
# Rotating it: ALTER ROLE unfret_stats PASSWORD '...'; the same way. The probe's: unfret_probe IN ROLE unfret_probe_write.
```

### The B2B service's database role

The B2B service (`kroshtan/unfret_b2b`: keys, top-ups, x402, OAuth, the remote MCP server) uses this database during
the split. Migration 49 creates the schema `b2b` (its own migration track) and the group role `unfret_b2b_access`
(NOLOGIN): read and write on the tables the B2B code owns (passes, wallets and balances, card and crypto sales, VAT
quotes, the x402 audit, OAuth), `INSERT` on `usage_events` and upserts on `usage_counters`, `USAGE, CREATE` on
`b2b`, and nothing on the engine's other tables. The login role is made by hand per environment, its password from
that environment's secret store (dev: the `DEV_B2B_POSTGRES_PASSWORD` secret of `unfret_b2b`):

```bash
read -rs PW   # from the secret store, not typed into history
printf "CREATE ROLE unfret_b2b LOGIN PASSWORD '%s' IN ROLE unfret_b2b_access;\n" "$PW" \
  | docker exec -i unfret-dev-db psql -q -U unfret -d unfret
```

Migration 51 moves those tables into `b2b`, owned by `unfret_b2b_access`. The engine reads only the view
`b2b.legacy_pass_hashes` (a pass's id and key hash, for older store clients). The engine still connects as the
database's owner (a superuser on dev), whom no `REVOKE` can limit: a non-superuser engine role is the follow-up.

### Live stats (`/live`)

`/live` shows Unfret's numbers to anyone, `/live?stream=1` the same at 1920×1080 with no navigation and large type
for a 24/7 stream (it reloads itself once a day and keeps the last numbers when a refresh fails). Both read one
endpoint, `GET /v1/stats/live` (`unfret.live_stats`), computed at most once a minute and served with
`Cache-Control: public, max-age=60`: checks that answered today, this month and all time (`usage_counters`
`checks_quick` / `checks_deep`, a number a UTC day, written with the usage events and kept for good; migration 46
filled them from the events already recorded), free checks left today (the free pool's remainder at
`UNFRET_PUBLIC_COST_PER_CHECK_EUR`, €0.03, a check, as `/v1/pricing` counts it; never euros), funding this month against `UNFRET_LIVE_FUNDING_GOAL_EUR`
(€90; this month's rows in the free pool's ledger of donations, `free_pool_donations`: a donation added with
`make free-pool` shows within a minute), the stores' row counts, verified "Wrong result?" reports and the top ten nicknames. It also has checks a day for the
last 30 days, free deep checks given today and this month (`llm_spend_days.free_checks`) and today's whole free amount
in checks (the ring on the page). This month's donated amount shows from 5 donations on (before that `null`), so no
single gift can be read; `supporters` counts every donation so far. The page is in the site's look (Figtree from
`/static/fonts`, allowed by `font-src 'self'`); the stream has a QR code to `/support`, drawn as inline SVG. The Play
app's variant, `/live?app=play`, says nothing about support or donations and its QR code goes to the home page.

The answer is an allow-list of counts (`tests/integration/test_live.py` fails on any other field): no IP address,
pass, page, shop, report text or anything else about a person. A count under 5 is `{"value": null, "fewer_than_5":
true}`. The page has its CSS and JS inline (allowed by hash in its CSP), sets no cookie and loads nothing from another
origin.

**Nicknames** show on `/live` only once the operator approved them, with at least 5 verified reports (reports that
agreed with their page's settled answer). A nickname with an offensive word is refused when it is chosen
(`unfret.nicknames`); a new or changed one is pending. Review them with `make nicknames ARGS="list"`, then
`ARGS="approve NAME"` or `ARGS="reject NAME"` (`UNFRET_URL`, `UNFRET_ADMIN_TOKEN[_FILE]`; admin API
`GET /v1/admin/nicknames?review=pending|approved|rejected|all`, `POST /v1/admin/nicknames/{name}/approve|reject`).
The apps' leaderboard (`GET /v1/contributors/leaderboard`) still lists pending nicknames, never rejected ones.

### Pay-per-check for agents (x402)

`POST /v1/check` takes `{url, page_content?, tier: quick|deep, policy: strict|balanced|lenient}` and is paid per call
over x402 v2 with the `exact` scheme on Solana, in **wSOL** (wrapped SOL) or **USDC**. Without a
`PAYMENT-SIGNATURE` header it answers `402` with a `PAYMENT-REQUIRED` header listing wSOL first, then USDC. The client
signs a transaction that pays the price into the **hot wallet**'s token account for that mint: a plain `TransferChecked` from a standard
wallet, or **a smart wallet** (Squads and other program-controlled wallets) paying by CPI. Unfret co-signs as **fee
payer** with the same hot wallet (agents pay only the price: quick $0.01, deep one check, $0.20), submits it and waits
for confirmation (`upfront` flow), then runs the analysis and answers with `{action: allow|warn|block, risk_score,
confidence, flags, model_version, …}` plus `PAYMENT-RESPONSE`, scored by the trained scorer. `warn` means "ask your
human". Under `balanced` and `lenient` an agent is never warned about a page a shopper would see as "reliable" or
"concerns" (the `band`); `strict` warns from risk 0.25 whatever the band. A page that can't be fetched is refused
before any money moves. Nothing about the payment or the page is stored.

The two tiers (`QUICK_SKILLS` in `src/unfret/verdict.py`; each 402 option says what it buys in
`extra.includes`, as do `/.well-known/x402` and `/llms.txt`):

| | quick ($0.01) | deep ($0.20) |
| --- | --- | --- |
| What runs | The page itself, by rules: `listing`, `pricing` (on-page discount checks, no price history), `html_source_signals`, `dark_patterns`, `injection`, `eu_registry` (no VIES), `us_identity`, `shop_policies`, `shop_links` (our own fingerprint store) | Everything: the same analysis as `/v1/analyze` and the extension, adding the LLM read (`content`), `reviews`, `reverse_image`, the price history, `domain_age` and VIES |
| LLM / image index | Never (classification by rules: a page without a product and a price is not assessed, and refunded); after the answer, the page's photo, price and reviews are recorded for later checks, not looked up | Yes |
| Scorer | `model-quick.json`, trained on the quick features only (`evals.train --quick`, variant C) | `model.json` |
| TEST (333 pages) | AUC 0.746 (US 0.782, EU 0.673; storefronts 0.769); legit flagged 29/143; recall 0.60 | AUC 0.894 (US 0.964, EU 0.828; storefronts 0.836); legit flagged 25/143; recall 0.82 |

Quick is a first-pass filter: it catches what a page shows by itself (dropshipping and review-import apps, fake
discounts, timers, pre-ticked add-ons, text aimed at AI, missing legal information, dropshipping terms), and misses
what only reading the listing, its reviews or its photo reveals. Check what matters with deep.

Each `accepts` option names the network in CAIP-2 form (`solana:EtWTRABZaYq6iMfeYKouRu166VU2xqa1` on devnet), as do
`/.well-known/x402` (`network`, with the cluster name in `network_name`) and `/llms.txt`. Its `extra` carries the
mint's `decimals` (9 for wSOL, 6 for USDC), `quoteToleranceBps` (how far a payment may be from this quote: 200 for
wSOL, 0 for USDC; clients should re-fetch the 402 right before paying), `constraints` (below) and `feeCapNote`:
`constraints.maxPriorityFeeLamports` is in lamports on every option, USDC included, because the hot wallet pays the
fee in SOL; it is `UNFRET_X402_MAX_PRIORITY_FEE_BPS` of the tier's dollar price converted at the SOL/USD quote. A
refused payment answers `402` again with `error` saying why; when the simulation failed (`simulation_failed`) it adds
`reason`, a short cause derived from the simulation's error and logs: `insufficient_funds`,
`source_token_account_missing`, `mint_mismatch`, `owner_mismatch`, `account_not_found`, `blockhash_not_found`, the
error class in snake case (`invalid_account_data`) or `custom_program_error_<code>` for another program's own error.

**Ownership proof.** x402 directories (x402scan) mark an origin as verified when its `payTo` key signed the origin.
While x402 is on, the server signs the origin of `UNFRET_PUBLIC_BASE_URL` (`https://unfret.net`: no trailing slash,
as a browser's `URL.origin`) with the hot wallet's key, in process, once per start (`unfret.x402.ownership`). The
signature (ed25519 over the origin's UTF-8 bytes, base58) is published as `ownershipProofs` in the OpenAPI document
(`x-agentcash-provenance` and `x-discovery`) and in `/.well-known/x402`, one per `payTo` key the server holds; a new
hot key gives a new proof at the next start, and with x402 off there is none. The key signs nothing else this way:
only a bare origin, far too short to parse as a transaction. Anyone can check it against the hot wallet's address
(the `payTo` of the 402's Solana options). While Base is on, a second proof follows: the origin signed by the Base hot
wallet as an EIP-191 `personal_sign` message (`0x` hex; the message prefix keeps it from ever being a transaction),
checked against Base's `payTo`.

Verification is behaviour-based, so any program instructions are accepted as long as: the hot wallet appears in no
instruction (it only pays the fee); every other required signature is present and valid; compute units and priority
fee stay within `UNFRET_X402_MAX_COMPUTE_UNITS` / `UNFRET_X402_MAX_COMPUTE_UNIT_PRICE_MICROLAMPORTS`; there is exactly
one memo; no signature precompiles; the transaction fits a packet; and a simulation shows the hot wallet's token
account growing by exactly the accepted amount with the hot wallet paying no more than the fee.

The hot wallet pays the fee of every transaction it submits, even one that fails on chain, so a payment must not be
able to pass the simulation and then fail. It may reference no slot-dependent sysvar (`Clock`, `SlotHashes`,
`SlotHistory`, `RecentBlockhashes`, `EpochRewards`) and use no address lookup table, and every program it runs, top
level or by CPI (from the simulation), must be a known wallet program: System, Token, ATA, Compute Budget, Memo,
Squads v3 and v4, Lighthouse, plus `UNFRET_X402_EXTRA_PROGRAMS`. An allowlist is needed because any other program
could branch on the slot through the `Clock` syscall, which no account check sees. Its priority fee is capped at
`UNFRET_X402_MAX_PRIORITY_FEE_BPS` (5%) of the tier's price. What remains, such as a payer racing its own payment, is
bounded by a breaker: after `UNFRET_X402_BREAKER_PER_PAYER` (3) failed settlements in an hour from one wallet,
`UNFRET_X402_BREAKER_PER_IP` (5) from one visitor network (IPv6 per /64) or `UNFRET_X402_BREAKER_GLOBAL` (20) in
total, `/v1/check` answers `503 SETTLEMENTS_PAUSED` with `Retry-After` (a global trip also raises the
`settlements_failing` alert).

**Prices are canonical in US dollars** (`UNFRET_X402_PRICE_*_USD_MICROS`, `UNFRET_ANALYSIS_PRICE_USD_MICROS`; one
dollar = 1,000,000, which is also USDC's base unit). USDC pays them exactly. SOL amounts are those prices converted at
quote time with Pyth's SOL/USD price (rounded up), read on chain from the Pyth receiver's `PriceUpdateV2` account
(`UNFRET_PYTH_SOL_USD_ACCOUNT`): fully verified, at most `UNFRET_PYTH_MAX_AGE_S` (60 s) old, confidence at most
`UNFRET_PYTH_MAX_CONF_BPS` (1%). wSOL isn't offered while the oracle fails those checks (the 402 then lists USDC
only, or answers 503 `PRICE_UNAVAILABLE` if the USDC account doesn't exist yet); a wSOL payment may be up to
`UNFRET_QUOTE_TOLERANCE_BPS` (2%) off the current quote, since the price moves between the 402 and the payment. On
devnet the oracle is read from mainnet (Pyth's devnet copy updates too rarely).
All prices come from one place, `unfret.prices.PriceBook`. After settlement the real
on-chain delta is checked again; a mismatch gets no analysis and raises an alert. If the analysis fails or takes
longer than `UNFRET_X402_ANALYSIS_TIMEOUT_S` (60 s) after a payment settled, or the page can't be assessed (score
`-1`), the price is refunded as credits to the paying wallet (never as an outgoing transfer), usable after signing in
with it. A payment submitted but not confirmed in time answers `402 SETTLEMENT_PENDING` with its signature; if it
lands within two minutes its price is credited the same way. Retrying with the same payment returns the same answer
for 15 minutes (concurrent retries wait for the first) and is never charged twice. Bot-check interstitials
(Cloudflare, DataDome, PerimeterX, Amazon) are refused as `422 PAGE_BLOCKED` before any money moves, and
`/v1/check` takes `UNFRET_X402_CHECK_PER_MINUTE` (30) requests per visitor network.

**With an Unfret pass instead of a wallet.** `POST /v1/check` also takes `Authorization: Bearer ufk_…` (an Unfret
pass, `POST /v1/keys`) in place of a payment, charged like `/v1/analyze`: a deep check uses one of the pass's checks
(free ones first, from the same daily budget, then bought ones), a quick check is free (`UNFRET_QUICK_CHECKS_PER_MINUTE`
per pass), and a cached answer costs a deep check like a fresh one, except for the pass that paid for that listing
within the hour. A page that can't be read, assessed or analysed is given back. The verdict is the same, plus
`charged`, `free_check`, `balance_usd_micros` and `free_checks_left`; no `PAYMENT-RESPONSE`. A request that carries
`PAYMENT-SIGNATURE` is always an x402 payment, and one without either header gets the `402` above whatever its body
(even none, as directories probe); the body is validated (`422`) only with a payment or a pass. A
**developer pass** (`POST /v1/keys` with `"developer": true`) comes with `UNFRET_DEVELOPER_FREE_CHECKS` (20) free deep
checks, one a day per visitor network. The pass keeps a flag (`api_keys.developer`, migration 34) and its free checks
count on `/v1/check` only (the API, the MCP server, the clients): on `/v1/analyze` (the website, the extension, the
phone app) it is a pass without free checks, so bought checks pay there and without them it gets the `402` an empty
pass gets. `GET /v1/credits` shows them apart, as `api_free_checks_remaining`, and leaves them out of
`checks_remaining`. Passes made before the flag have it off and work as before. A developer pass is for trying
Unfret out, and two things keep a script that keeps making new ones from costing shoppers anything: its free checks
come out of their own day's budget (`UNFRET_DEVELOPER_FREE_DAILY_BUDGET_EUR`, counter `developer_free_checks`), never
the shoppers' (once it is used, a developer pass with only free checks gets `402 INSUFFICIENT_CREDITS`, "Today's free
developer checks are used up; they're back at 00:00 UTC. Bought checks still work."), and it needs a developer
challenge (`GET /v1/keys/challenge?developer=true`), `UNFRET_DEVELOPER_POW_EXTRA_BITS` (4) harder than an ordinary
pass's.

Every error from the API is JSON with `detail` and `error_code` (validation errors add `errors`). For `/v1/check`:

| error_code | HTTP | charged | what to do |
| --- | --- | --- | --- |
| `PAYMENT_REQUIRED` | 402 | no | pay one of `accepts` and retry with PAYMENT-SIGNATURE; `error` says why (`reason`: why a simulation failed) |
| `INVALID_PAYMENT` | 400 | no | the PAYMENT-SIGNATURE header couldn't be decoded |
| `INVALID_API_KEY` | 401 | no | the Authorization header isn't a valid Unfret pass (unknown, replaced with its backup code, or retired): fix it, or pay with x402 |
| `INSUFFICIENT_CREDITS` | 402 | no | the pass has no checks left: top it up, or pay with x402 |
| `VALIDATION_ERROR` | 422 | no | fix the request body (see `errors`); checked only with a payment or a pass |
| `PAGE_UNAVAILABLE` | 422 | no | the page couldn't be fetched: send page_content |
| `PAGE_BLOCKED` | 422 | no | the page is a bot check: send the real page as page_content |
| `RATE_LIMITED` | 429 | no | wait Retry-After seconds |
| `PRICE_UNAVAILABLE` | 503 | no | nothing can be priced right now: retry after Retry-After |
| `SETTLEMENTS_PAUSED` | 503 | no | too many failed settlements: retry after Retry-After |
| `SERVICE_UNAVAILABLE` | 503 | no | payments or analysis are off: retry later |
| `SETTLEMENT_FAILED` | 402 | no | the network refused the payment (`reason` on Base): pay again |
| `SETTLEMENT_PENDING` | 402 | maybe | Solana: don't pay again; if it lands within 2 min its price is credited |
| `SETTLEMENT_MISMATCH` | 402 | yes | it landed differently than required: no verdict (alerted) |
| `GATEWAY_TIMEOUT` | 504 | refunded / no | the analysis timed out: Solana credits the price to the paying wallet; Base never settled it |
| `INTERNAL_ERROR` | 500 | refunded / no | the analysis failed: Solana credits the price to the paying wallet; Base never settled it |

Money flows through, and nothing is ever swapped: SOL reaches the cold wallet as SOL and USDC as USDC (converting it is
the operator's business, outside the product). A background sweep (one atomic transaction) unwraps the hot wallet's
wSOL, recreates its wSOL account, creates its USDC account if missing, and sends everything above
`UNFRET_SWEEP_RESERVE_LAMPORTS` (0.01 SOL) to `UNFRET_COLD_ADDRESS` once the hot wallet holds more than
`UNFRET_SWEEP_THRESHOLD_LAMPORTS` (0.1 SOL). A second sweep moves all of the hot wallet's USDC into the cold address's
USDC account once it holds `UNFRET_USDC_SWEEP_THRESHOLD_UNITS` (5 USDC), or at least 0.5 USDC older than a day: an
idempotent create of that account (the hot wallet pays its rent, and waits while that would take its SOL under the fee
reserve) and one `TransferChecked`, on mainnet and devnet alike. All signing goes through one function that accepts only
verified payments (as fee payer, never referenced by an instruction) and those two sweep shapes, re-checked instruction
by instruction against the cold address. Alerts are logged at error level and counted in readiness (named, with the
balances, for `Authorization: Bearer $UNFRET_ADMIN_TOKEN`): value stuck above 1.5x the threshold (sweeps failing), SOL
for fees below `UNFRET_X402_MIN_FEE_LAMPORTS` (payments pause), USDC piling up beyond 3x its sweep threshold, and any
value leaving the hot wallet except to cold or cold's USDC account (a token transfer by the hot wallet is accepted only
as a `transferChecked` of USDC into cold's USDC account, so a swap is flagged too; payments pause, a compromise
signal). The audit pages through
every transaction since the last one it checked, skipping failed ones and ones the hot wallet didn't sign (neither can
move its value). Its cursor and every flagged transaction are kept in the database (per hot wallet), so a restart
continues where the last process stopped instead of reading the wallet's history again, and an alarm stays raised
across restarts; only the very first audit of a hot wallet, with no cursor yet, looks at its newest 100 transactions.
A compromise signal and post-settlement mismatches stay raised until the operator, having checked the flagged
transactions (and rotated the hot wallet if it was real), clears them. Readiness only counts the alerts; the operator
lists each transaction with its reason (`signature`, `reason`, `found_at`), then clears:

```bash
curl -H "Authorization: Bearer $UNFRET_ADMIN_TOKEN" https://…/v1/admin/x402/alerts
curl -X POST -H "Authorization: Bearer $UNFRET_ADMIN_TOKEN" https://…/v1/admin/x402/clear-alerts
```

A cleared transaction doesn't raise the alarm again when it is audited a second time; a new one always does.

**Changing the cold address.** Sweeps to the old cold address are in the hot wallet's history, and once
`UNFRET_COLD_ADDRESS` names another wallet the audit would take them for theft (an audit without a cursor, such as a
new database, reads them again). Declare the old one, with the moment sweeps to it stopped:

1. Note when the last sweep to the old address landed (an explorer, or `x402_sweep` / `x402_usdc_sweep` in the log).
2. Set `UNFRET_COLD_ADDRESS` to the new wallet, and add the old one to `UNFRET_FORMER_COLD_ADDRESSES`
   (comma-separated public addresses) with `UNFRET_FORMER_COLD_UNTIL` (ISO 8601 with a time zone, e.g.
   `2026-11-16T06:00:00Z`): a moment after that last sweep and before the new address takes over. Both are public,
   so they can go in the deploy file's clear environment. Start-up refuses former addresses without a cut-off, an
   address that isn't a public key, and the cold address itself as a former one.
3. Deploy, and check readiness with the operator token: `x402` is `ok`.

Outflows to a former cold address (SOL, and USDC into its USDC account) are accepted only from transactions whose block
time is before both the cut-off and the start of the running process: everything the service signs goes to the
current cold address, so a later outflow to an old wallet (which might be abandoned, or why the address was changed) is
flagged like any other, marked "a former cold address, after its cut-off", and so is a transaction without a block
time. Keep the cut-off tight: it is the window in which a stolen hot key could drain to the old wallet unnoticed. When
the cold address changes again, add that one too and move the cut-off to the newer change.

#### USDC on Base

`/v1/check` also takes **USDC on Base**, off by default (`UNFRET_X402_BASE_ENABLED=false`). While it is off nothing
about x402 changes. While it is on, the 402 lists one more option after Solana's: the `exact` scheme on
`eip155:84532` (Base Sepolia, the default `UNFRET_BASE_NETWORK`) or `eip155:8453` (Base mainnet, refused unless
`UNFRET_X402_BASE_ALLOW_MAINNET=true`), Circle's USDC, the tier's dollar price exactly (6 decimals, the same amount as
Solana's USDC option), `payTo` = the Base hot wallet (the address of `UNFRET_X402_BASE_HOT_KEY`),
`maxTimeoutSeconds` 300, and the token's EIP-712 domain in
`extra.name` / `extra.version` (`USDC`/`2` on Sepolia, `USD Coin`/`2` on mainnet, read from the contracts). The payer
signs an EIP-3009 `transferWithAuthorization`; a **facilitator** checks it (`/verify`) and submits it, paying the gas
(`/settle`). Neither Unfret nor the facilitator can change the amount or recipient, which the payer signed. The
default facilitator is Coinbase's (CDP, `UNFRET_BASE_FACILITATOR_URL` =
`https://api.cdp.coinbase.com/platform/v2/x402`), authenticated with a CDP secret API key
(`UNFRET_CDP_API_KEY_ID`, and an **Ed25519** `UNFRET_CDP_API_KEY_SECRET`, CDP's default key type; an ECDSA key leaves
Base off as `misconfigured`). Any other facilitator URL is used without a key (`https://x402.org/facilitator`:
Base Sepolia only). CDP settles 1,000 transactions a month free, then $0.001 each (verification is free).

- **A hot wallet, swept to cold, as on Solana.** `payTo` is the Base hot wallet: the address of
  `UNFRET_X402_BASE_HOT_KEY` (`0x` and 64 hex digits; a secret, never logged, never in the image or the repository).
  `UNFRET_BASE_PAY_TO` is optional: set to the hot wallet's address, it checks that the right key is deployed (a
  mismatch leaves Base `misconfigured`). The cold wallet, `UNFRET_BASE_COLD_ADDRESS`, is a plain public address whose
  key the server never holds, and not tied to the hot key: a software wallet now, a hardware wallet later, swapped
  by changing that one setting (see "Changing the Base cold address"). Addresses are checked at start-up (EIP-55
  checksum when mixed-case): a typo leaves Base `misconfigured` rather than paying into it, and so do a hot wallet
  that is the cold address or a former one. Base is off unless `UNFRET_X402_BASE_ENABLED`, the hot key and the cold
  address are all set.
- **Sweeps.** Once the hot wallet holds `UNFRET_BASE_USDC_SWEEP_THRESHOLD_UNITS` (5 USDC), or at least
  `UNFRET_BASE_USDC_SWEEP_DUST_UNITS` (0.5 USDC) with nothing swept for `UNFRET_BASE_USDC_SWEEP_MAX_INTERVAL_S` (a
  day), all of its USDC goes to the cold address as USDC in one transaction, `USDC.transfer(cold, balance)`, checked
  each `sweep_interval_s`. It is the only transaction the server ever signs on Base: one function signs, and it
  accepts only that shape, re-checked field by field (an EIP-1559 transaction on this chain to the USDC contract, no
  ETH value, no access list, `transfer` to the cold address, gas and fee within the caps). The gas is paid from the
  hot wallet's own ETH (a USDC transfer on Base costs a small fraction of a cent): keep a little ETH on it, about
  0.0005 ETH lasts many sweeps; below `UNFRET_BASE_MIN_GAS_WEI` (0.00001 ETH) `fee_reserve_low` asks for more, and
  a sweep the ETH can't pay waits. Payments go on meanwhile (the facilitator pays their gas), and USDC piling up
  beyond three times the threshold raises `usdc_above_threshold`. (A gasless sweep, a `transferWithAuthorization`
  the facilitator submits, isn't used: Coinbase documents its facilitator for settling x402 payments and says
  nothing of other transfers, each settlement is billed and may list the endpoint in its Bazaar, and the treasury
  would depend on a third party.) Fees: twice the latest base fee plus the node's suggested tip, waiting while that
  is above `UNFRET_BASE_MAX_FEE_PER_GAS_WEI` (1 gwei); the gas limit is the estimate plus 30%, at most
  `UNFRET_BASE_SWEEP_MAX_GAS` (120,000; the estimate itself runs the transfer against the latest state). One sweep
  at a time, across processes too (a Postgres advisory lock), and none while a transaction from the hot wallet is
  still unmined; each nonce can only be used once, so a retry never pays twice. The receipt is read from Base: it
  must show the USDC `Transfer` of the whole amount from the hot wallet to cold. A failed or refused sweep is logged
  at error level and retried after twice the interval, doubling up to an hour; three failures in a row raise
  `sweep_failing`.
- **Settled only when there is an answer** (x402's default `authorization` flow, unlike Solana's `upfront`): local
  checks (the option, recipient, exact value, a 32-byte nonce, `validBefore` at least the analysis timeout plus a
  minute ahead), the facilitator's `/verify` (signature, balance, simulation), fetching and analysing, then `/settle`.
  An unreadable page (`422`), a failed analysis (`500`/`504`, "you were not charged") or a page that can't be
  assessed (`200`, `"charged": false`) is never settled, so nothing on Base needs refunding. A settlement that was
  broadcast but not confirmed still gets its answer, with `PAYMENT-RESPONSE` `errorReason: "settlement_pending"`; a
  refused one answers `402 SETTLEMENT_FAILED` with `reason` and no verdict; each counts toward the same breaker. A
  facilitator that can't be reached at all answers `503 SERVICE_UNAVAILABLE` (nothing was sent, nothing charged).
- **Checked on chain.** After `/settle`, the transaction's receipt is read from Base (`UNFRET_BASE_RPC_URL`; the
  network's public RPC when empty): it must show the USDC `Transfer` from the payer to `payTo` of exactly the price
  and the authorization's `AuthorizationUsed`. Without a receipt, the authorization's state on chain decides. Anything
  else is `SETTLEMENT_MISMATCH`, no verdict, and the sticky `post_settlement_mismatch` alert.
- **Replays.** The same authorization (payer and nonce) gets the same answer for 15 minutes and is settled once; the
  USDC contract refuses a used nonce anyway.
- **Outflow audit.** Every `sweep_interval_s` the USDC contract's logs are read for `Transfer` and `Approval` events
  with the hot wallet as the first address, from the last audited block to `UNFRET_BASE_AUDIT_CONFIRMATIONS` (5)
  behind the head, in chunks of 1,000 blocks (a backlog over ten chunks is skipped and flagged). A transfer anywhere
  but the cold address (or a declared former one, before its cut-off), or any approval, raises
  `outflow_to_non_cold`: Base payments pause (`compromise_suspected`) until the operator clears it. ETH leaves an
  account only through a transaction its key signs, so the audit also reads the hot wallet's nonce: it may grow only
  by the sweeps to cold in those logs (and sweeps of this process that reverted); any other transaction the key
  signed (ETH sent anywhere, a call to any contract) raises the same alarm, and so does code at the hot wallet's
  address (an EIP-7702 delegation). Sweeping goes on while the alarm is raised: moving what is left to cold is the
  right thing to do with a stolen key. Zero-value transfers (anyone can make one "from" any address:
  address-poisoning spam) and zero approvals (revocations) are ignored. The cursor (block and nonce) and the flags
  live in the same tables as Solana's, keyed `<network>:<hot wallet>`, so an alarm survives restarts.
  `GET /v1/admin/x402/alerts` lists them under `base` (with the hot wallet, the cold address, its USDC and ETH);
  `POST /v1/admin/x402/clear-alerts?network=base` clears them (no `network`: both). After a real compromise: move
  what is left, deploy a new `UNFRET_X402_BASE_HOT_KEY` (a new `payTo`; the cold address stays), then clear.
- **Discovery.** With Base on, the 402 carries the Bazaar extension (`extensions.bazaar`: the request body and an
  example verdict, with its JSON Schema) and the resource's `tags` and `iconUrl`; Unfret sends its own copy of both
  with every settlement, so Coinbase's facilitator lists `/v1/check` in its Bazaar after the first settled payment
  (about 15 minutes later, testnet included). `/.well-known/x402` gains `networks` (Solana's top-level fields are
  unchanged), `/llms.txt` an "On Base" section, and `/developers` names both networks.

Readiness reports `x402_base` (`off`, `ok`, `mainnet_refused`, `misconfigured`, `rpc_unavailable`,
`compromise_suspected`) and `x402_base_alert_count`; with the operator token also the alerts and the hot wallet's
USDC and ETH (`base_hot_usdc_units`, `base_hot_eth_wei`).

**Changing the Base cold address** (a new software wallet, or the move to a hardware wallet) needs no new key: the
hot wallet and `payTo` stay the same. Sweeps to the old address are in the hot wallet's history, so declare it, as
on Solana:

1. Check that no sweep is pending (readiness with the operator token: no `sweep_failing`) and note when the last
   sweep to the old address landed (an explorer, or `x402_base_sweep` in the log).
2. Set `UNFRET_BASE_COLD_ADDRESS` to the new wallet, and add the old one to `UNFRET_BASE_FORMER_COLD_ADDRESSES`
   (comma-separated) with `UNFRET_BASE_FORMER_COLD_UNTIL` (ISO 8601 with a time zone): a moment after that last
   sweep and before the new address takes over. Both are public, so they can go in the deploy file's clear
   environment. Start-up refuses former addresses without a cut-off, one that isn't an EVM address, and the cold
   address (or the hot wallet) as a former one.
3. Deploy, and check readiness with the operator token: `x402_base` is `ok`.

A transfer to a former cold address counts as a sweep only if its block time is before both the cut-off and the start
of the running process; later it is flagged like any other, marked "a former cold address, after its cut-off".
`make e2e-base` (marker `e2e_base`, never part of the dev sweep or the production gate) checks against Base Sepolia:
with `UNFRET_E2E_BASE_FACILITATOR_URL` (plus `UNFRET_E2E_CDP_API_KEY_ID` / `_SECRET` for CDP), that the facilitator
takes Unfret's payment shape (a throwaway, unfunded payer gets as far as the balance check); with
`UNFRET_E2E_BASE_PAYER_KEY` (a Base Sepolia key holding test USDC), a quick check on dev paid in USDC on Base,
confirmed on chain and answered once for a retried payment; with `UNFRET_E2E_BASE_HOT_KEY` (a throwaway Base Sepolia
key holding a little Sepolia ETH and at least 0.5 test USDC; never a mainnet key, nor dev's own hot key) and
`UNFRET_E2E_BASE_COLD_ADDRESS`, one real sweep of that key's USDC to the cold address, then a clean audit. The MCP
server (`mcp/`) pays on Base too, from `UNFRET_MCP_BASE_KEY` (Base mainnet unless `UNFRET_MCP_BASE_NETWORK=base-sepolia`);
its own e2e, `mcp/tests/test_e2e_base.py`, pays a quick check on dev with the same `UNFRET_E2E_BASE_PAYER_KEY`.

`make e2e-oauth` (marker `e2e_oauth`, never part of the dev sweep or the production gate) signs in to dev's `/mcp`
with `UNFRET_E2E_OAUTH_URL=https://dev.unfret.net` exactly as Claude's connector does (production's host is refused):
lazy sign-in and the 401 that starts it, discovery, claude.ai's and Claude Code's real Client ID Metadata Documents
and DCR, the sign-in page's Continue (the proof of work solved by the test) and pasted-pass paths, the code exchange,
refresh rotation past the grace, revocation and the error shapes. Free checks only; each run makes one pass on dev.

The Solana side is off (`503`, or Base alone) until `UNFRET_HOT_WALLET_KEY` and `UNFRET_COLD_ADDRESS` (a cold wallet;
the server never holds its key) are set. Devnet is the default, and mainnet needs `UNFRET_X402_ALLOW_MAINNET=true`. Run one instance:
Solana's sweeper isn't coordinated across processes (Base's is). [`mcp/`](mcp/) is an MIT-licensed MCP server that pays these checks from an agent's own wallet within a
spend cap, or from an Unfret pass (`UNFRET_PASS`): `uvx unfret-mcp` from PyPI, listed in the MCP Registry as
`net.unfret/mcp`, released by the manual "Publish MCP server" workflow (`.forgejo/workflows/publish-mcp.yaml`).

### Remote MCP server (`/mcp`)

The API also serves MCP itself, over streamable HTTP at **`/mcp`** (`src/unfret/mcp_remote.py`), for hosted clients
that can't run a local process (Claude's connectors and the like). It is part of this service rather than a separate
one: its tools call the API's own routes in-process (`POST /v1/check`, `GET /v1/credits`, `GET /v1/pricing`) as the
MCP request's caller, so a check from MCP is authenticated, limited and charged by exactly the code behind
`/v1/check`, and there is nothing extra to deploy. The transport is **stateless with JSON responses** (the SDK's
`stateless_http`, `json_response`): any process can answer any request, and a deploy drops no sessions. It speaks the
current protocol (2026-07-28) and the initialize handshake of earlier versions.

It takes **an Unfret pass**: `Authorization: Bearer ufk_…`, or an OAuth access token for one while OAuth is on (below),
checked before the MCP layer (401 with `WWW-Authenticate: Bearer realm="Unfret"` otherwise, plus `resource_metadata`
while OAuth is on; too many bad passes from one network get 429 first). It never pays
from a wallet and has no code that could (the tools call only `POST /v1/check`, `GET /v1/credits` and
`GET /v1/pricing`, with nothing but the pass; a payment header sent to `/mcp` is never passed on): quick checks are
free, deep checks use one of the pass's checks, as on
`/v1/check` with a pass (where `/v1/check`'s per-minute limit counts per pass, so agents behind one host network don't
share it). Tools, each with a title, a one-sentence description and explicit `readOnlyHint` / `destructiveHint` /
`idempotentHint` / `openWorldHint`; the free check and the one that spends are separate tools, so a client can let the
free one run without asking:

| Tool | Hints | |
| --- | --- | --- |
| `check_store_quick` (`url`, `policy`, `page_content`) | read-only, not destructive, idempotent (free), open world (reads a third-party page) | The verdict; or `status` (`page_unreadable`, `unavailable`, …) with a `next_step` |
| `check_store_deep` (`url`, `policy`, `page_content`) | not read-only (uses one of the pass's checks), not destructive, not idempotent (a repeat can use another), open world | The verdict, `charged` and what the pass has left; or `status` (`no_checks_left`, …) with a `next_step` |
| `get_checks_left` | read-only, not destructive, idempotent, closed world | Deep checks left (free and bought), whether free ones are paused, where to buy more |
| `get_pricing` | read-only, not destructive, idempotent, closed world | `GET /v1/pricing` |

```json
{"mcpServers": {"unfret": {"type": "http", "url": "https://unfret.net/mcp",
  "headers": {"Authorization": "Bearer ufk_…"}}}}
```

#### Signing in with OAuth (`UNFRET_MCP_OAUTH_ENABLED`)

Claude's connector directory lists remote servers that need an account only with OAuth (a fixed header is a beta for
a few organizations), so with `UNFRET_MCP_OAUTH_ENABLED=true` (on in dev) Unfret is also its own **OAuth 2.1
authorization server** for `/mcp` (`src/unfret/oauth.py`, `src/unfret/routes/oauth.py`). A client that adds
`https://unfret.net/mcp` with no header gets the 401 with
`WWW-Authenticate: Bearer realm="Unfret", resource_metadata="…/.well-known/oauth-protected-resource/mcp", scope="checks"`
and signs in:

| | |
| --- | --- |
| Discovery | `/.well-known/oauth-protected-resource[/mcp]` (RFC 9728: `resource` is `<base>/mcp`), `/.well-known/oauth-authorization-server` (RFC 8414) |
| Clients | Public only (`token_endpoint_auth_method: none`). A **Client ID Metadata Document** (an HTTPS `client_id`, fetched through `net.fetch_public`, cached 5 minutes; the page names its host) or **Dynamic Client Registration** (`POST /oauth/register`, generous per network since Claude registers from Anthropic's servers, capped per day; clients left without a grant go after 30 days) |
| Redirect URIs | Exactly `UNFRET_MCP_OAUTH_REDIRECT_URIS` (Claude's `https://claude.ai/api/mcp/auth_callback` and the `claude.com` one) or a loopback address on any port (`127.0.0.1`, `[::1]`, `localhost`: Claude Code). Anything else is refused at registration and on the page, never redirected to |
| `/oauth/authorize` | The page (US English): who asks, where it goes back to (a warning for loopback), and one **Continue** button that makes a pass for the connection (the same proof of work, solved in the background as the page opens, per-network limits and free checks as a new extension pass: `routes.keys.issue_pass`; the free checks are named only while the network would still get them), then shows the pass and backup code once, folded away, under "Continue to claude.ai". Pasting a pass one already has is the second option. PKCE S256 is required; the response carries `iss` (RFC 9207). Its CSP allows forms only to this site and the client's redirect origin, no framing |
| `/oauth/token` | Form-encoded. `authorization_code` (PKCE checked; a code works once, for 5 minutes, for its client and redirect URI; using it again revokes what it gave) and `refresh_token` (rotated on every use; the rotated-away token presented again within a minute, as a concurrent refresh or a retry after a lost response, gets the same tokens again; presented later, or an older one at any time, it revokes the grant). Access tokens `ufat_…` last an hour, refresh tokens `ufrt_…` 30 days unused |
| `/oauth/revoke` | RFC 7009, either token |

A grant is bound to the pass's current key hash, so replacing the pass from its backup code ends it, and retiring the
pass deletes it. Only SHA-256 hashes of codes and tokens are stored (`oauth_codes`, `oauth_grants`, with the pass's id
and expiry times; `oauth_clients` keeps a registered client's name and redirect URIs). The tokens work at `/mcp` and
nowhere else: a tool call made for an OAuth caller reaches `/v1/check` and `/v1/credits` in-process with a one-off
stand-in for the pass (`keys.internal_pass`, in memory for that call only), since the pass itself is never known.
Signing in has no payment and no x402; the tools and their route allowlist are the same as with a pass. **Lazy sign-in:** while OAuth is on, a request without
any credential may connect (`initialize`, `server/discover`, `ping`, notifications), list the tools and call
`get_pricing` (`mcp_remote.OPEN_METHODS`, `OPEN_TOOLS`; the JSON-RPC body is read before the MCP layer, at most 64 KB);
a check or `get_checks_left` gets the 401 with `error="invalid_token"` and `resource_metadata`, which makes Claude show
its Connect card and retry the call after sign-in (the directory's "Required when the server asks"). Those 401s and
expired tokens don't count as bad passes, since they come from a client's shared servers. While the setting is off,
every `/oauth/*` and `/.well-known/oauth-*` route is 404 and `/mcp` takes passes only, as before. Production turns it
on with one line, `UNFRET_MCP_OAUTH_ENABLED: "true"` in `config/deploy.production.yml`.
[`/developers/claude`](https://unfret.net/developers/claude) is the connector's documentation for people using it in
Claude (adding it, signing in, the tools, costs, example prompts, troubleshooting, support); it is served only while
OAuth is on.

### Clients (`clients/`)

Two minimal clients, MIT licensed, each `check(url) → allow / warn / block` with an Unfret pass, mapped from the four
verdicts (Looks fine → allow, Worth a look → warn, Think twice and Serious concerns → block; the mapping is a
configurable policy), plus `checks_left` and a `new_developer_pass` helper that solves the proof of work. Only the
Python client is published (PyPI); the TypeScript one is a reference to copy into a project, not an npm package, and
every other language has [`/developers/http`](https://unfret.net/developers/http) (plain HTTP, with examples in curl,
JavaScript, Go and PHP that the tests run against the server's own checks):

| | Package | |
| --- | --- | --- |
| [`clients/python`](clients/python) | `unfret-client` (import `unfret_client`; sync and asyncio, on `httpx`) | `uv run --project clients/python pytest clients/python/tests` |
| [`clients/typescript`](clients/typescript) | reference client to copy, not on npm (ESM, no dependencies: `fetch` and Web Crypto) | `cd clients/typescript && npm ci && npm test` |

They are named `unfret-client` rather than `unfret` because `unfret` is this backend's own package. Unit tests run in
CI; the live tests run against a server and make a developer pass there:
`UNFRET_LIVE_URL=https://dev.unfret.net uv run --project clients/python pytest clients/python/tests -m live` and
`UNFRET_LIVE_URL=https://dev.unfret.net npm run test:live`.
The Python client is published to PyPI by the manual "Publish clients" workflow
(`.forgejo/workflows/publish-clients.yaml`; repo secret `PYPI_CLIENT_TOKEN`); after its first upload, set
`PYTHON_CLIENT_ON_PYPI` in `src/unfret/clients_info.py` so `/developers` and `/llms.txt` stop offering the source
install.

### Examples: a pass and x402 (`examples/python`, `examples/typescript`)

Copy-paste clients for `POST /v1/check`, MIT licensed, one file each, in Python and TypeScript: `pass_check` (a
pass; makes a developer pass when there is none), `x402_solana` (USDC or wSOL on Solana) and `x402_base` (USDC on Base,
EIP-3009). The x402 ones use Coinbase's official SDKs unchanged (`x402` on PyPI; `@x402/fetch`, `@x402/svm`,
`@x402/evm` on npm): this server's 402 is standard x402 v2, and the SDKs' Solana transaction (compute budget,
`TransferChecked`, one memo, `extra.feePayer` as fee payer) is the shape the verifier accepts. Keys come from the
environment; dev (Solana devnet, Base Sepolia) is the default and `UNFRET_ENV=production` switches to unfret.net.
Versions are pinned (`uv.lock`, `package-lock.json`); CI type-checks both (mypy strict, `tsc --noEmit`).

### Example: check before checkout (`examples/browser-use-checkout`)

A small [browser-use](https://github.com/browser-use/browser-use) agent that asks Unfret about the shop before it goes
to checkout, with the Python client: a hard gate in code before the agent starts (it is never handed a shop Unfret
says `block` for; `warn` asks the human) and an `unfret_check` tool for pages it finds on its way. It runs against the
test shop on dev, which Unfret should block. `uv run checkout_agent.py --gate-only` needs neither a browser nor an
LLM; the manual workflow "Examples against dev" (`.forgejo/workflows/examples.yaml`) runs that gate and the clients'
live tests against dev.

## Configuration

Settings are defined and validated in [`src/unfret/config.py`](src/unfret/config.py) (with
[pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)). Override any of them with a
`UNFRET_`-prefixed environment variable or a git-ignored `.env` file.

| Variable | Default | |
| --- | --- | --- |
| `UNFRET_LLM_API_KEY` | — | Required |
| `UNFRET_LLM_BASE_URL` | `https://api.scaleway.ai/v1` | Any OpenAI-compatible chat completions API |
| `UNFRET_LLM_MODEL` | `mistral-small-3.2-24b-instruct-2506` | Used by every node and skill; must support tool calling |
| `UNFRET_CLAIM_AUDIT` / `UNFRET_CLAIM_AUDIT_MODEL` | `true` / `glm-5.3` | The claim audit (deep checks): off reports nothing and costs nothing; its model, same provider and key, must support tool calling. `UNFRET_CLAIM_AUDIT_REASONING_EFFORT` (`none`) is sent as `reasoning_effort` (empty: the model's default), `UNFRET_CLAIM_AUDIT_MIN_CONFIDENCE` (`0.85`) drops less sure problems, `UNFRET_CLAIM_AUDIT_ATTEMPT_TIMEOUT_S` (`20`) and `UNFRET_CLAIM_AUDIT_MAX_OUTPUT_TOKENS` (`3000`) bound one attempt; `UNFRET_CLAIM_AUDIT_INPUT_EUR_PER_MTOK` / `_OUTPUT_EUR_PER_MTOK` (`1.80` / `5.50`) only price the cost it logs (`claim_audit_usage`); `UNFRET_CLAIM_AUDIT_SHOP_PAGES` (`true`) has it read a web shop's returns, shipping, about and contact pages too (`false`: the product page only) |
| `UNFRET_VARIANT_CHECK` / `UNFRET_VARIANT_CHECK_MIN_CONFIDENCE` | `true` / `0.85` | The variant check (deep checks): off reports nothing and costs nothing. It uses the claim audit's model, timeout and prices (it logs `variant_check_usage`); a grouping the model is less sure of is dropped |
| `UNFRET_EMBEDDING_MODEL` | `bge-multilingual-gemma2` | Review/title similarity, same provider |
| `UNFRET_NETWORK_LOOKUPS` | `true` | RDAP, certificate transparency and EU VIES lookups about the shop, Wikidata and RDAP about the brand |
| `UNFRET_DOMAIN_HISTORY` | `true` | The deep check's look at an old, doubtful shop's earlier copies in Common Crawl or the Internet Archive (`domain_history`), and the web archives' first copy of a shop's address; also needs network lookups |
| `UNFRET_COMMONCRAWL_INDEX_URL` / `UNFRET_COMMONCRAWL_DATA_URL` | `https://index.commoncrawl.org` / `https://data.commoncrawl.org` | Common Crawl's index server (`collinfo.json` and each crawl's CDX index) and its WARC files (fetched by byte range) |
| `UNFRET_COMMONCRAWL_PER_MINUTE` | `20` | Requests to Common Crawl a minute per process at most, index and data together (a look takes up to seven, a first copy three); past it, the request is skipped |
| `UNFRET_COMMONCRAWL_PAUSE_S` | `600` | No requests to Common Crawl for this long after a 403, 429, 503 or 504 ("slow down") or a refused connection |
| `UNFRET_WAYBACK_URL` | `https://web.archive.org` | The Internet Archive's Wayback Machine (its CDX index and raw copies), asked only when Common Crawl has no usable copy |
| `UNFRET_WAYBACK_PER_MINUTE` | `3` | Requests to the Internet Archive a minute per process at most (a look takes up to four); past it, the look is skipped. The archive blocks clients that ask too often |
| `UNFRET_WAYBACK_DAILY_CAP` | `100` | Requests to the Internet Archive a UTC day per process at most; `0` never asks it |
| `UNFRET_WAYBACK_PAUSE_S` | `900` | No requests to the Internet Archive for this long after it refused a connection or said "too many requests" |
| `UNFRET_FINGERPRINTS` / `UNFRET_CONTACT_HASH_KEY` | `true` / derived from the session secret | Shop and review fingerprint stores; the key for contact and address hashes (no key and no session secret: contacts and addresses aren't stored) |
| `UNFRET_OBSERVATION_MIN_SOURCES` | `3` | Independent sources (a pass and a network, counted per day in memory) before a photo, price or review fingerprint or a shop identifier seen only in client-supplied content counts in a verdict; one from a page Unfret fetched counts at once |
| `UNFRET_OBSERVATION_PAGES_PER_NETWORK_PER_DAY` | `300` | Quick checks and client-supplied pages per visitor network a day that may record observations (in memory, salted hashes); past it a check answers as always and records nothing |
| `UNFRET_QUICK_RECORD_QUEUE` | `16` | Quick checks whose photo, price and reviews are being recorded at once, after their answer; more are skipped (0: quick checks record nothing) |
| `UNFRET_IMAGE_MODEL_PATH` / `UNFRET_IMAGE_THREADS` | `models/dinov2-small-int8.onnx` / `1` | The image index's embedding model (baked into the container image, pinned by SHA-256) and its CPU threads; the photo check is off while the model file is missing. The catalogue seed is imported by hand: see docs/image-index.md |
| `UNFRET_MODEL_PATH` / `UNFRET_MODEL_QUICK_PATH` | — (the open model) | A scorer of your own for analyses and deep checks / for the x402 quick tier; see [The model](#the-model) |
| `UNFRET_PHOTO_CLAIMS` / `UNFRET_PHOTO_CLAIMS_MODEL` | `true` / `mistral-small-3.2-24b-instruct-2506` | The photo check against the listing's count and size (`photo_claims`, deep checks only), and the vision-capable model it asks, from the same provider; `false` turns it off (no photo is fetched, nothing is spent) |
| `UNFRET_PHOTO_CLAIMS_MAX_IMAGES` / `UNFRET_PHOTO_CLAIMS_IMAGE_PX` / `UNFRET_PHOTO_CLAIMS_MIN_CONFIDENCE` | `3` / `768` / `0.8` | Photos asked about per check (one model call each), their longest side after downscaling, and the confidence below which an answer is dropped |
| `UNFRET_PHOTO_CLAIMS_INPUT_EUR_PER_MTOK` / `UNFRET_PHOTO_CLAIMS_OUTPUT_EUR_PER_MTOK` | `0.15` / `0.35` | The model's prices, only for the cost logged per check |
| `UNFRET_MAX_PAGE_BYTES` | `2097152` | Larger pages are rejected with 413/422 |
| `UNFRET_SKILL_TIMEOUT_S` / `UNFRET_ANALYSIS_TIMEOUT_S` | `45` / `90` | A slow skill is skipped; a slow analysis returns 504 |
| `UNFRET_CONTENT_ATTEMPT_TIMEOUT_S` | `20` | One attempt of the content read (the page text's LLM call); a slower one is abandoned and tried once more (`UNFRET_LLM_MAX_RETRIES`), within the skill timeout |
| `UNFRET_LLM_ATTEMPT_TIMEOUT_S` | `15` | One attempt of every other LLM call (classification, triage, headline, the LLM judge, review embeddings); a slower one is abandoned and tried once more, within the skill timeout, or within the analysis timeout next to a skill round |
| `UNFRET_ANALYZE_FETCH_PER_MINUTE` | `10` | Pages fetched per account per minute for URL-only analyses (the `/check` link checker); unreadable pages are free, so this bounds them |
| `UNFRET_POSTGRES_URI` | `postgresql://unfret:unfret@localhost:5432/unfret` | Tables are created on startup |
| `UNFRET_SESSION_SECRET` | — | Signs nonces and session tokens; sign-in and credits are off (503) while empty |
| `UNFRET_SIWS_DOMAIN` | `unfret.net` | Sign-in messages must be bound to this domain |
| `UNFRET_PRICE_PER_CHECK_USD` / `UNFRET_PRICE_PER_CHECK_EUR` | `0.10` / `0.10` | The price of a check before VAT: an analysis, an x402 deep check, and what a top-up buys (euros: by card from the euro area) |
| `UNFRET_X402_PRICE_QUICK_USD_MICROS` | `10000` | The x402 quick tier ($0.01) |
| `UNFRET_TOPUP_MIN_AMOUNT` / `UNFRET_TOPUP_BONUS` | `10` / `50=10,100=15` | The least top-up before VAT (dollars or euros), and the bonus tiers: `<from amount>=<percent of the checks>` |
| `UNFRET_CARD_EUR_ENABLED` | `true` | Card top-ups in euros for visitors from the euro area |
| `UNFRET_DEVELOPER_FREE_CHECKS` / `UNFRET_DEVELOPER_PASSES_PER_IP_PER_DAY` | `20` / `1` | Developer passes (`"developer": true`): their free deep checks (they count on `/v1/check` only), and how many per visitor network a day; past it a pass is made empty |
| `UNFRET_DEVELOPER_FREE_DAILY_BUDGET_EUR` | `1.00` | Developer passes' free deep checks together a UTC day, in euros of estimated cost (200 checks at the default cost: ten full developer passes), apart from the shoppers' budget; then a developer pass with only free checks gets `402` until 00:00 UTC. 0 turns them off |
| `UNFRET_DEVELOPER_POW_EXTRA_BITS` | `4` | How much harder a developer pass's proof of work is than an ordinary pass's (`UNFRET_KEY_POW_BITS`, 18): each bit doubles the work, so 4 is 16 times |
| `UNFRET_DEEP_POW_BITS` / `UNFRET_DEEP_POW_TTL_S` | `20` / `300` | A free deep check's proof of work: leading zero bits of SHA-256 (each bit doubles the work), and how long a challenge stays valid |
| `UNFRET_FREE_DEEP_CHECKS_PER_IP_PER_HOUR` | `30` | Free deep checks per visitor network an hour (in memory, salted hashes) |
| `UNFRET_LEGACY_PASS_FREE_DEEP_PER_HOUR` | `10` | Free deep checks an hour per pass from older store clients, which send a pass instead of a proof of work |
| `UNFRET_FREE_POOL_DAILY_BASE_EUR` / `UNFRET_FREE_POOL_DAILY_MAX_MULTIPLE` / `UNFRET_FREE_POOL_TARGET_DAYS` / `UNFRET_FREE_POOL_LIMIT_DIVISOR` | `3` / `3` / `30` / `10` | The free pool: the daily top-up's base, the day's limit floor in bases, the pot the top-up fills to in days of base (€90), and the share of the day's funds a big pot may spend a day |
| `UNFRET_LLM_PRICES_EUR_PER_MTOK` / `UNFRET_LLM_PRICE_UNLISTED_EUR_PER_MTOK` | Mistral Small 3.2 and GLM-5.3 / `2.00/6.00` | List prices per model, `model=input/output` in euros per million tokens, comma-separated; the second for any model not listed |
| `UNFRET_DONATE_URL` | — | Where `/donate` redirects (an `https://` payment link); empty: donations aren't open |
| `UNFRET_FREE_CHECK_COST_EUR` | `0.005` | The estimated cost of one deep check (LLM and embedding tokens, retries included): developer passes' day's budget over this is their day's number of free deep checks |
| `UNFRET_PUBLIC_COST_PER_CHECK_EUR` | `0.03` | The cost of a free deep check as said in public: `free.deep_checks_left_today` is the euros left today ÷ this |
| `UNFRET_QUICK_CHECKS_PER_MINUTE` | `10` | Free quick checks (rules only) per account, or per visitor network without one |
| `UNFRET_CHECK_EXAMPLES` | the test shop, its sister shop, the clean shop | Links `/check` offers to try, as JSON `[["label", "address"], ...]` (a path for this site) |
| `UNFRET_POLAR_ORG_TAX_INCLUSIVE` | `true` | Polar's organisation-wide tax behaviour is *inclusive*: a price with no tax behaviour of its own (`null`) counts as inclusive. `false`: `null` counts as exclusive |
| `UNFRET_VAT_MODE` | `nl_under_threshold` | VAT on crypto purchases: Dutch VAT for all EU buyers, or `per_country` |
| `UNFRET_QUOTE_TOLERANCE_BPS` | `200` | How far a wSOL payment may drift from the quote |
| `UNFRET_HOT_WALLET_KEY` / `UNFRET_COLD_ADDRESS` | — | x402 and credit purchases (see above); off while empty |
| `UNFRET_FORMER_COLD_ADDRESSES` / `UNFRET_FORMER_COLD_UNTIL` | — | Earlier cold addresses (comma-separated) whose sweeps before the cut-off (ISO 8601) the outflow audit accepts; see "Changing the cold address" |
| `UNFRET_X402_BASE_ENABLED` / `UNFRET_X402_BASE_HOT_KEY` / `UNFRET_BASE_COLD_ADDRESS` | `false` / — / — | x402 in USDC on Base (see "USDC on Base"): the hot wallet's key (`payTo`) and the cold wallet; off unless all three are set |
| `UNFRET_BASE_PAY_TO` | — | Optional: the hot wallet's address, to check the deployed key (a mismatch leaves Base off) |
| `UNFRET_BASE_FORMER_COLD_ADDRESSES` / `UNFRET_BASE_FORMER_COLD_UNTIL` | — | Earlier Base cold addresses and the cut-off before which sweeps to them are accepted; see "Changing the Base cold address" |
| `UNFRET_BASE_NETWORK` / `UNFRET_X402_BASE_ALLOW_MAINNET` / `UNFRET_BASE_RPC_URL` | `base-sepolia` / `false` / the public RPC | Base mainnet stays refused until allowed; set a provider's RPC for production |
| `UNFRET_BASE_USDC_SWEEP_THRESHOLD_UNITS` / `_DUST_UNITS` / `_MAX_INTERVAL_S` | `5000000` / `500000` / `86400` | When the Base hot wallet's USDC is swept to cold |
| `UNFRET_BASE_MIN_GAS_WEI` / `UNFRET_BASE_MAX_FEE_PER_GAS_WEI` / `UNFRET_BASE_SWEEP_MAX_GAS` | `10000000000000` / `1000000000` / `120000` | The hot wallet's ETH for gas below which `fee_reserve_low` alerts; the largest fee per gas and gas limit a sweep uses |
| `UNFRET_BASE_FACILITATOR_URL` / `UNFRET_CDP_API_KEY_ID` / `UNFRET_CDP_API_KEY_SECRET` | CDP / — / — | The facilitator; Coinbase's needs a CDP secret API key (Ed25519) |
| `UNFRET_SHARES_PER_VISITOR_PER_DAY` / `UNFRET_SHARES_DAILY_CAP` / `UNFRET_SHARE_DAYS` | `20` / `1000` / `90` | Shared results: per visitor network per day, in total per day, and how long one stays up |
| `UNFRET_USAGE_EVENTS_ENABLED` / `UNFRET_USAGE_EVENTS_RETENTION_DAYS` | `true` / `400` | Anonymous usage events ("Usage statistics"): off records nothing; how long events and uptime probes are kept |
| `UNFRET_OBJECTIONS_PER_VISITOR_PER_DAY` / `UNFRET_OBJECTIONS_DAILY_CAP` / `UNFRET_OBJECTION_DAYS` | `5` / `200` / `90` | Requests from shop owners (`/objection`): per visitor network per day, in total per day, and how long an open one is kept |
| `UNFRET_TERMS_DRAFT` | `false` | Show a "draft, not in force" note at the top of `/terms` (for a new version of the terms that isn't approved yet) |
| `UNFRET_ADMIN_TOKEN` | — | Bearer token for `/v1/admin/…` and the readiness details (balances, alert names); off while empty |
| `UNFRET_POLAR_ACCESS_TOKEN` / `UNFRET_POLAR_ENVIRONMENT` / `UNFRET_POLAR_TOPUP_PRODUCT` / `UNFRET_FIAT_WEBHOOK_SECRET` | — / `sandbox` / — / — | Card top-ups for API keys through Polar (see above); off unless all are set |

## Development

```bash
make install           # uv sync + pre-commit hooks
make lint              # ruff, mypy (strict), pydoclint
make test-unit         # fast, no services needed
make test              # unit + integration tests against a throwaway Postgres container
make e2e               # the end-to-end sweep against dev (devnet; needs the UNFRET_E2E_* settings, see Deploying)
make audit             # pip-audit over the locked dependencies
make vat-rates-check   # vendored EU VAT rates and Cloudflare ranges vs their sources (CI runs it monthly)
make safety-gate       # add the EU Safety Gate's new weekly reports to the vendored index (safety-gate-check: CI, monthly)
make run               # uvicorn with auto-reload
make train             # retrain the scorer into the model store outside the repository (see The model)
make golden            # false alarms on well-known sellers' pages, both tiers (the corpus's golden set; see The model)
```

Unit tests cover the deterministic parts of every skill, the graph routing (with a stubbed LLM), SSRF protection, x402
payment verification and SIWS. Integration tests exercise the HTTP API end-to-end against a real Postgres (sign-in,
concurrent debits, the credits scanner), with the analysis graph replaced by a test double so no LLM calls are made.
A test that hangs fails the run after two minutes, printing every thread's stack (pytest-timeout).

### Pull requests and CI

CI (`.forgejo/workflows/ci.yaml`) checks a pull request once it is ready to merge, not every push while it's being
worked on:

- **Open it as a draft:** start the title with `WIP:` (for example `WIP: Shorter result card`). Forgejo shows it as
  a work in progress and CI skips it, however often you push.
- **Ready to merge? Take `WIP:` off the title.** That starts CI on the newest commit. Merge when it's green.
- A push to a ready pull request runs CI again and cancels the run still going for the commit before. Editing its
  description or title doesn't check it again: that run reports the result the commit already has (to retry a
  failure that wasn't the code's, re-run its run under Actions).
- Back to work on it: put `WIP:` back in front.

CI doesn't run again on `main`: a merge goes straight to the dev deploy (*Deploy dev*,
`.forgejo/workflows/deploy-dev.yaml`). Pull requests are merged without a rebase when they merge cleanly, so a merge
can hold a tree CI never saw (another pull request merged in between). Its guard compares trees instead of testing
again: when the merge commit's tree is the pull request head's and that head's `CI / check (pull_request)` is green,
it deploys straight away; otherwise (main had moved, a direct push) it runs CI's checks on the merge first and deploys
only if they pass. *Deploy dev → Run workflow* with `force_tests` always checks first.

The workflows:

| Workflow | Runs on | Does |
| --- | --- | --- |
| `ci.yaml` (*CI*) | pull requests, by hand, and called by *Deploy dev* | the checks; never deploys |
| `deploy-dev.yaml` (*Deploy dev*) | every push to `main`, by hand | the test guard above, then `cd.yaml` for dev |
| `deploy-production.yaml` (*Deploy production*) | by hand only | the release gates and the tag, then `cd.yaml` for production |
| `cd.yaml` (*CD*) | called by the two above; by hand for dev only | the Kamal deploy: builds and pushes the image for dev; for production deploys the image dev ran |

Deploys queue one behind the other and are never cancelled, so a dev deploy is never cut off or dropped. A run whose
commit is no longer `main`'s newest when it starts deploys nothing: the newest commit's run deploys it. A hand run of
*CD* redeploys a commit of `main` to dev without the guard (to recover a failed deploy); it doesn't count for
production, which needs *Deploy dev*'s `Kamal deploy` status green for the release commit (not `Deploy`: Forgejo
reports a calling job green even when the job it calls was skipped).

```
src/unfret/
├── main.py            # FastAPI app, lifespan (graph + DB pool), middleware
├── config.py          # typed settings (pydantic-settings)
├── middleware.py      # body size cap, x-process-time header
├── routes/            # analyze, sign-in, credits, x402 check, health
├── graph/
│   ├── __init__.py    # graph wiring + skill registry
│   ├── nodes.py       # preprocess, classify, early_exit, judge
│   ├── state.py       # shared LangGraph state
│   └── skills/        # one module per skill
├── credits/           # SIWS, the dollar ledger, pricing, purchase scanner
├── shares.py          # shared results: share tokens, storage
├── public_result.py   # a result in public wording (no score, never "scam")
├── x402/              # pay-per-check: verification, hot wallet, sweeps
├── auth.py            # bearer sessions
├── db.py, migrations.py  # versioned schema + queries (asyncpg)
├── llm.py             # shared chat model
└── net.py             # SSRF-safe HTTP fetching
```

## Deploying

Two environments, both deployed with [Kamal](https://kamal-deploy.org) to the same server (behind the forge's Caddy
and kamal-proxy), one Kamal service (`unfret`) with a destination each, and each destination with its own database accessory, hot
wallet and session secret:

| | dev | production |
| --- | --- | --- |
| URL | https://dev.unfret.net | https://unfret.net |
| Solana | devnet (test money) | **mainnet** |
| Kamal destination | `config/deploy.dev.yml` (containers `unfret-web-dev-<sha>`, DB `unfret-dev-db`) | `config/deploy.production.yml` (`unfret-web-production-<sha>`, `unfret-prod-db`) |
| Deployed | **automatically** on every push to `main` (`.forgejo/workflows/deploy-dev.yaml`, through `cd.yaml`) | **only by hand** (`.forgejo/workflows/deploy-production.yaml`, through `cd.yaml`) |
| Repo secrets | `DEV_POSTGRES_PASSWORD`, `DEV_SESSION_SECRET`, `DEV_HOT_WALLET_KEY`, `DEV_COLD_ADDRESS`; optional `DEV_ADMIN_TOKEN`, and for card payments `DEV_POLAR_ACCESS_TOKEN`, `DEV_POLAR_ENVIRONMENT`, `DEV_POLAR_TOPUP_PRODUCT`, `DEV_FIAT_WEBHOOK_SECRET`; for the e2e sweep (production's gate) `DEV_E2E_PAYER_KEY`, `DEV_E2E_KEY` and `DEV_ADMIN_TOKEN` | `PROD_POSTGRES_PASSWORD`, `PROD_SESSION_SECRET`, `PROD_HOT_WALLET_KEY`, `PROD_COLD_ADDRESS`, `PROD_SOLANA_RPC_URL` (all required); for card payments `PROD_POLAR_ACCESS_TOKEN`, `PROD_POLAR_TOPUP_PRODUCT`, `PROD_FIAT_WEBHOOK_SECRET` (all three or none; Polar's production environment is fixed in `config/deploy.production.yml`) |

**x402 on Base** is off in both environments (`UNFRET_X402_BASE_ENABLED: "false"` in dev's deploy file; production
doesn't set it). Dev reads the optional repo secrets `DEV_BASE_HOT_KEY` (a Base Sepolia key holding a little Sepolia
ETH for the sweeps' gas), `DEV_BASE_COLD_ADDRESS`, `DEV_BASE_PAY_TO` (optional: the hot key's address, as a check),
`DEV_CDP_API_KEY_ID` and `DEV_CDP_API_KEY_SECRET`; once they exist (or `UNFRET_BASE_FACILITATOR_URL` names a keyless
testnet facilitator), dev is switched on in a PR that sets `UNFRET_X402_BASE_ENABLED: "true"`, on Base Sepolia only.
Production needs its own plumbing first (`PROD_BASE_HOT_KEY`, `PROD_BASE_COLD_ADDRESS`, `PROD_CDP_API_KEY_ID`,
`PROD_CDP_API_KEY_SECRET`, `PROD_BASE_RPC_URL`, with `UNFRET_BASE_NETWORK: base-mainnet` and
`UNFRET_X402_BASE_ALLOW_MAINNET: "true"`), only on the owner's decision.

The `LLM_API_KEY` repo secret is shared. The Kamal secrets files map these onto the app's `UNFRET_*` settings
(`.kamal/secrets-common`, `.kamal/secrets.dev`, `.kamal/secrets.production`).

**The scorer** never goes into the image, which is built from this public repository. Both deploys run
`scripts/private-model.sh`: with the `MODEL_READ_TOKEN` repo secret (read-only access to the private model store),
they fetch the store's current release, copy it to the server (`/home/kamal/unfret-model/<destination>`, swapped in
whole) and mount it read-only at `/app/private-model`, setting `UNFRET_MODEL_PATH` / `UNFRET_MODEL_QUICK_PATH`;
without the secret, or when the store names no release, the open model in the image runs. After the deploy they wait
for `/v1/health` to report the expected `model_version` and `quick_model_version`. The production deploy also
refuses unless dev, which just passed the sweep, runs exactly the release it fetched; a new scorer therefore reaches
production by deploying dev again (*Actions → Deploy dev → Run workflow*), testing it, then running the production
deploy.

**Changing a cold address** (`DEV_COLD_ADDRESS`, `PROD_COLD_ADDRESS`): in the same change, add the old address and the
moment sweeps to it stopped to that destination's `config/deploy.<destination>.yml`, under `env.clear`
(`UNFRET_FORMER_COLD_ADDRESSES`, `UNFRET_FORMER_COLD_UNTIL`; see [the x402 section](#pay-per-check-for-agents-x402)).
Without them, the outflow audit flags the old sweeps, x402 pauses (`compromise_suspected`) and the production gate's
readiness check fails. Dev lists its first cold address, which it swept to until 16 Nov 2026.

**Releasing to production:**

1. Bump the version and changelog (`make bump VERSION=x.y.z`) in a PR, merge it to `main`, and let it deploy to dev.
   Test it there.
2. In Forgejo: **Actions → Deploy production → Run workflow**, leaving `ref` at `main`. It deploys main's newest
   commit and tags it `v<version>`; if that tag already names another commit, it stops (bump the version first).

The production workflow refuses unless:
- the commit is on `main`;
- its `Deploy dev / Kamal deploy` status is green: tested and deployed to dev (a commit from before the CI/CD split:
  `CI / check` and `CI / deploy-dev`);
- dev reports that very commit (`/v1/health` → `commit`; the workflow waits up to 10 minutes for it) and passes the
  [end-to-end sweep](#end-to-end-sweep) against it;
- every production secret is set, and the RPC URL isn't a test network.

- dev runs the scorer the private model store names now (see "The scorer" above).

Nothing is tagged or deployed when the sweep fails.

It then hands the commit to `cd.yaml`, which deploys **the exact image dev ran** (`kamal deploy -d production
--skip-push --version <sha>`), with no rebuild, and only with the scorer the gate saw dev run. Deploys never run in
parallel and are never cancelled half-way.

**Retiring passes at a release** (0.13.0's fresh start; only with the owner's go, never part of the workflow): once
unfret.net's `/v1/health` reports the new version, with `UNFRET_URL=https://unfret.net` and the production admin token
(the default), dry-run first and read the counts, then confirm with the same arguments:

```bash
make retire-passes ARGS="--before <the deploy's time, e.g. 2026-11-20T09:30Z> --keep-from <reviewers' pass .json>"
make retire-passes ARGS="--before <same> --keep-from <same> --confirm"
make retire-passes ARGS="--before <same> --keep-from <same>"   # again: 0 passes to retire, the reviewers' pass kept
```

`kept: named with --keep` must say 1 (of 1 named; not found: 0), and the wallets with a balance and the accounts that
bought checks 0 (else it refuses; see *Retiring passes* above). Run it soon after the deploy: a pass made on the
cut-off day after the deploy is kept only while it still holds free checks.

**Rolling back production:** run the workflow again with `ref` = the previous release tag (`v0.8.0` or later). The e2e
gate runs against dev, so it refuses a release that dev no longer runs (an older tag once main has moved on); for such
a rollback, deploy that release's image by hand with `kamal deploy -d production --skip-push --version <its commit>`
(like any production deploy, only with the owner's go).

### End-to-end sweep

`tests/e2e/test_dev_sweep.py` (`make e2e`, marker `e2e`; never part of `make test`) checks every path a customer or
an agent takes against a deployed dev, with real infrastructure: health and readiness, the x402 discovery document and
`llms.txt`; free checks for shoppers (a deep check without a pass needs a solved challenge and runs free, the
challenge works once, a quick check is free, `/v1/pricing`'s free tier and `/donate`'s redirect); API keys
(proof-of-work creation, an empty key's deep check free as an older store client's, an operator grant, recovery);
analyses charged once per pass (the same pass's repeat free, a cached result charged to another pass, which without a
check gets it as a free check), streamed, and every page the server can't read (`PAGE_BLOCKED`, `PAGE_UNAVAILABLE`,
`INVALID_URL`, `PAGE_TOO_THIN`, a validation error) free; sign-in with the payer's wallet; x402 with the MCP client
(quick in USDC, deep in wSOL, confirmed on devnet, a replayed payment answered once and debited once, an underpayment
and a malformed header refused, a bot-check page free); $10 top-ups bought in USDC (memo) and in SOL by the Solana Pay
reference alone; card top-ups (a Polar checkout page, then made-up signed `order.paid`/`order.refunded` webhooks: dev
runs **live** Polar, so no real order is ever completed); the retired showcase's 404 and the operator endpoints' 401. Fixture pages
come from the forge at the commit dev runs, each URL carrying a per-run marker that must not appear in dev's app logs
or database afterwards (over ssh). It refuses to run against anything whose `/.well-known/x402` isn't devnet, and
checks that the payer holds at least 1.5 SOL and 10.01 devnet USDC before spending (it never uses a faucet: "fund
<address>"). The e2e key gets a working credit for the run and ends at exactly its starting balance (operator grant
or debit). A run takes about five minutes and spends about $20.11 of devnet USDC and SOL (two $10 top-ups and two x402
checks), which goes to dev's hot wallet and is swept to dev's cold wallet.

| Setting | Repo secret (production gate) | |
| --- | --- | --- |
| `UNFRET_E2E_PAYER_KEY` | `DEV_E2E_PAYER_KEY` | the devnet payer: a Solana CLI keypair (JSON byte array) or base58 secret; devnet only |
| `UNFRET_E2E_KEY` | `DEV_E2E_KEY` | a long-lived API key on dev (`ufk_…`, made once at dev's `/checkout`), so a run creates only one key (5 per address per day) |
| `UNFRET_E2E_ADMIN_TOKEN` | `DEV_ADMIN_TOKEN` | dev's operator token |
| `UNFRET_E2E_FIAT_WEBHOOK_SECRET` | `DEV_FIAT_WEBHOOK_SECRET` | dev's Polar webhook secret, to sign the made-up order events |
| `UNFRET_E2E_POLAR_TOPUP_PRODUCT` | `DEV_POLAR_TOPUP_PRODUCT` | the Polar top-up product's id |
| `UNFRET_E2E_EXPECT_FIAT` | (from `DEV_POLAR_ENVIRONMENT`) | readiness's `fiat`, default `polar:production`; `off` skips the card tests |
| `UNFRET_E2E_SSH` | `kamal@git.kroshtan.com` | where to read dev's logs and dump its database; without it the privacy check is skipped |
| `UNFRET_E2E_URL`, `UNFRET_E2E_COMMIT`, `UNFRET_E2E_FIXTURE_REF`, `UNFRET_E2E_RPC_URL`, `UNFRET_E2E_NO_SKIP` | | the target (default dev), the commit it must run, the commit to serve the fixtures from (default: the one dev runs), the devnet RPC, and whether a skip fails the run (the gate sets it) |

## Design notes

- **Untrusted input fetching.** Skills download URLs taken from user-submitted HTML. `net.fetch_public` only allows
  http(s), resolves the host and refuses loopback, private, link-local (cloud metadata) and reserved addresses,
  then connects to the address it checked (Host header and TLS SNI keep the original name), so a second DNS answer
  cannot rebind the request. Every redirect hop is re-validated and response size is capped.
- **Fail soft.** Each skill runs under its own timeout; a skill that fails or hangs reports "unavailable" to the
  judge instead of failing the analysis. The whole analysis has a deadline too (504 when exceeded).
- **Bounded input.** Request bodies over `UNFRET_MAX_PAGE_BYTES` are refused before they are parsed.
- **Sign-in grants no spending power.** Wallets only ever sign a readable message (to sign in) or a transfer the
  user sees (to buy). The server holds no user keys; a session token can spend Unfret credits, never SOL.
- **Exactly-once crediting.** Credits and the scanner cursor move in one transaction, by compare-and-swap; debits are
  a single conditional `UPDATE`, so concurrent analyses never overspend.
- **Common Crawl's and the Internet Archive's rules.** Both are shared, free services. Common Crawl (its terms of
  use, its status page and its notes on the 2023 overload) handles a few thousand small requests a second for
  everyone together and asks clients to stay well under ten a second, to slow down on a 503 ("slow down") or a
  rate-limit refusal from its CDN (403, lately 429) and back off to ten seconds or more rather than retry, not to
  bulk-download through the index server, to cache `collinfo.json`, and never to disguise where requests come from.
  Unfret asks it at most `UNFRET_COMMONCRAWL_PER_MINUTE` (20) times a minute per process, keeps the crawl list for a
  day, never retries within a look, and stops for `UNFRET_COMMONCRAWL_PAUSE_S` (10 minutes) after a 403, 429, 503,
  504 or refused connection. The Internet Archive refuses connections for an hour or more to a client that asks too
  often (one machine was refused at 4 a minute after about 40 requests), so it is only the fallback: 3 a minute,
  `UNFRET_WAYBACK_DAILY_CAP` (100) a day, and a 15-minute pause after a refusal. A request that doesn't fit the pace
  is skipped, never queued.

## Roadmap

Nothing announced: what Unfret offers is what the pages describe. USDC on Base (`/v1/check` and `unfret-mcp` 0.3.0)
is built and switched on per server ([USDC on Base](#usdc-on-base)).

## Limitations and responsible use

- Scores come from a logistic regression over skill features (see [The model](#the-model); trained with
  `make train`). They are a calibrated signal, not a verdict, and can be wrong in both directions. Part of the training data is synthetic (marketplace pages rendered from public review data),
  so marketplace accuracy on real pages is likely lower than measured.
- Page content is passed to the LLM, so a hostile page can attempt prompt injection to influence its own score. It is
  delimited as untrusted data, and attempts to address the model are detected and count against the page.
- Registration data (RDAP) is often redacted; the first-certificate date is a second, registry-independent age.

## Data and models

- The image index is seeded with photo fingerprints from [Amazon Berkeley Objects](https://amazon-berkeley-objects.s3.amazonaws.com/index.html) © Amazon.com, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); only derived fingerprints, ASINs and brands are kept.
- Photo embeddings come from [DINOv2-small](https://huggingface.co/facebook/dinov2-small) (Apache-2.0), run locally through ONNX Runtime.

## License

The code is [MIT](LICENSE): this backend (including the trained scorers in `src/unfret/scoring/`), the MCP server in
[`mcp/`](mcp/), the [browser extension](https://git.kroshtan.com/kroshtan/unfret_extension) and the
[Android app](https://git.kroshtan.com/kroshtan/unfret_android). Not published: the labelled training corpus (scraped
pages and third-party review data that can't be redistributed) and the image index seed (see
[The model](#the-model)).
