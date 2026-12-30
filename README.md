# Unfret

[![CI](https://github.com/kroshtan/unfret_backend/actions/workflows/ci.yaml/badge.svg)](https://github.com/kroshtan/unfret_backend/actions/workflows/ci.yaml)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](LICENSE)
![Python 3.14](https://img.shields.io/badge/python-3.14-blue.svg)

![Unfret checking a test shop, with a fake countdown, a pre-ticked extra and an unbelievable discount](docs/demo.gif)

**Unfret is a free consumer protection tool for online shoppers.** It checks a product on a marketplace or web shop,
a second-hand ad or a tradesperson's website, and gives one risk level from 0 to 4 (higher is worse: pressure and
tricks, may cost more than it's worth, may not work as described, may not arrive or may not be safe) with the reasons
behind it. Shoppers check for free, with no account and no pass. This repository is the open engine behind it: the
analysis and its API, the website ([unfret.net](https://unfret.net), including the
[link checker](https://unfret.net/check)), and the clients: the MCP server for AI agents ([`mcp/`](mcp/)) and the
client libraries ([`clients/`](clients/)). Developer and business access (passes, top-ups, x402, the remote MCP server) is a separate service at the same URLs; see [unfret.net/developers](https://unfret.net/developers). The analysis is a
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
> shoppers (kept running by donations); developers and businesses pay for theirs through the developer service. It is
> a side project: no SLA, and scores are a signal, not a verdict (see [Limitations](#limitations-and-responsible-use)).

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
skills' features) is the **open model** (`v1-20261109-222323-C`, and `v1-quick-20261109-222308-C` for the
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
analysis's own (`UNFRET_REPORT_SECOND_OPINION_MODEL`, at most `UNFRET_REPORT_SECOND_OPINIONS_PER_DAY` calls a day,
none while the free pool is used up; at most `UNFRET_REPORTS_PER_NETWORK_PER_DAY` reports per visitor network a day): a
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
| `UNFRET_SESSION_SECRET` | Signs the free deep checks' proof-of-work challenges (they are off while it is empty): `openssl rand -hex 32` |
| `UNFRET_ADMIN_TOKEN` | The operator endpoints (`/v1/admin/…`): `openssl rand -hex 32` |
| `UNFRET_NETWORK_LOOKUPS` | `true` by default: domain registration, certificate and EU VAT lookups about the shop; `false` keeps a check to the page itself |

The full list is under [Configuration](#configuration). Your instance runs the open baseline scorer (see
[The model](#the-model)); the trained scorers, the labelled data and the developer service are not part of it. To run
a check, open `http://localhost:8080/check` and check a link (a deep check solves a small proof of work in the
browser), or ask the API (the server fetches the page itself):

```bash
curl -X POST localhost:8080/v1/analyze -H "Content-Type: application/json" \
  -d '{"url": "https://unfret.net/test-shop", "tier": "quick"}'
```

[`/test-shop`](#the-test-shop) is a made-up shop with every trick Unfret catches, so it is a good first check. The
browser extension can use your instance too: set its API base in the extension's settings.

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
| `installments` | Storefronts: installment offers in the page text ("4 payments of $25", "or 10 x $12", "$12/mo for 12 months", "3 Raten à 39,99 €", "3 termijnen van € 33,33", "10 splátek po 1 200 Kč", "12 rater á 99 kr."; English, German, Dutch, Czech, Danish) whose installments, with any down payment or plan fee, add up to more than the cash price (the price written right before the offer, else the page's price; an offer that adds up to any variant's price is fair, and one far above the price belongs to another item); else an interest rate above 0% stated for them ("19.99% APR", "Sollzinssatz", "JKP", "RPSN", "ÅOP"; a range from 0% doesn't count). 0% plans that add up are no finding. Offers drawn only by a payment provider's script aren't in the page text and aren't seen. Not in the scorer yet |
| `clone_shop` | Storefronts: traces of a template known fake shops share (`unfret.shop_templates`: the same build's script and style files, a logo or favicon path with only the domain swapped in, the same footer sentences; matched against the private index at `UNFRET_SHOP_TEMPLATES_PATH` (without it no template is told), which holds only hashes of the traces seen on at least 15 known fake shops' domains and on no trust-list shop; told on a file or image path, two footer sentences, or one that at least 60 fake shops share); an address a slip away from a brand name the page uses at least three times with a capital ("brontivo" for "Brontavo", made-up names; letters swapped, added or dropped, lookalike characters, the brand with "-shop", "outlet" or a country code added), when the address's own name isn't on the page; three or more photos loaded from a Shopify store's files on a page that doesn't run on Shopify. Local rules, no network. The extension sends no HTML: its script URLs give the script-file traces. Not in the scorer yet (the template features never: the index is built from the training pages) |
| `price_grid` | Storefronts: the reductions on the page's items, read from the text as price pairs with a matching percentage next to them ("€234.15 €325.99 Save 28%"): at least 4 items and 80% of them cut by the same percentage (`uniform_discount`, weak), at least 3 items cut by 80% or more (`inflated_reference`), and both prices ending in odd cents on at least half of 3 or more items (`computed_prices`, weak). Not in the scorer yet |
| `claims` | Storefronts: claims against the facts: "a Dutch company", "family business in Amsterdam", "based in Germany" while every address the shop gives is in another country (told from the address text: country names, Dutch postcodes, US state and ZIP, UK postcodes; no geocoding); "visit our showroom" with no address, postcode or phone number anywhere. Not in the scorer yet |
| `claim_audit` | Product pages, deep checks only: every checkable claim on the page (counts, sizes and specs, certifications and approvals, materials, origin, awards, warranties, reference prices, sales claims), read by a stronger model (`UNFRET_CLAIM_AUDIT_MODEL`, GLM-5.3 on the same provider) and checked against physics, the rest of the page, the price and what an authority approves (an "FDA approved" phone case). Only clear contradictions are told, quoted, with why, never with words like "scam": a problem the model is less than 85% sure of, or whose quote (and, within the page, the line it contradicts) isn't really on the page, or that sits in text addressed to a checker, is dropped. A piece count and the parts the page lists it as ("91-delig: 80 pens and 12 clips") are checked by arithmetic, not by the model: padded with several of an accessory, or not adding up. A claim physics, the price or an authority rules out makes an unvouched page (no track record, no known brand) "Worth a look" at best; a page that only contradicts itself is told and keeps its band, except a piece count that is padded or doesn't add up: "Worth a look" at best, whoever sells it. Its claims and piece count are shared with other steps (`claim_audit.listing_claims`, one call per page). On a web shop's own site (not a marketplace listing) it also reads the shop's returns, shipping, about and contact pages (`unfret.shop_pages`: at most four, linked from the page on its own domain, 6 s each in parallel, visible text only, at most 4,000 characters a page and 12,000 in all; the contact and terms pages the VAT check reads are fetched once for both) and holds the claims against them, and them against each other ("Proudly made in the USA" against a return address in Shenzhen, "30-day free returns" against "14 days, at the buyer's cost"); both quotes must be on the pages they're told from, and such a contradiction is told and keeps the band. Each contradiction told is then judged for materiality in one small follow-up call (only on pages that have any): who benefits (seller, buyer, nobody, unclear), whether the favourable side is where the buyer sees it (title, price, headline bullets, main photo, as against a buried spec or data field) and whether it is likely a data or extraction slip. Only the seller's, where the buyer sees it and not a likely slip, stays `claim_contradicted`; any other, a slip buried in a data field too (an item weight of 0.023 oz on a phone case: real, not misleading), is a `data_inconsistency` note, which never moves the band. Nothing real is dropped. A piece count that is off stays `claim_contradicted` whatever the judgement. The judgements are features (`claim_audit.benefits_*`, `.buyer_facing`, `.likely_slips`, `.inconsistencies`) for the learned model; no rule reads them. Not in the scorer yet |
| `variant_check` | Product pages, deep checks only: the listing's variant options (`PageFacts.variants`, from Amazon's twister, Walmart, Shopify's product JSON, WooCommerce, a schema.org `ProductGroup` or the page's own picker) checked for different products grouped as its sizes, colours or styles, which then share one star rating and show the cheapest one's price. Options that are plainly one product's sizes, amounts and colour names cost nothing; for the rest one call to the claim audit's model says what the title sells and what each option is (the product, a part, an accessory, a refill, a single unit or a different item). Told only when every option it names is on the page and the grouping is confident (`UNFRET_VARIANT_CHECK_MIN_CONFIDENCE`), with one option that is the title's product and one that isn't: `variants_grouped`, a note that never moves the band; `variant_bait_price` when the price shown (a "from" price, the selected option, or the option it is) belongs to an item that isn't the title's product (at most 60% of its price when both are priced), "Worth a look" at best whoever sells it. Not in the scorer yet |

| `market_price` | Product pages with a barcode (GTIN/EAN): the price against each other shop's median price for the same barcode over 90 days, from Unfret's own anonymous observations (`unfret.market_prices`); far below means at most 40% of the median of at least three other shops in the same currency. Off in evaluation; not in the scorer yet |
| `review_copies` | Product pages: the longer reviews (60+ characters, 10+ words) whose normalised text other shops show too, from the review fingerprint store (`unfret.review_store`: hashes only). Told to the shopper only for an unknown brand with other resale signs, since brands syndicate reviews to their resellers. Off in evaluation; not in the scorer yet |
| `brand_presence` | Product pages: the brand on Wikidata (a business or brand item with that label or alias) and its own `<brand>.com`/`.nl` in RDAP (registered, and how long ago), both cached as store-level facts. "No presence" is told to the shopper only on marketplace listings with other white-label signs. A network lookup: off in evaluation; not in the scorer yet |
| `safety_gate` | Product pages: the product in the EU Safety Gate alerts (dangerous non-food products), from the vendored index: the barcode exactly, or the brand and a whole model number (5+ characters with a letter and a digit, or 6+ digits) in the title, model, MPN or SKU. Local; not in the scorer yet |
| `photo_claims` | Product pages: a piece count ("52 pcs", "set of 52", "12 pack") or a size ("30 x 40 cm", "12" x 16"") stated once in the title or the product's structured data, against three product photos, asked about by a basic vision model (`UNFRET_PHOTO_CLAIMS_MODEL`, one call per photo, its numbers hidden from the title): photo 1 and, from a bigger gallery (an Amazon page's, up to 8 photos), those the model names on one numbered contact sheet as showing a person or common object next to the product (for a size) or the whole set laid out (for a count), then gallery order: a photo of the whole set, out of its packaging, with at most 1/1.6 of the count in main items while caps, a box or a case make up the difference (the padding; lids of containers are pieces by the trade's own count, and a larger count alone means only a photo of a few examples), or the product looking at least 2.5× its stated size (and 30 cm more) next to a person or a common object, on a photo without measurements drawn on it. Low-confidence answers are dropped, and a photo that agrees with the claim outweighs one that doesn't. Products whose photos may show their output or result (microscopes, telescopes and binoculars, cameras and dashcams, night vision, projectors, magnifiers, flashlights, hair, skin, teeth and weight-loss products, cleaners; by words in the title or the product's structured name or category, accessories such as "camera bag" left out) get one more question per photo, within the same three photos (from a bigger gallery: photo 1, which often shows a result on the product's screen, and those the contact sheet names as showing a result): does it show what the product produces rather than the product, and is that realistic for this kind of product at its price, or a stock or professional image of something it can't do (`photo_result_mismatch`, e.g. single bacteria under a kids' microscope). The cost is logged per check (`photo_claims_usage`). Deep tier only; off without network lookups (evaluation); not in the scorer yet |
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

**Shop templates.** The clone-shop check's template index is built by `make shop-templates` from the private corpus's
train split (`evals.shop_templates`) and ships privately like a retrained scorer: it is written to the corpus's model
store (`models/shop_templates.json.gz`), `scripts/private-model.sh` fetches it with the scorer and the deploy mounts it
at `/app/private-model/shop_templates.json.gz` with `UNFRET_SHOP_TEMPLATES_PATH` pointing at it. This repository has
none (a pre-commit hook refuses one); without it the template part of the check reports nothing. The index holds
template traces seen on at least 15 known fake shops' domains (pages labelled scam
from the fake-shop lists) and on no trust-list shop, with no trace from a stock theme's or plugin's folder that a
trust-list shop uses. A 16-character hash of each trace and its count of fake shops' domains: no domain, shop name or
text. `make shop-templates ARGS=evaluate` gives held-out numbers (trust-list shops split in two by domain;
each fake shop counted only by traces other fake shops share). Rebuild it when the corpus gains fake-shop pages.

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

### Add-ons: Environment, Ethics, Data

The consumer protection scan above is the base check. A request can also turn on optional add-ons (`"addons":
["environment", "ethics", "data"]`, deep checks; off by default, never stored): each gets its own level 0–4 or "Not
enough data", and the overall level is the worst of the consumer protection level and theirs, labelled "Level 4 ·
Raised for Ethics" when an add-on set it; the unadjusted level and each add-on's are in `verdict.addons`. Every deep
check collects the add-ons' facts alongside the level judge, without an LLM (`src/unfret/addons/`); no add-on changes
the scan's own prompts, features or level. Environment reads what the page states (green claims, materials, labels,
ship-from) and the EU energy label (EPREL) and Ecolabel registers; Ethics matches the exact legal name behind the offer
against the US UFLPA and OFAC lists; Data reads the page's sign-up forms, cookie banner and the code it loads (against
the California Data Broker Registry and Unfret's own list of tracking hosts) and, only for a request with Data on, the
shop's privacy policy (once a week per policy). The level definitions, sources, licenses and costs:
[`docs/addons.md`](docs/addons.md).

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

Interactive docs are served at `/docs` (`/openapi.json`). `/v1/analyze*` is free and takes no `Authorization`. Developer and business access (passes, top-ups, x402, the remote MCP server) is a separate service at the same URLs; see [unfret.net/developers](https://unfret.net/developers).

### Free checks for shoppers (no pass, no identity)

Shoppers (the browser extension, the Android app, [`/check`](https://unfret.net/check)) check for free, quick and
deep, with **no pass and nothing that names them or their device** (the client API contract:
[`docs/api-contract-v1.md`](docs/api-contract-v1.md), "Free checks"). Abuse is held back without identity:

- **Proof of work** (`src/unfret/deep_pow.py`): a deep check sent without `Authorization` needs a solved challenge
  from `GET /v1/analyze/challenge` as `proof_of_work`: stateless, HMAC-signed, `UNFRET_DEEP_POW_BITS` (20) leading
  zero bits of SHA-256, valid for `UNFRET_DEEP_POW_TTL_S`, used once. Without one: `428 PROOF_OF_WORK_REQUIRED`.
- **Per-network limits** in memory (`UNFRET_FREE_DEEP_CHECKS_PER_IP_PER_HOUR`, `UNFRET_QUICK_CHECKS_PER_MINUTE`,
  `UNFRET_CHALLENGES_PER_IP_PER_10_MINUTES`; salted hashes, never stored). Nothing in front of the server limits
  anything: unfret.net is DNS only, with no Cloudflare proxy.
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

`/v1/analyze` never charges: a pass sent with it (older store clients send theirs and solve no challenge) gets a
free check under the normal free limits, at most `UNFRET_LEGACY_PASS_FREE_DEEP_PER_HOUR` deep checks per pass an hour
without the proof of work (in memory). Bought checks are spent on `POST /v1/check`, which the developer service
serves. A client that may not link to donations (a Google Play
build) sends `X-Unfret-Donate: off` and gets no donate link. **Donations** ("Support Unfret", `/support`) go through
`/donate`, a redirect to `UNFRET_DONATE_URL`, so the payment link can change without a client release; clicks are
counted as a number a month (`usage_counters` `donate_clicks`), nothing else. A donation buys nothing.

Developer and business access (passes, top-ups, x402, the remote MCP server) is a separate service at the same URLs; see [unfret.net/developers](https://unfret.net/developers).

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/v1/analyze/challenge` | A proof-of-work challenge for a free deep check (and whether free deep checks are paused) |
| `POST` | `/v1/analyze` | Analyse a page, free (with `proof_of_work` for a deep check): `{ "url", "page_content"?, "page_facts"?, "checkout_content"?, "tier"?, "proof_of_work"? }` |
| `POST` | `/v1/analyze/stream` | The same, streamed as server-sent events (`page_type`, `finding`…, `result`) |
| `GET` | `/v1/pricing` | The free tier (`free`: deep checks left today, pause, proof of work, donate link) and report limits (on unfret.net the developer service answers with its price list added) |
| `GET` | `/v1/schema/page-facts` | JSON schema of `PageFacts`, for clients that extract facts themselves |
| `POST` | `/v1/shares/preview` \| `/v1/shares` | Share a result as a link, anonymously (no `Authorization`), see below |
| `GET` `DELETE` | `/v1/shares/{id}` | A shared result; delete it with `X-Delete-Code` |
| `POST` | `/v1/shares/{id}/object` | A shop owner's objection: hides the shared result until reviewed |
| `GET` | `/v1/health` | Liveness probe (version, commit, and the scorers' `model_version` / `quick_model_version`) |
| `GET` | `/v1/health/ready` | Readiness probe (checks the database; says whether the internal API is on) |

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

### The developer service's database role

The developer service (passes, top-ups, x402, OAuth) shares this database. Migration 49 creates the schema `b2b`
and the group role `unfret_b2b_access` (NOLOGIN): read and write on that service's tables, `INSERT` on `usage_events`
and upserts on `usage_counters`, `USAGE, CREATE` on `b2b`, and nothing on the engine's other tables. The engine reads
one thing of it: the view `b2b.legacy_pass_hashes` (a pass's id and hash, nothing else; migration 50), so older store
clients' passes still get their free checks. The login role is made by hand per environment, its password from that
environment's secret store:

```bash
read -rs PW   # from the secret store, not typed into history
printf "CREATE ROLE unfret_b2b LOGIN PASSWORD '%s' IN ROLE unfret_b2b_access;\n" "$PW" \
  | docker exec -i unfret-dev-db psql -q -U unfret -d unfret
```

Migration 51 moves those tables into `b2b`, owned by `unfret_b2b_access`. The engine reads only the view
`b2b.legacy_pass_hashes` (a pass's id and key hash, for older store clients). The engine still connects as the
database's owner (a superuser on dev), whom no `REVOKE` can limit: a non-superuser engine role is the follow-up.

### The internal API (`/internal/v1/*`)

The developer service asks the engine for its analyses over `/internal/v1/check` (a verdict plus `meter`: the LLM
cost in micro-euros and where the verdict came from; `funding` `paid` never touches the free pool, `dev_free` draws
from it and is refused while it is paused), `/internal/v1/pages/fetch` and `/internal/v1/free`. A bearer token,
`UNFRET_INTERNAL_TOKEN`; while it is empty, for a wrong token, and for any request that came through the edge
(`CF-Connecting-IP` or `X-Edge-Peer`) it answers 404. `UNFRET_INTERNAL_MAX_CONCURRENT_CHECKS` (4) analyses run at
once, so paid traffic can't crowd out the shoppers'; past `UNFRET_INTERNAL_CHECK_WAIT_S` (10) waiting for a slot, 503
`ENGINE_BUSY`. The contract is pinned in `tests/snapshots/internal-openapi.json`.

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
single gift can be read; `supporters` counts every donation so far. The page is in the site's look (Familjen Grotesk
and Space Mono from `/static/fonts`, allowed by `font-src 'self'`); the stream has a QR code to `/support`, drawn as
inline SVG. The Play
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

### Clients (`clients/`)

Two minimal clients for the developer endpoints (served by the developer service at the same URLs), MIT licensed, each `check(url) → allow / warn / block` with an Unfret pass, mapped from the four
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

Copy-paste clients for `POST /v1/check` (the developer service), MIT licensed, one file each, in Python and TypeScript: `pass_check` (a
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
| `UNFRET_LLM_REASONING_EFFORT` / `UNFRET_PHOTO_CLAIMS_REASONING_EFFORT` | — | Sent as `reasoning_effort` with the main model's / the photo model's calls (`none` keeps a model that reasons by default, such as GLM-5.3 Flash, from thinking before every short answer); empty: not sent |
| `UNFRET_EMBEDDING_PROVIDER` | `remote` | Review/title similarity: `remote` asks an OpenAI-compatible embeddings endpoint (below), `local` runs [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (MIT) in-process on the CPU instead |
| `UNFRET_TEXT_MODEL_PATH` / `UNFRET_TEXT_MODEL_THREADS` | `models/multilingual-e5-small-int8.onnx` / `1` | The local text model and its CPU threads: `python -m unfret.text_embeddings <path>` downloads it and its tokenizer (pinned by SHA-256, about 135 MB; not in the container image); the similarity is skipped while the file is missing |
| `UNFRET_EMBEDDING_MODEL` / `UNFRET_EMBEDDING_BASE_URL` / `UNFRET_EMBEDDING_API_KEY` | `bge-multilingual-gemma2` / — / — | The remote embedding model and its endpoint and key (empty: the LLM's). The off-topic threshold is calibrated per model (`reviews._CALIBRATION`); a model not listed there gets bge-multilingual-gemma2's |
| `UNFRET_ADDONS` | `true` | Deep checks collect the add-ons' facts (`docs/addons.md`); `UNFRET_ADDONS_EPREL_LOOKUP` / `_EPREL_TIMEOUT_S` (`true` / `5`), `UNFRET_ADDONS_EVIDENCE_LOOKUP` (`true`), and for Data `UNFRET_ADDONS_PRIVACY_POLICY` (`true`), `_PRIVACY_POLICY_MODEL` (`llm`, or `claims` for the claim audit's model) and `_PRIVACY_POLICY_CHARS` (`6000`) |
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
| `UNFRET_MODEL_PATH` / `UNFRET_MODEL_QUICK_PATH` | — (the open model) | A scorer of your own for deep checks / for quick checks; see [The model](#the-model) |
| `UNFRET_PHOTO_CLAIMS` / `UNFRET_PHOTO_CLAIMS_MODEL` | `true` / `mistral-small-3.2-24b-instruct-2506` | The photo check against the listing's count, size and the results its photos show (`photo_claims`, deep checks only), and the vision-capable model it asks, from the same provider; `false` turns it off (no photo is fetched, nothing is spent) |
| `UNFRET_PHOTO_CLAIMS_MAX_IMAGES` / `UNFRET_PHOTO_CLAIMS_IMAGE_PX` / `UNFRET_PHOTO_CLAIMS_MIN_CONFIDENCE` | `3` / `768` / `0.8` | Photos asked about per check (one model call each), their longest side after downscaling, and the confidence below which an answer is dropped |
| `UNFRET_PHOTO_CLAIMS_INPUT_EUR_PER_MTOK` / `UNFRET_PHOTO_CLAIMS_OUTPUT_EUR_PER_MTOK` | `0.15` / `0.35` | The model's prices, only for the cost logged per check |
| `UNFRET_MAX_PAGE_BYTES` | `2097152` | Larger pages are rejected with 413/422 |
| `UNFRET_SKILL_TIMEOUT_S` / `UNFRET_ANALYSIS_TIMEOUT_S` | `45` / `90` | A slow skill is skipped; a slow analysis returns 504 |
| `UNFRET_CONTENT_ATTEMPT_TIMEOUT_S` | `20` | One attempt of the content read (the page text's LLM call); a slower one is abandoned and tried once more (`UNFRET_LLM_MAX_RETRIES`), within the skill timeout |
| `UNFRET_LLM_ATTEMPT_TIMEOUT_S` | `15` | One attempt of every other LLM call (classification, triage, headline, the LLM judge, remote review embeddings); a slower one is abandoned and tried once more, within the skill timeout, or within the analysis timeout next to a skill round |
| `UNFRET_ANALYZE_FETCH_PER_MINUTE` | `10` | Pages fetched per account per minute for URL-only analyses (the `/check` link checker); unreadable pages are free, so this bounds them |
| `UNFRET_POSTGRES_URI` | `postgresql://unfret:unfret@localhost:5432/unfret` | Tables are created on startup |
| `UNFRET_SESSION_SECRET` | — | Signs the free deep checks' proof-of-work challenges, and checks the session tokens older store clients send (the developer service issues them with the same secret); free deep checks are off (503) while empty |
| `UNFRET_PRICE_PER_CHECK_USD` | `0.10` | The price of a bought check as result cards mention it ("from a $10 top-up"); the developer service sells them |
| `UNFRET_DEEP_POW_BITS` / `UNFRET_DEEP_POW_TTL_S` | `20` / `300` | A free deep check's proof of work: leading zero bits of SHA-256 (each bit doubles the work), and how long a challenge stays valid |
| `UNFRET_FREE_DEEP_CHECKS_PER_IP_PER_HOUR` | `30` | Free deep checks per visitor network an hour (in memory, salted hashes) |
| `UNFRET_LEGACY_PASS_FREE_DEEP_PER_HOUR` | `10` | Free deep checks an hour per pass from older store clients, which send a pass instead of a proof of work |
| `UNFRET_FREE_POOL_DAILY_BASE_EUR` / `UNFRET_FREE_POOL_DAILY_MAX_MULTIPLE` / `UNFRET_FREE_POOL_TARGET_DAYS` / `UNFRET_FREE_POOL_LIMIT_DIVISOR` | `3` / `3` / `30` / `10` | The free pool: the daily top-up's base, the day's limit floor in bases, the pot the top-up fills to in days of base (€90), and the share of the day's funds a big pot may spend a day |
| `UNFRET_LLM_PRICES_EUR_PER_MTOK` / `UNFRET_LLM_PRICE_UNLISTED_EUR_PER_MTOK` | Mistral Small 3.2 and GLM-5.3 / `2.00/6.00` | List prices per model, `model=input/output` in euros per million tokens, comma-separated; the second for any model not listed |
| `UNFRET_DONATE_URL` | — | Where `/donate` redirects (an `https://` payment link); empty: donations aren't open |
| `UNFRET_FREE_CHECK_COST_EUR` | `0.005` | The estimated cost of one deep check (LLM and embedding tokens, retries included), until the pool has measured its own average |
| `UNFRET_PUBLIC_COST_PER_CHECK_EUR` | `0.03` | The cost of a free deep check as said in public: `free.deep_checks_left_today` is the euros left today ÷ this |
| `UNFRET_QUICK_CHECKS_PER_MINUTE` | `10` | Free quick checks (rules only) per account, or per visitor network without one |
| `UNFRET_CHECK_EXAMPLES` | the test shop, its sister shop, the clean shop | Links `/check` offers to try, as JSON `[["label", "address"], ...]` (a path for this site) |
| `UNFRET_SHARES_PER_VISITOR_PER_DAY` / `UNFRET_SHARES_DAILY_CAP` / `UNFRET_SHARE_DAYS` | `20` / `1000` / `90` | Shared results: per visitor network per day, in total per day, and how long one stays up |
| `UNFRET_USAGE_EVENTS_ENABLED` / `UNFRET_USAGE_EVENTS_RETENTION_DAYS` | `true` / `400` | Anonymous usage events ("Usage statistics"): off records nothing; how long events and uptime probes are kept |
| `UNFRET_OBJECTIONS_PER_VISITOR_PER_DAY` / `UNFRET_OBJECTIONS_DAILY_CAP` / `UNFRET_OBJECTION_DAYS` | `5` / `200` / `90` | Requests from shop owners (`/objection`): per visitor network per day, in total per day, and how long an open one is kept |
| `UNFRET_TERMS_DRAFT` | `false` | Show a "draft, not in force" note at the top of `/terms` (for a new version of the terms that isn't approved yet) |
| `UNFRET_ADMIN_TOKEN` | — | Bearer token for `/v1/admin/…`; off while empty |
| `UNFRET_INTERNAL_TOKEN` / `UNFRET_INTERNAL_MAX_CONCURRENT_CHECKS` / `UNFRET_INTERNAL_CHECK_WAIT_S` | — / `4` / `10` | The internal API for the developer service ([above](#the-internal-api-internalv1)): its bearer token (off while empty), analyses at once, and how long one waits for a slot |

## Development

```bash
make install           # uv sync + pre-commit hooks
make lint              # ruff, mypy (strict), pydoclint
make test-unit         # fast, no services needed
make test              # unit + integration tests against a throwaway Postgres container
make e2e               # the end-to-end sweep of the shoppers' paths against dev (see Deploying)
make audit             # pip-audit over the locked dependencies
make vat-rates-check   # the vendored Cloudflare ranges vs Cloudflare's list (CI runs it monthly)
make safety-gate       # add the EU Safety Gate's new weekly reports to the vendored index (safety-gate-check: CI, monthly)
make run               # uvicorn with auto-reload
make train             # retrain the scorer into the model store outside the repository (see The model)
make golden            # false alarms on well-known sellers' pages, both tiers (the corpus's golden set; see The model)
```

Unit tests cover the deterministic parts of every skill, the graph routing (with a stubbed LLM), SSRF protection, the
proof of work and the internal API. Integration tests exercise the HTTP API end-to-end against a real Postgres (free
checks, the free pool, labels, shares, migrations and the database roles), with the analysis graph replaced by a test
double so no LLM calls are made.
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
├── routes/            # analyze, pages, labels, shares, live, internal API, health
├── graph/
│   ├── __init__.py    # graph wiring + skill registry
│   ├── nodes.py       # preprocess, classify, early_exit, judge
│   ├── state.py       # shared LangGraph state
│   └── skills/        # one module per skill
├── shares.py          # shared results: share tokens, storage
├── public_result.py   # a result in public wording (no score, never "scam")
├── auth.py            # older store clients' passes and sessions (read-only)
├── db.py, migrations.py  # versioned schema + queries (asyncpg)
├── llm.py             # shared chat model
└── net.py             # SSRF-safe HTTP fetching
```

## Deploying

Two environments, both deployed with [Kamal](https://kamal-deploy.org) to the same server (the app box, behind its Caddy
and kamal-proxy), one Kamal service (`unfret`) with a destination each, and each destination with its own database
accessory and session secret. The developer service runs next to it on the same server and database, at the same
URLs: Caddy sends the developer paths to it and everything else here.

| | dev | production |
| --- | --- | --- |
| URL | https://dev.unfret.net | https://unfret.net |
| Kamal destination | `config/deploy.dev.yml` (containers `unfret-web-dev-<sha>`, DB `unfret-dev-db`; also `engine-dev.internal` on the `kamal` network, for the internal API) | `config/deploy.production.yml` (`unfret-web-production-<sha>`, `unfret-prod-db`) |
| Deployed | **automatically** on every push to `main` (`.forgejo/workflows/deploy-dev.yaml`, through `cd.yaml`) | **only by hand** (`.forgejo/workflows/deploy-production.yaml`, through `cd.yaml`) |
| Repo secrets | `DEV_LLM_API_KEY`, `DEV_POSTGRES_PASSWORD`, `DEV_SESSION_SECRET`; optional `DEV_ADMIN_TOKEN` and `DEV_INTERNAL_TOKEN` (the internal API, the same value as the developer service's) | `PROD_LLM_API_KEY`, `PROD_POSTGRES_PASSWORD`, `PROD_SESSION_SECRET`; optional `PROD_ADMIN_TOKEN` and `PROD_INTERNAL_TOKEN` |

Both use the Inference Cooperative's OpenAI-compatible gateway (GreenPT-hosted models), each with its own key
secret; the older `LLM_API_KEY` (Scaleway) is read only by releases from before the switch. The Kamal secrets files map these onto the app's `UNFRET_*` settings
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
- every production secret is set.

- dev runs the scorer the private model store names now (see "The scorer" above).

Nothing is tagged or deployed when the sweep fails.

It then hands the commit to `cd.yaml`, which deploys **the exact image dev ran** (`kamal deploy -d production
--skip-push --version <sha>`), with no rebuild, and only with the scorer the gate saw dev run. Deploys never run in
parallel and are never cancelled half-way.

**Rolling back production:** run the workflow again with `ref` = the previous release tag (`v0.8.0` or later). The e2e
gate runs against dev, so it refuses a release that dev no longer runs (an older tag once main has moved on); for such
a rollback, deploy that release's image by hand with `kamal deploy -d production --skip-push --version <its commit>`
(like any production deploy, only with the owner's go).

### End-to-end sweep

`tests/e2e/test_dev_sweep.py` (`make e2e`, marker `e2e`; never part of `make test`) checks the shoppers' paths against
a deployed dev, with real infrastructure: health and readiness; a deep check without a pass needs a solved challenge
and runs free, the challenge works once, streamed too; a quick check is free; `/v1/pricing`'s free tier and
`/donate`'s redirect; every page the server can't read (`PAGE_BLOCKED`, `PAGE_UNAVAILABLE`, `INVALID_URL`,
`PAGE_TOO_THIN`) and a validation error answer a free 422; the retired showcase's 404 and the operator endpoints' 401;
and `tests/e2e/test_engine_split.py`: the internal API answers 404 from outside, with or without a token. Fixture pages
come from the forge at the commit dev runs, each URL carrying a per-run marker that must not appear in dev's app logs
or database afterwards (over ssh). It refuses to run against unfret.net. The developer paths (passes, x402, top-ups,
card payments, `/mcp`) have their own sweep with the developer service.

| Setting | |
| --- | --- |
| `UNFRET_E2E_ADMIN_TOKEN` | dev's operator token (repo secret `DEV_ADMIN_TOKEN` in the production gate) |
| `UNFRET_E2E_INTERNAL_TOKEN` | optional: dev's internal token, to check that even the right token gets 404 from outside |
| `UNFRET_E2E_SSH` | `kamal@89.58.58.13`: where to read dev's logs and dump its database; without it the privacy check is skipped |
| `UNFRET_E2E_URL`, `UNFRET_E2E_COMMIT`, `UNFRET_E2E_FIXTURE_REF`, `UNFRET_E2E_NO_SKIP` | the target (default dev), the commit it must run, the commit to serve the fixtures from (default: the one dev runs), and whether a skip fails the run (the gate sets it) |

## Design notes

- **Untrusted input fetching.** Skills download URLs taken from user-submitted HTML. `net.fetch_public` only allows
  http(s), resolves the host and refuses loopback, private, link-local (cloud metadata) and reserved addresses,
  then connects to the address it checked (Host header and TLS SNI keep the original name), so a second DNS answer
  cannot rebind the request. Every redirect hop is re-validated and response size is capped.
- **Fail soft.** Each skill runs under its own timeout; a skill that fails or hangs reports "unavailable" to the
  judge instead of failing the analysis. The whole analysis has a deadline too (504 when exceeded).
- **Bounded input.** Request bodies over `UNFRET_MAX_PAGE_BYTES` are refused before they are parsed.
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

Nothing announced: what Unfret offers is what the pages describe.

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
- With `UNFRET_EMBEDDING_PROVIDER=local`, review/title text embeddings come from [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (MIT; int8 ONNX export by Xenova), run locally through ONNX Runtime and [tokenizers](https://github.com/huggingface/tokenizers) (Apache-2.0).

## License

The code is open source under two licenses:

- [AGPL-3.0](LICENSE): this backend (including the trained scorers in `src/unfret/scoring/`), the
  [browser extension](https://git.kroshtan.com/kroshtan/unfret_extension) and the
  [Android app](https://git.kroshtan.com/kroshtan/unfret_android). Anyone who runs a changed version as an online
  service must publish their changes.
- MIT: the MCP server in [`mcp/`](mcp/), the clients in [`clients/`](clients/) and the examples in
  [`examples/`](examples/), so other software can build them in without taking on the AGPL.

Releases made before the switch to AGPL stay under MIT. Not published: the labelled training corpus (scraped
pages and third-party review data that can't be redistributed), the image index seed and the retrained scorers (see
[The model](#the-model)), and the developer service (passes, top-ups, x402, the remote MCP server), which runs at the
same URLs.
