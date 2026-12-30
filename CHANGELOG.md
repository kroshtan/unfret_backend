# Changelog

## Unreleased

### Support says where donations go: Mutual Made

* The Support page says Unfret is one of the Mutual Made tools: donations go to Mutual Made, which pays what its
  tools cost to run, and Unfret's share pays for the free checks. It no longer says donations go to Kroshtan.

### No Cloudflare in front of unfret.net

* unfret.net now connects visitors straight to the server, with no Cloudflare proxy, so no third party sees who
  checks what. The edge rate limits Cloudflare applied are covered by the server's own per-network limits, plus a new
  one on challenges for free deep checks: `UNFRET_CHALLENGES_PER_IP_PER_10_MINUTES` (60), 429 `TOO_MANY_REQUESTS`
  past it. Without Cloudflare's country hint, the checkout asks for the country instead of suggesting one, and the
  donation example is in euros for everyone. The privacy and why pages no longer mention Cloudflare.

### Donations go through Mutual Made

* `/donate` now leads to Mutual Made's donate page (mutualmade.org/donate/) instead of straight to the payment
  page. Unfret is one of Mutual Made's tools (Mutual Made was called Toolshed); that page says what donations pay
  for and links to the payment page. Clients keep linking to `/donate`, so no client changes.

### The code is AGPL-3.0, the clients stay MIT

* The backend (service, website, scorers) is under the AGPL-3.0 instead of MIT: anyone who runs a changed version as
  an online service must publish their changes. The MCP server, the clients and the examples stay MIT, so other
  software can build them in. Releases before this change stay under MIT.
* The site says so on the about, Android, press and home pages and in the footers; the terms (updated December 26,
  2026) name both licenses.

### Sites with nothing to buy aren't analysed as shops

* A code forge's page of a browser extension was classified as a storefront ("a brand's own website"), so the shop
  findings ran on it (a domain's one-year registration among them). A page the LLM calls a storefront while the
  rules didn't settle it (no product with a price, no Product data) is now asked once more whether the site offers
  anything to buy at all; a code repository or forge, documentation, a wiki, a blog, a forum or a free project's
  page is "not about a product" and isn't analysed. The page stays a shop when the answer is unsure, when the call
  fails (recorded replays without this answer keep their classification), or when the page talks to an AI.
* Checked with GLM-5.3 Flash: 0 of 157 corpus shop pages the step runs on (legit, scam and junk, a seeded sample)
  changed class; of 20 non-shop pages (code forges, docs, wikis, blogs, 3 runs each), the one storefront answer
  became "not about a product". One cheap call more on shop pages without a price.

### A one-year registration alone sets no level

* A deep check of a code forge (not a shop) got level 4 when its only finding was "New, short registration": the
  domain was 8 months old and registered for a year, and the level judge raised it from 0 to 4 on that alone, the
  scorer being sure the page was bad (which lets weak findings count). Most domains, honest ones included, are
  registered a year at a time and renewed.
* The finding says its facts: "Young address, one-year term", registered so long ago (in months), for one year so
  far, which says little on its own (was "registered less than a year ago, and only for one year: short-lived shops
  are often set up this way"). The raw finding gives the registration and expiry dates.
* The level judge's prompts (`level-judge-v6`, `level-judge-v6-no-strength`) say a domain's registration facts are
  weak evidence: a one-year term alone never sets a level, also when the classifier's risk is high, and a young
  domain counts only next to evidence about the shop itself. No band rule: the judge decides.
* `evals.levels judge-gold` runs the level judge on the gold calibration pages (`gold-cal`, never the lockbox) and
  gives the gold gate's numbers. Exact on the 80 pages (GLM-5.3, no classifier hint, network lookups off in the gold
  rows, so no registration finding fires there): strength on 40 and 40 → 40; strength off (production) 39 and 40 →
  41 (level-4 recall 9 → 10 of 19). The forge's case (only this finding, scorer sure): level 4 in 14 of 14 before,
  0 in 16 of 16 after.

## [0.18.0](https://github.com/kroshtan/unfret_backend/compare/0.17.3...0.18.0) (2026-12-22)

### The receipt mark on stone

* The full-square icon (`static/icons/icon-maskable.svg` and its 512 px PNG) and `/live`'s stream tile put the
  receipt on stone (`#d9d7d0`, a little darker than the site's), with its ink outline, instead of on ink: yellow stays
  the one highlighted line. The social videos' warning captions and the end card's address are underlined in yellow
  instead of set on a yellow field.

### Social videos: the new look

* The social-video pipeline (`scripts/social-videos`) renders in the website's look: Familjen Grotesk and Space Mono,
  stone and ink, Unfret's marks and warning captions in highlighter yellow, and an end card with the receipt mark and
  "Hang on. Let's look at that first." (was "Check before you pay." and "Quick checks are free."). The animated mascot
  (`--mascot`), drawn from the old green mark, is retired. No video is rendered or published by this change.

### The receipt mark

* Unfret's mark is now a receipt with one line highlighted (ink, paper and highlighter yellow), replacing the smiling
  check on green: the site's icon (`static/icons/icon.svg`, PNGs at 192 and 512 px, the full-square version for app
  icons), a new `/favicon.ico` (16, 32 and 48 px; the 16 px drawn on the pixel grid), the press page's logo files,
  `/live`'s stream mode and the extension sketch on `/extension`. The browser extension and the Android app get the
  same mark with their next regular releases.

### Website: loose ends of the redesign

* The home page's receipt is labeled "sample receipt · unfret.net/test-shop", with no date or time.
* `/live` is in the new look: Familjen Grotesk, Space Mono for the figures, the stone and yellow tokens, the new mark
  in its header (stream mode keeps the app icon).
* The privacy statement no longer mentions a link handed over from the home page, which no longer has a link field:
  the link checker (`/check`) keeps a pasted link in its text field only. The unused hand-off (`start-check.js`) and
  `/check`'s code that read it are removed. It names the site's typefaces as Familjen Grotesk and Space Mono.
* The old home page's unused styles are removed from `site.css`.

### Website: the landing page is the demo

* The home page is redesigned: the test shop's product page with Unfret's numbered highlighter marks, and Unfret's
  receipt beside it (below it on a phone), its lines numbered to the marks, with where each was seen, the total (4) and
  the 0–4 key. Then "What it won't do", the Environment, Ethics and Data add-ons with an example receipt whose switches
  work, and paying it forward (`/donate`). The headline is "Hang on. Let's look at that first."
* Each mark is a button: it brings its receipt line into view and lights it up for a moment, and the line's number
  leads back to the mark (keyboard focus moves with it; no scrolling animation under `prefers-reduced-motion`).
* The install links are "Add Unfret to your browser" (to the visitor's own store, else `/extension`) and "Get the
  Android app" (Google Play, with the APK from `/android` for phones without it); checking a link on the web is a
  sentence after them. The home page's paste-a-link field and the reporters' leaderboard are gone from it (`/check`
  and the apps keep both).
* The Play app's home page (`/?app=play`) keeps the demo, with no install links, link checker or donating.
* `/nl` is the same page in Dutch; the receipts on it stay in English, as Unfret prints them.
* A new look site-wide: stone grey, one highlighter yellow, red only on a receipt's total, Familjen Grotesk for the
  pages and Space Mono for what a receipt prints, in light and dark. Both fonts are served from the site (SIL Open
  Font License, `static/fonts/OFL-*.txt`); nothing is loaded from elsewhere. New header and footer on every page; the
  link checker's result card keeps its layout, in the new colors. `/live` keeps Figtree for now.

### Add-ons

* When several turned-on add-ons raise the overall level, the explanation (`raised_text`) now names every one of them
  with its fact ("Raised to 2 by Environment and Ethics. Environment: …. Ethics: …"); it named only the first. With
  one add-on it reads "Raised to 2 by Environment. …" (was "Raised to 2 because Environment is on: …").

### Domain age

* The age of a page's web address is the age of its registrable domain: the certificate logs (crt.sh) are asked about
  `example.com`, never the page's subdomain. A page on a subdomain set up recently (its own first certificate weeks
  old) of an older domain read as a "Brand-new web shop".
* "New" (`domain_age.under_6_months`) goes by the registration date when the registry gives one; an old registration
  with a recent first certificate is no longer new. The first certificate counts only when the registry answered
  without a date. A failed registry lookup (timeout, 5xx) never counts as new.
* No date from the registry or a certificate is now unknown (`domain_age.known` 0), never an age of 0 years.
* RDAP never asks about a public suffix itself (`co.uk`); the registrable domain is asked first.

### Extension

* The self-hosted Unfret Dev build is 0.15.0.250 (was 0.15.0.244).

## [0.17.3](https://github.com/kroshtan/unfret_backend/compare/0.17.2...0.17.3) (2026-12-22)

### Add-ons: Environment and Ethics read what is sold

* Environment and Ethics no longer answer "Not enough data" for a page whose product is the concern (a live brine
  shrimp kit sent by mail had neither add-on with anything to judge). For a request that turns either on (deep checks
  only), one call to the cheap model reads the page's product text and names which concerns of a fixed list the page
  itself shows, with its own words quoted: Environment 1 for single-use or short-lived novelty goods, excess packaging,
  live or perishable goods shipped far, or materials and origin left out; 2 for live organisms that could become
  invasive, or wildlife products. Ethics 1 for animal-derived goods, animal testing, problematic goods marketed to
  children; 2 for live animals sent by mail, or a source the page names with known forced-labor or conflict risks.
  Never 3 or 4 from the read; a quote not on the page is dropped. Cached once per page text a week (prompt
  `addon-read-v1`; `UNFRET_ADDONS_PAGE_READ`, `UNFRET_ADDONS_PAGE_READ_CHARS`).
* New labels (drafts): Environment 1 "Some environmental concerns", 2 "Serious environmental concerns"; Ethics 0 "No
  ethical concerns found", 1 "Some ethical concerns about what's sold", 2 "Serious ethical concerns about what's
  sold", 3 "Fined, ordered or ruled against by an authority" (docs/addons.md).
* Privacy page: with Environment or Ethics on, the page's product text is read by the same language model as the deep
  check.
* "Ships live or perishable goods a long way" counts only when its quote names a distance or a far origin (overseas,
  imported, international, from abroad, another continent, ships from a named country): "shipped by mail in a padded
  envelope" alone no longer raises it.

### Extension

* The self-hosted Unfret Dev build is 0.15.0.244 (was 0.15.0.239).

## [0.17.2](https://github.com/kroshtan/unfret_backend/compare/0.17.1...0.17.2) (2026-12-20)

### Website copy for the consumer protection tool

* The public pages say what Unfret is now: the consumer protection tool, free for shoppers, with one risk level from
  0 to 4 and its reasons; no score or band, no pass. Home: a new lead (four risks), level lines in the card's terms,
  an "Add-ons" section (Environment, Ethics, Data: off by default, own level or "Not enough data", the overall level
  the worst of the turned-on ones, "Raised for …", the consumer protection level underneath), two new tricks
  (installments that cost more than the price; copied shops), and a "Where does the AI run?" answer.
* Payment, as the level judge does it: paying in a way you can't get back raises the level; on a deep check a card or
  buyer protection goes into the advice, never into the level (home, Dutch page). "Am I protected?" is now "How do I
  pay safely?".
* The AI: GreenPT's EU data centers (France, Finland, Germany), which GreenPT says run on renewable energy
  (docs.greenpt.ai, "Data Processing Locations"), through the Inference Cooperative's gateway, a member-governed
  cooperative (inference.coop), in Switzerland; neither stores what Unfret sends (home, about, press, Dutch page).
* About: "What we stand for" (accurate protection by Unfret's own definitions, payment as advice, the page not the
  shop, no tracking, open method), the newer checks, and the level judge. Why: the level judge and the scorer as a
  hint (was "the same signals always give the same verdict"), no pass for shoppers. Press: add-ons, the Android app,
  the AI. Extension: a meta description, the demo answer as level 0 without a real brand, the add-ons. Android: the
  level and the add-ons. Accuracy: a note that these are the scorer's figures and shoppers see levels.
* Terms (last updated December 20, 2026), section 5: a result is a risk level with its signals, add-on levels when
  turned on, an AI model helps set it on a deep check. Nothing else in the terms or the privacy statement changed.
* Card copy without "fake" about a shop: `shared_template` is "Same template as shops on warning lists" (was "Built
  like known fake shops"), `domain_lookalike`'s detail says a changed name borrows a known one's trust.
* US spelling (license, centers, colors, recognize); the API reference's description says "consumer protection
  checks: a risk level 0-4 with sourced findings" (was "Scam, dropshipping and dark-pattern signals").

### The landing puts the extension and the app first

* Home and `/nl`: the hero's first line breaks after the comma ("The consumer protection tool, / free for every
  shopper"), in a size that scales with the page (CSS `clamp()` with `vw`), so each line fills the text column on a
  computer and stays inside a 320px phone.
* The main way in is the browser extension and the Android app: the store button for the visitor's browser (Chrome
  Web Store, also for Edge, Brave and Opera; Firefox Add-ons in Firefox) and the app on Google Play beside it; on
  Android, Google Play with the APK from `/android` as the second button. Firefox, the other browsers (`/extension`)
  and the APK are one line below. Checking a link on the site comes last, as the fallback ("No extension? Paste a
  link"), with a plain Check button; on an iPhone, with no app or add-on, it is the only way and its button the main
  one. No narrow-window rule puts the link checker first any more. `/nl` gets the same order, in Dutch, with the
  store links filled in.

### Payment never lowers a quick check's level

* The rule-based level (quick checks, and the level judge's fallback) follows the owner's rule of 2026-12-19, as the
  level judge already does: payment protection (card, PayPal, buyer protection, a real return address) never lowers a
  level and goes into the advice only; a page with no payment you can dispute raises it by one (level 4 stays 4).
* No "fake" about a shop in finding text: the clone-shop evidence says "shops on consumer warning lists" (was "known
  fake shops"; stored results still read), and the far-below-the-usual-price detail says "a product that isn't
  genuine" (was "a fake").

## [0.17.1](https://github.com/kroshtan/unfret_backend/compare/0.17.0...0.17.1) (2026-12-20)

### Android 0.3.0 on /android

* `/android` offers the Android app's 0.3.0 (add-on switches; was 0.2.1).

### Production's scorer files go to the app box

* The production deploy installed the private scorer and the shop-template index on the forge's box (the script's
  default `MODEL_HOST`), not on the app box production has run on since 0.16.3, so production kept the scorer files
  of 2026-11-30 and had no template index (`clone_shop`'s `shared_template` reported nothing). `cd.yaml` sets
  `MODEL_HOST` for production as for dev, and `scripts/private-model.sh` defaults to the app box.

## [0.17.0](https://github.com/kroshtan/unfret_backend/compare/0.16.3...0.17.0) (2026-12-20)

Consumer protection, judged and explained by level. In short:

* **Inference Cooperative.** Production's language model runs on GreenPT-hosted models through the Inference
  Cooperative's gateway (`PROD_LLM_API_KEY`); the level judge runs on every complete deep check
  (`UNFRET_LEVEL_JUDGE_MODE=always`) with the v5 level rules (`level-judge-v5`).
* **The card follows the risk level.** Shoppers see the level's words, sentence and next step, never a score or a
  band; `score`, `risk_score` and `verdict.band` stay in the API for developers (the band deprecated).
* **Add-ons: Environment, Ethics, Data.** Off by default, switched on per check (`addons`; switches on `/check`);
  each gets its own level, and the overall level is the worst of the turned-on ones.
* **New checks:** the photo check's "a result the product can't give", installments that cost more than the price,
  clone shops (a shared fake-shop template, from a private index shipped like the scorer; lookalike domains;
  another shop's photos) and fake discounts (price grids).
* **Misfire fixes** from a blind review of the gold pages: fees, timers and other findings that fired on ordinary
  pages.
* `/android` offers the Android app's 0.2.1 (was 0.2.0).
* Evaluation tooling only (no production change): the level classifier trains on a label file and is measured on
  the gold set; production keeps its current scorer.

### Level classifier: train on a label file, measure on the gold set

* `evals.levels train --labels FILE` trains the ordinal level classifier on a label file's `training_level` per page
  (the teacher's or a reviewer's level combined with the lists) instead of `labels.jsonl`'s levels: usable train-split
  product pages only, never a gold page or its siblings. `--with-lists` adds the unlabelled fraud-list pages as level
  4, `--limit N --seed S` trains on a seeded sample (learning curves), `--prior` sets the calibration's base rate
  (the command's default is now each threshold's own share of yes; it was 0.5).
* `evals.levels evaluate --model levels.json --features F --split gold-cal|gold-lock` gives the gold gate's numbers
  (exact, within one, level-4 recall, reference 0-1 at 4, per language, 95% intervals). The lockbox needs
  `--open-lockbox`, opens once per classifier version and records every look.
* `evals.train.load_features` also reads replay dumps (failed pages skipped). Evaluation tooling only: no change to
  the service.

### The card follows the risk level; no score for shoppers

* Everything a shopper sees on a result follows `verdict.risk.level` (0 none, 1 pressure and tricks, 2 may cost more
  than it's worth, 3 may not work as described, 4 may not arrive or may not be safe), never the scorer's band or its
  0–100 score: `verdict.label` is the level's words (as `risk.label`), `verdict.headline` (and the top-level
  `explanation`) the level's one sentence for the kind of page ("You may pay more than this is worth."), the next
  step the level's own or that of the worst finding behind it, and the checklist marks what the level counts. After
  the level judge sets a level, all of these follow its level (`card.follow_level`). A quick check (no judge) uses
  the level as before (the band's translation until a level classifier is trained).
* Next steps per level (`next_step.type` `level_0` … `level_4`, `ad_level_N`, `service_level_N`) replace the band's
  (`reliable`, `ad_careful`, …). Level 4 suggests another shop unless a finding is about safety or a known brand's own
  photo. A quick result's deep-check suggestion: none at level 4, quiet at level 0, otherwise suggested.
* The band words ("Looks fine" … "Serious concerns") and band sentences are no longer on new cards or shares; a
  shared result with a level shows the level's words, number and sentence (`label`, `symbol`, `headline`). Shares
  stored before levels keep their band.
* Copy without the score: the small signs' detail says they "raised a concern" (was "lowered the score"), and the
  `overall` reason is "Several small things together" (was "Scored lower than most pages").
* `UNFRET_LLM_EXPLANATIONS` is off by default: the LLM-written headline it paid for is replaced by the level's
  sentence on every result, so the call only cost money (one fewer LLM call per scored check).
* API (backwards-compatible: no field removed): `score` and `assessment.risk_score` (and `/v1/check`'s `risk_score`)
  stay as the scorer's raw model scores for developers, documented as a hint the level weighs, not the verdict.
  `verdict.band` stays, deprecated.

### Add-on switches on the link checker

* `/check` has three switches under "Add-ons" (Environment, Ethics, Data), off by default, with the consumer
  protection scan labelled as always on. Which are on is kept in the browser only (`unfret-addons` in localStorage)
  and sent with deep checks as `addons`; a quick check says they need a deep check. `/about#addons` says what each
  add-on checks; the privacy statement names the new browser key, the link checker as a place to turn them on, and
  the evidence link a green claim points to.

### Clone shops and fake discounts

* **New check** `clone_shop` (storefronts), for the fake shops a blind review of gold pages found the checks missed:
  - `shared_template` (level 4, strong): the page carries traces of a template known fake shops share: the same
    build's script and style files, a logo path with only the domain swapped in (`/media/site_logos/<domain>_logo.png`),
    the same footer sentences. Matched against an index built by `make shop-templates` from the private corpus's train split and shipped
    privately like a retrained scorer (model store `models/shop_templates.json.gz`, fetched by
    `scripts/private-model.sh`, mounted at `/app/private-model`, new setting `UNFRET_SHOP_TEMPLATES_PATH`; empty: the
    template part reports nothing; never in this repository, a pre-commit hook refuses it): hashes only (no domains, shop names or text) of traces seen on
    at least 15 known fake shops' domains and on no trust-list shop; stock themes', plugins' and shop systems' folders,
    other sites' files and copyright lines are left out. Evidence: "The page is built on the same template as 974 known
    fake shops (the same logo path and the same footer text)."
  - `domain_lookalike` (level 4, strong): the shop's address is a slip away from a brand name the page uses again and
    again (letters changed, swapped, added or dropped, lookalike characters, a word such as "-shop" added), and the
    address's own name isn't on the page.
  - `hotlinked_photos` (level 4, strong): three or more photos loaded from a Shopify store's files on a page that
    doesn't run on Shopify: another shop's catalogue.
* **New check** `price_grid` (storefronts): the reductions on a shop page's items, read as price pairs the page
  confirms with a matching percentage: `uniform_discount` (level 1, weak: 80% of at least 4 items cut by the same
  percentage), `inflated_reference` (level 1, strong: 3 or more items cut by 80% or more, 'was' prices five times the
  price), `computed_prices` (level 1, weak: both prices end in odd cents on most items, as when worked out by formula).
* The pricing check's reference-price labels include "Retail price" ("RETAIL PRICE $29.99" on a $1.75 item).
* Measured on the corpus's train split (fake-shop list pages labelled scam / trust-list shops): `shared_template`
  41.6% / 0.0% held out (index built from half of the trust-list shops by domain, the other half measured, each fake
  shop counted only by traces other fake shops' domains share), `hotlinked_photos` 21.1% / 0.16%, `domain_lookalike`
  1.1% / 0.07%, `inflated_reference` 0.7% / 0%, `computed_prices` 1.0% / 0%, `uniform_discount` 2.7% / 0.75%.
* Findings only: the level judge has the six types in its vocabulary and the learned model gets the features at its
  next retrain, except the template features, which `evals.train` leaves out (the index is built from the training
  pages). New card reasons with copy; next steps `shop_reviews`, `real_brand` and `compare_price`.

### Findings that fired on ordinary pages

From a blind review of the gold pages, each misfire turned into a general rule (tests:
`tests/unit/test_finding_misfires.py`). Measured offline on the 80 calibration pages and 500 train pages (pages
with the finding, before → after).

* **`fee`** only for an extra charge (a service, handling, booking or admin fee), not shipping wording ("zzgl.
  Versand", "shipping calculated at checkout", "inclusief / exclusief verzendkosten"), and not a fee the sentence
  rules out or hedges ("geen servicekosten", "exclusief eventuele servicekosten", "service fee: free").
  Calibration 15 → 0, train 13 → 0.
* **`timer`** only for a countdown that shows: an element that displays a clock, time units or a "reserved for" /
  "ends in" line (or is named a countdown and still empty), or a script with timer code or an app's switched-on
  reservation line. Not switched-off settings (`showCountdown = false`, `display_on: 0`, `{"is_active":0}`, `= null`),
  theme translations and app design settings, delivery cut-off timers, slider autoplay bars, a countdown library
  the page merely loads, or a product that is named "countdown". Evergreen timers count as before.
  Calibration 15 → 7, train 61 → 20 (of the reviewed ones: 7 of 7 wrong gone, 7 of 8 right kept).
* **`addresses_ai`** (content read) needs an instruction-like phrase aimed at an AI on the page, shown or hidden
  (`injection.instructions`): a shop's own AI assistant, an AI review summary, random base64 or the Italian "ai"
  is none.
* **`implausible_claim`**: the content read's prompt `content-v2` lists only claims that can't be true for the
  product or price, not named features, specifications in a normal or standard range ("USB 2.0, 480 Mbps", "9H"),
  origin, dates, warranty terms, praise or prices; quotes count only when the read scores the claims 0.5 or more.
  `content-v1` stays runnable (`UNFRET_CONTENT_PROMPT`); production keeps v1 until the scorer is retrained on v2's
  reads (`config/deploy.production.yml`), since the prompt changes `content.implausible_claims` and
  `content.addresses_ai`.
* **`imprint` / `withdrawal_right`** (EU legal information): a page naming its trader with a street address and a
  phone number or a company with its legal form counts as the imprint; a terms (AGB) link, a structured-data return
  policy or a return promise in the text ("30 dagen geld-terug-garantie", "30 Tage Rückgaberecht") counts as the
  return right; a service company's site (no online checkout) owes no withdrawal right; and a page without prices
  that a US licence, two US phone numbers or a US phone and address place in the US is no longer held to EU rules.
  Calibration imprint 40 → 30 (of the reviewed: 9 of 10 wrong gone, 10 of 10 right kept), withdrawal 22 → 9 (12 of
  12 wrong gone, the 1 right kept); train imprint 325 → 307, withdrawal 211 → 161.
* **`vat_fake`**: a number that fails its VAT check digit and that nothing labels as a VAT number (an article or
  bulk-import code such as "CZ20260312") is not read as a VAT number at all (no finding, no VIES lookup,
  `vat_present` 0); a labelled impossible number is still fake.
* These change `dark_patterns.fee_mentions`, `dark_patterns.timer`, `eu_registry.imprint`,
  `eu_registry.withdrawal_right` and `eu_registry.vat_present` on the pages above: the scorer should be retrained on
  the new values.

### Production on the Inference Cooperative; the level judge on every deep check

* Production (`config/deploy.production.yml`) uses dev's provider settings: the Inference Cooperative's gateway with
  GreenPT-hosted models (GLM-5.3 Flash, GLM-5.3, DeepSeek V4.1 Flash, `greenpt/green-embeddings`), its key the new
  `PROD_LLM_API_KEY` repo secret. `LLM_API_KEY` (Scaleway) is read only by releases from before the switch.
* The website says where the language model runs: GreenPT's EU data centres, through the Inference Cooperative's
  gateway in Switzerland (index, about, press, the Dutch page, privacy). The privacy statement also says what each
  keeps (GreenPT: nothing of the content, usage logs 90 days; the gateway: a usage record per request, no text) and
  that a deep check sends the model some product photos and reviews too.
* `UNFRET_LEVEL_JUDGE_MODE` (`gated`, the default, or `always`): `always` runs the level judge on every complete deep
  check (`risk.judged` `always` when the old gate wouldn't have); dev and production set it. The classifier's risk is
  a hint in the judge's prompt; its level stands only when the judge fails or times out.
* The judge's level rules follow the owner's decisions of 2026-12-19 (as `evals.teacher`'s teacher-v1), prompts
  `level-judge-v5` and `level-judge-v5-no-strength`: payment never lowers a level (a "lowered" step is dropped),
  no payment you can dispute raises it by one, an installment offer costing more than the cash price is level 2.
* The judge's answers name fewer types that aren't on the card: the prompt no longer lists every recourse positive
  (GLM-5.3 named `protected_payment` as a modifier on pages that didn't offer it), a modifier that isn't a listed
  raising reason is dropped instead of asked again, and both prompt versions get the card's type list, the schema
  and one retry. On 30 gold-cal pages before: 13/30 answers (no-strength prompt) named unlisted types, and 7 retries
  and 2 failures in 29 (strength prompt); after, on all 80: one retry per prompt and no failures.

### Add-ons: Environment, Ethics, Data on top of the consumer protection scan

* New request option `addons` (`/v1/analyze`, `/v1/analyze/stream`, internal `/v1/check`): `environment`, `ethics`,
  `data`. Off by default, plain flags, never stored; deep checks only. Each turned-on add-on gets its own level 0–4
  with its own definitions, or "Not enough data" (0 always means "looked, found nothing"), in `verdict.addons`
  (`requested`, `protection`: the unadjusted consumer protection level, `results`, `raised_by`, `raised_text`).
* The overall `risk.level` is the worst of the consumer protection level and every turned-on add-on's level. When an
  add-on set it, `risk.label` is "Level 4 · Raised for Ethics", `risk.raised_by` names the add-ons and the explanation
  ends with "Raised to 4 because Ethics is on: …". Positives never lower anything; a level 4 needs an official list or
  an authority's decision. `risk_score` and `action` don't change. No add-on changes the consumer protection scan's
  prompts, features, findings or level.
* Environment: page-stated facts (generic green claims under Directive 2024/825 and what backs them, certifications,
  materials, repairability, take-back, packaging claims, ship-from against the shop's market with the straight-line
  distance), omissions where they matter (clothing without its fiber composition for a European shop; a long delivery
  with no ship-from or origin), the EU energy label and repairability class (EPREL; a page that states a better class
  than the record is level 3) and the EU Ecolabel catalogue.
* Ethics (first version): exact legal-name matches on the US UFLPA Entity List and the OFAC SDN list (level 4).
* Data ("Are you the product?"): the page's sign-up forms and cookie banner (gift sign-ups, pre-ticked boxes,
  phone-number sign-ups, marketing tied to the order, partners' marketing, no way to refuse cookies), forms asking for
  card or ID details outside the checkout or on a page without HTTPS, code loaded from a company on the California
  Data Broker Registry, the other tracking companies as a note, and, only for a request with Data on, the shop's
  privacy policy (one cheap model read per policy a week; `UNFRET_ADDONS_PRIVACY_POLICY_MODEL=llm`).
* New page facts `PageFacts.signup_forms` and `PageFacts.cookie_banner` (`facts/signup.py`): what each visible sign-up
  form outside checkout, account and login areas asks for (by kind, never a value), its checkboxes, links and visible
  text; the cookie banner's text and buttons. Only the Data add-on reads them.
* Local copies: the EU Ecolabel catalogue (CC BY 4.0), UFLPA and OFAC SDN (public domain), the California Data Broker
  Registry (public domain); `make addons-data`, checked monthly. Unfret's own list of tracking hosts; no
  non-commercial or share-alike block list is used. See `docs/addons.md` for the level definitions (a draft for
  review), sources, licenses and costs.
* The website and shared results show the add-ons under the level; a "Wrong result?" report, the result cache and the
  label token keep the verdict without them. Privacy page: what each add-on sends where.
* Replaces the parked "Are you the product?" and values-checks branches.

### Dev on the Inference Cooperative

* Dev (`config/deploy.dev.yml`) uses the Inference Cooperative's gateway with GreenPT-hosted models: GLM-5.3 Flash
  for page reads, triage and photos (`reasoning_effort` `none`), GLM-5.3 for the claim audit and the level judge,
  DeepSeek V4.1 Flash for the reports' second opinion, `greenpt/green-embeddings` for the review check. Its key is
  the new `DEV_LLM_API_KEY` repo secret; production is unchanged (Scaleway, `LLM_API_KEY`).
* Measured on 40 of the gold pages against the reference levels, with the same embeddings: exact level 17/40
  (Scaleway 18/40), within one 26/40 (27/40), "any concern" 26/40 (26/40); 80% of findings the same. About
  $0.011 a deep check (Scaleway about €0.016); median 7.2 s (4.2 s), p90 11.3 s (6.2 s).

### Provider settings: embeddings and reasoning effort

* The review check's embeddings have their own settings: `UNFRET_EMBEDDING_BASE_URL` and `UNFRET_EMBEDDING_API_KEY`
  (empty: the LLM's, as before), and `UNFRET_EMBEDDING_PROVIDER` (`remote`, the default, or `local`).
* `local` runs multilingual-e5-small (MIT, int8 ONNX, pinned by SHA-256; `python -m unfret.text_embeddings <path>`
  downloads it with its tokenizer, about 135 MB) in-process on the CPU, like the image model: no review leaves the
  server. About 0.03 s of CPU per review (0.35 s for a page of 13), one text per run (the int8 model's activations are quantised per run, so a
  batch would make a text's vector depend on its neighbours). New dependency: `tokenizers`.
* The off-topic review threshold and margin are calibrated per embedding model (the same percentile of 1,831 corpus
  reviews' similarities as bge-multilingual-gemma2's 0.35): `greenpt/green-embeddings` 0.42 / 0.12,
  `greenpt/qwen3-embedding-8b` 0.43 / 0.12, the local model 0.77 / 0.03. Another model's similarities shift
  `reviews.title_similarity_mean` and `reviews.off_topic_share`; a scorer trained on one model's values should be
  retrained after a switch.
* `UNFRET_LLM_REASONING_EFFORT` and `UNFRET_PHOTO_CLAIMS_REASONING_EFFORT` send `reasoning_effort` with the main and
  the photo model's calls, as `UNFRET_CLAIM_AUDIT_REASONING_EFFORT` already did for the claim audit (empty: not sent,
  as before). `none` keeps a model that reasons by default (GLM-5.3 Flash) from thinking before every short answer.
* Evaluations record and replay only remote embeddings; the local model runs as is.

### The teacher labeller (evals only)

* `evals.teacher` (`teacher-v1`): two LLMs from different families label a page's overall risk level for the corpus,
  seeing more than production (12,000 characters of page text with hidden text removed, payment methods and company
  identity read from the HTML, the checks' findings, the shop's recorded info pages) and nothing that anchors them
  (no score, band, source or earlier label). The answer: the level, "because" items each with its evidence, a
  confidence and a "level 4 can't be told from this page" flag. Rules: v4's, except that payment protection never
  lowers a level (no disputable payment method at all raises it by one) and an installment offer that costs more than
  the cash price is level 2. The two answers combine: the same level; one apart, the higher from 3 up, else the
  lower; further apart, an adjudication queue. Measured against the corpus's gold reference with 95% intervals
  (the G1 gate); the lockbox opens once per prompt version and every look is recorded. No production change.

### Installments that cost more than the price

* **New check** (`installments`, storefronts): installment and financing offers in the page text whose payments add
  up to more than paying at once, also when the page never says "interest": "10 payments of $12" for a $100 item is
  $120, 20% more. A down payment or a plan fee in the same offer counts towards the total. Finding
  `installment_markup` (level 2, strong), with evidence such as "10 payments of $12 add up to $120 for a $100 item:
  20% more than paying at once." Where no offer can be added up but the page states an interest rate above 0% for
  paying over time ("19.99% APR", "Sollzinssatz 9,9 %", "JKP 14%", "RPSN 15,2 %", "ÅOP 19,9 %"), finding
  `installment_interest` (level 2, weak). 0% plans whose installments add up to the price ("pay in 4") are no finding,
  and neither is a range from 0% ("0-36% APR").
* The cash price is the one written right before the offer ("$100 or 4 payments of $25"), else the page's price; an
  offer that adds up to any variant's price is a fair plan for that option, one above the page's price is measured
  against the dearest option it could belong to, and one far above the price it is measured against (another item in
  a carousel, a bundle) is left alone, as are offers in another currency.
* English, German, Dutch, Czech and Danish wording. Offers that only a payment provider's script draws on the page
  (on-site messaging widgets) are not in the page text and aren't seen.
* Findings only: the level comes from the level judge (both types are in its vocabulary), and the new features
  (`installments.costs_more`, `.markup_pct`, `.interest_stated`) reach the scorer at its next retrain. New next step
  "pay at once" on the card.

### The photo check: a result the product can't give

* `photo_claims` asks one more question for products whose photos may show their output or result (microscopes,
  telescopes and binoculars, cameras and dashcams, night vision, projectors, magnifiers, flashlights, hair, skin, teeth
  and weight-loss products, cleaners): does a photo show what the product produces rather than the product, and is
  that realistic for this kind of product at its price and stated specs, or a stock or professional image of
  something it can't do? A kids' microscope pictured with a micrograph of single bacteria is the case it was built
  for. The kind comes from words in the title or the product's structured name or category (no extra model call;
  accessories such as "camera bag" or "projector screen" left out).
* New finding and card reason `photo_result_mismatch` ("A photo shows a result this product can't give"), level 3,
  weak (the vision model's judgement; an honest maker's sample shot can look professional too), severity medium, next
  step `check_results` (look for buyers' own photos and results in the reviews). No band rule: the level judge and the
  learned model weigh it.
* Cost bound: at most `photo_claims_max_images` photos per question; from a bigger gallery photo 1 (it often shows a
  result on the product's own screen) and the photos the contact sheet (one call, as for count and size) names as
  showing a result.
  About 1,000 input and 60 output tokens per photo: under €0.0005 per check.

## [0.16.3](https://github.com/kroshtan/unfret_backend/compare/0.16.2...0.16.3) (2026-12-11)

### Production on the app box

* Production (unfret.net, `config/deploy.production.yml`) runs on the app box (89.58.58.13), next to dev, behind the
  same Caddy and kamal-proxy; its database (`unfret-prod-db`) and scorer moved with it.
* Lock: filelock 4.5.0 (pip-audit: the CVE-2026-1443xx batch, fixed in 4.3.0; a dev-tool dependency).
* `make audit` ignores orjson's PYSEC-2026-4403..4406: they name every release up to 3.13.0, the newest, with no fix;
  the app never calls orjson (only langgraph-sdk's remote client and langsmith's tracing import it). Dropped once a
  fixed orjson exists.

### Hidden text out of the AI reads; the level judge names only the card's findings

* **Hidden text** (`UNFRET_STRIP_HIDDEN_TEXT`, off by default and in production, on in dev): the text a page hides
  from people is left out of everything the AI reads (the content read, the page-type classifier, the claim audit and
  the shop's other pages, the variant check, the level judge) and out of the text signals (imprint, VAT number, fees,
  stock claim). A hidden "Impressum" no longer counts as an imprint, and a hidden "note for reviewers" no longer talks
  the content read down. `unfret.hidden_html` finds it from the HTML: the `hidden` attribute, inline `display:none`,
  `visibility:hidden`, `opacity:0` and zero size with `overflow:hidden`, fonts of 2px or less, far off-screen text,
  text in its background's colour, the "hidden" utility classes and the classes and ids the page's own styles hide
  everywhere (not only inside `@media`). What a shopper opens with a click or sees at another screen width (tabs,
  accordions, drawers, pop-ups, carousels, "read more", `hidden md:block`) stays in, and so does text for screen
  readers (`sr-only`, `aria-hidden`). The injection check still reads the hidden text. On the corpus it changes the
  text of 4.5% of the pages.
* **The level judge's vocabulary** (with findings' strength on, `level-judge-v4`: dev): the prompt lists the only
  reason types the answer may name, the answer's schema holds them as an enum, and an answer that names others (or a
  level above 0 with nothing in `used`, or doesn't parse) is asked once more with the list restated. A second such
  answer keeps the band's level.
* **No "unsupported → no concern"** (strength on): a judged level above 0 that rests only on findings that bear out
  no level (weak ones nothing backs) is no answer, and the band's level stands, instead of level 0.
* Production (strength off, `level-judge-v3`, hidden text kept) is unchanged: a replay of 400 corpus pages with
  production's settings gives the same levels, scores, findings and LLM prompts before and after.

### Evaluation tooling: a human gold set, labelled blind

* Pages can be pinned to a gold set (`split_pin` `gold-cal` or `gold-lock`, kept by `make split` even before they have
  a label): a calibration part and a lockbox, for checking an AI labeller against a person.
* `make deep-label-gold` serves them always blind: the page's URL, whether the copy is live or archived, title, price,
  seller, brand, every finding of its recorded check with its evidence, and a 2,000-character excerpt. No page id,
  source, earlier label, score, band, LLM answer or reason for the pick. The keys are the overall level 0-4 and
  correct / wrong per finding; `o` opens the stored copy, `l` the live URL. Decisions are logged as blind, with the
  gold split.
* Gold pages are left out of training and evaluation (`Corpus.usable`), of the labelling, review and test queues, of
  every LLM labeller command, and of the few-shot examples, validation and agreement reports (`evals.llm_label`,
  `evals.levels`).

### Scorer training: no single source list steers the fit, and no "is it Shopify" feature

* `evals.train` weighs each origin dataset at most `--source-cap` pages (default 300, `0` for equal weights): a list
  with more training pages has each page weigh `cap / n`. The fit, the cross-validated choice of regularisation and
  the calibration all use these weights. Before, one scam list held about two thirds of the training pages, and the
  scorer learned that list's way of collecting pages.
* The shop software (`listing.is_shopify`, `evals.train.PLATFORM_FEATURES`) is no longer a scorer feature. It was the
  largest weight of the last retrain and the first feature the source-leakage test found: it told the sources apart,
  not scam from legit. The listing skill still measures it.
* `--drop-features` leaves further columns out for experiments.

### Abuse limits and small fixes: wallet sessions, reports, unreadable links

* A wallet's session no longer stands in for a free deep check's proof of work: anyone can sign in with a new wallet.
  Only an older store client's pass (`ufk_…`) still does, a few an hour. Quick checks and server-side fetches now
  count against the visitor's network as well as the account, so new sessions don't buy more of them.
* "Wrong result?" reports (`POST /v1/labels` and `POST /v1/reports`) are limited per visitor network a day
  (`UNFRET_REPORTS_PER_NETWORK_PER_DAY`, default 30; in memory, salted hashes, nothing stored), so one network can't
  use up the day's anonymous reports or second opinions. Second opinions wait while the free pool is used up for the
  day, like over their daily cap.
* A link that can't be read gives the network its free deep check back, as the 422 ("No check was used.") says.
* A forged token or challenge with a non-ASCII signature is refused instead of answered with a 500.
* The fact cache keeps a fact's expiry to the hour, not the second.

### Detectors that don't know a page's language read "not found" as missing

* On a page in a language a detector's word patterns don't cover (Czech, Danish, Polish, Swedish, Portuguese; for
  some detectors also Spanish and Italian), its "not found" is now reported as missing
  (`<skill>.<feature>.not_applicable`, scored at the training mean) instead of "absent": no imprint, no withdrawal
  right, no protected or irreversible payment method, no low-stock claim, no fees, no long delivery, no return
  wording, no instruction aimed at an AI. Before, every Czech shop read as having no imprint and no protected payment,
  which taught the scorer "Czech means scam". A hit still counts, and the matching absence finding ("No company
  identity found") isn't shown. The languages each feature's patterns know are in `unfret.language.PATTERN_LANGUAGES`;
  the page's language comes from the stop-word count the domain history used (moved to `unfret.language`). A page
  whose language doesn't clearly lead is read as before.

### Evals: AI-only labels where two LLM labellers agree (`llm-agreed`)

* `evals.llm_label agreed --ids FILE --name N --model M1 --model M2` labels a list of pages no person labelled (such
  as a trust-mark list's pages, which carry only a level bound) with two models and the same level prompt, and keeps
  the label only where both give the same legacy label (legit vs junk) and levels at most one apart. A level outside
  the page's bound (a 4 on a "likely to arrive" page) flags the page for a person and labels nothing. Both answers and
  the outcome go to `llm_agreed.jsonl` in the corpus.
* The new label source `llm-agreed` is apart from human labels: the binary scorer trains on it by default (Floris,
  2026-11-30, for legit examples outside the scam-heavy sources), `evals.train --no-llm-agreed` leaves it out, and the
  level classifier treats its level as an unconfirmed proposal (the page keeps its bound).

## [0.16.2](https://github.com/kroshtan/unfret_backend/compare/0.16.1...0.16.2) (2026-11-30)

### Findings' strength behind a setting (off in production)

* `UNFRET_FINDING_STRENGTH` (`settings.finding_strength`, default on) switches the strong and weak findings below.
  Off, everything is as before them: every finding bears out its level (a brand-new web shop alone is level 4 again),
  combining needs no strong finding, the level judge gets its earlier prompt (`level-judge-v3`, no strengths; both
  versions stay in `level_judge.PROMPTS`, `level_judge.prompt_version()` picks one) and gate, and the card marks
  every finding's area. Production sets it off (`config/deploy.production.yml`) until the retrain settles the
  fallback for a level with no supported finding, which moved many scam pages on the corpus to level 1; dev keeps it on.

### Phones get the right way in: Google Play on Android, the link checker on iPhone

* On Android the home page's main button is **Get it on Google Play** (the app's listing,
  `play_store_url`), with "No Google Play? Download the app from Unfret" (`/android#download`, the APK) one line
  below, and in Firefox for Android the Firefox add-on there too. It used to offer "Add to Chrome", which Chrome on
  Android can't install.
* On an iPhone or iPad (an iPad asking for desktop pages as a Mac included) there's no app and no add-on: the link
  checker is the only button, with a line to the extension for a computer.
* Computers are unchanged: Chrome's store for Chrome, Edge, Brave and Opera, Firefox Add-ons for Firefox, the link
  checker first in a narrow window.
* Detected in the browser only (`install-button.js`): User-Agent Client Hints' low-entropy platform and mobile flag
  where the browser has them (so Chrome on Android asking for desktop pages still counts as Android), the
  User-Agent otherwise. Nothing is asked for or sent. Without JavaScript the page lists every way: Chrome, Firefox,
  Google Play and the APK.
* /extension's phone section names the Android app too (Google Play, or the APK). The Play app's own pages
  (`?app=play`) don't have this part at all.

### Corpus tooling: leave a source out of training, or remove it completely

* A corpus can list sources (`origin_dataset`) that training and evaluation leave out, with the reason, in
  `excluded_sources.json`, or name them for one run in `UNFRET_EXCLUDE_SOURCES` (comma-separated).
  `Corpus.usable()` is the records without them; `make train`, `make levels`, `make eval`, `make accuracy`,
  `make golden`, the markets and US-market reports read it. The scorer report names the sources left out.
* `make remove-source ARGS="--dataset D [--list N] [--dry-run]"` removes a source completely: its pages, label
  records, every per-page row in the corpus's JSONL files (queues, decisions, finding labels, features, eval
  outcomes), its pins and its URL lists' folders and reports. Retrain afterwards.
* `make url-list ... collect --pin-test FILE` pins named entries to test besides the seeded sample (recorded as
  `hold_out.pinned`).

### Strong and weak findings: weak signals don't set a severe level alone

* Every finding type has a strength as well as a level (`levels.FINDING_LEVELS`, with the reasons for each choice in
  the table's comments): `strong` when it alone makes its kind of problem likely, `weak` when honest shops and
  sellers often have it too (a brand-new domain, a short registration, missing shop details, a new account without
  ratings). On dev, shops that deliver but with issues (about level 2) got level 4 because their worst finding was
  "Brand-new web shop".
* A weak finding supports its level only next to a strong finding of the same or a higher level, or when the scorer is
  sure the page is bad (`levels.scorer_sure`: calibrated risk at least 0.5 with the level judge's own confidence cut,
  `level_judge_below_confidence`). Otherwise the level comes from the findings that are supported; the weak one is
  still shown as a reason, without being named in the level's explanation or marking its area "!".
* Combining (levels 1, 2 and 3 together count as 4) uses only supported findings and needs a strong one.
* The level judge sees each finding's strength and is told that weak signals alone don't set a level (prompt
  `level-judge-v4`); `levels.supported` holds it to that, and its gate no longer runs it for a weak finding alone.

### Risk levels agree with the findings they name

* The level judge names the findings its level rests on before the level (`used` is required and comes first in its
  answer; prompt `level-judge-v3`). With `used` optional the model left it out and answered a bare number between
  the scorer's "fine" and the findings' level: on dev, brand-new web shops the scorer liked got "May not work as
  described" or "May cost more than it's worth" with no finding behind it, and an empty explanation.
* The judge's level is the one its findings support (`levels.supported`: the worst finding it names, one step up for
  problems that combine or payment you can't get back, one step down for recourse, never from level 4). A lower
  level for a finding it keeps is moved up to that finding's level; a level above 0 that rests on no listed finding
  is no answer, and the band's level (with its reasons) stays.
* The band translation no longer caps "Worth a look" at level 3 below a level-4 finding it names ("Level 3 because:
  brand-new web shop"): the level is the finding's, and the level judge decides whether that finding matters.

### The result card: marks that agree with the level, named reasons, no "Deep checks are free." in the result

* "What we checked" marks an area "!" only for what the risk level counts (`card.concerns_as_counted`, after the
  level judge too). A deep check on production 0.16.1 showed "No concerns found" (the judge, changed from level 1)
  with one card under "What we noticed" ("Two small signs") and two areas marked "!" for those signs: at level 0
  nothing is marked now, and with findings behind the level only their areas are, named as the level names them.
* The level's explanation names what it rests on, in the catalogue's words, worst first, two and how many more:
  "Level 1 because: fake countdown, pushy sales talk and 1 more." A level from the scorer's small signs alone names
  them ("a brand we don't know and little information about the seller"), never "Level 1 because: small signs"; with
  nothing to name there is no explanation (clients show the headline). The `overall` reason's title names the signs
  the same way (was "Two small signs"); without signs it reads "Scored lower than most pages" (was "Nothing
  clear-cut"). A combined level 4 reads "…, unknown brand and fake countdown together".
* No `charge_note` on a shopper's deep check: "Deep checks are free." showed under every result (in the Android app
  right under the level's explanation, as if it were a finding). The link checker no longer guesses a charge line
  from the other fields either (it said "You checked this page recently" for a free check without a note).

### Corpus tooling: dated URL lists, level bounds, pinned splits, hidden text aimed at AI tools

* `make url-list`: import a dated list of shop URLs with one label for all (`evals.sources.url_list`). The first
  snapshot is the base; entries a later snapshot adds are pinned to the test split, never train, and a seeded
  sample of base entries can be held out too. Each entry: the live home page and one product page it links to
  (robots.txt respected, one request at a time per site), else the Internet Archive's newest capture; the outcome
  per entry (live, dead with or without an archive copy, robots, error) is kept with the list in the corpus.
* Corpus records can carry `level_bound` (a source's bound on the level with no label, e.g. 0-3 for a
  buyer-protection scheme's members: never "legit" or level 0; the level classifier trains only the thresholds it
  settles) and `split_pin` (a split `make split` keeps).
* `evals.hidden_text`: deterministic detection of hidden text (hidden attribute, aria-hidden, inline or simple
  `<style>` hiding, screen-reader classes, same colour as the background) that instructs AI tools, in English and
  Dutch; every page the URL-list import stores is scanned.
* `make url-list`: an e-mail address on a list is kept in its snapshot but never fetched (status `not-a-site`); a
  bare domain listed with capitals is fetched in lower case.
* `make thuiswinkel-list`: the Thuiswinkel Waarborg member list as a dated URL list (stored in the corpus only).

## [0.16.1](https://github.com/kroshtan/unfret_backend/compare/0.16.0...0.16.1) (2026-11-30)

- /android offers Unfret 0.2.0 (free checks, no pass).

## [0.16.0](https://github.com/kroshtan/unfret_backend/compare/0.15.0...0.16.0) (2026-11-29)

### Risk levels: findings a "Looks fine" score can't hide, recourse only from offered methods, the level judge on

* A "Looks fine" score no longer forces level 0: a finding seen on the page or elsewhere that points at level 3 or 4
  (a Safety Gate alert, which the scorer weighs at nothing; a VAT number that can't exist; a short registration) sets
  the level, translated as "Worth a look". Things missing from the page and a claim that only contradicts the page
  stay the scorer's to weigh. The level judge sees every reason that fired on every band, and its gate compares them
  with the classifier's own level (no concern at "Looks fine"), so it runs on exactly those pages.
* The level judge is on in dev and production (`UNFRET_LEVEL_JUDGE`): only when the classifier is unsure or the
  findings point two or more levels above it. Its answer must come within `UNFRET_LEVEL_JUDGE_TIMEOUT_S` (30 s);
  a failure or timeout keeps the band's level, which already weighs every finding. Its spend draws from the free
  pool, like the other LLM calls.
* Recourse needs evidence the method is offered: `protected_payment` (which lowers the level) comes from a visible
  payment-methods area (the payment icons), the page's structured data (`paymentAccepted`,
  `acceptedPaymentMethod`) or a payment provider's script, new `PageFacts.payment_offered`. `payment_methods` now
  reads only what the shopper can see: hidden "Visa" or "PayPal" text no longer clears "only payments you can't get
  back". The scorer never reads a bank transfer mentioned on the page as lower risk (a negative weight on
  `payment_methods.irreversible` or `.irreversible_only` is scored as 0; training constrains it the same way).
* A content read that timed out or failed (a degraded assessment): the level is what the other findings point at,
  never "no concern" because the rest is missing, and the level judge never sets a lower one; the result cache keeps
  it for two minutes instead of an hour (the card's line says to check again in a few minutes).

### The link checker takes no pass (November 29, 2026)

* `/check` no longer accepts a pass, pasted or from a QR code's `/check#pass=…` link (cleared from the address bar
  unread), and sends no `Authorization` header: every deep check is the free one, with its proof of work. Gone with
  it: the account bar, "Use a developer pass with bought checks", the "no checks left" panel's top-up and the
  retired-pass handling (`passEnded`, `passEndedHint`, `markFreeGiven`, `keepNewPass`, `forgetNewPass`), and the
  `/v1/pricing` and `/v1/credits` calls they needed.
* A pass or wallet session an older `/check` kept in `localStorage` (`unfret-account`, shared with `/my-checks`) is
  moved once to the developer pages' own key, `unfret-developer-sign-in`, so a pass with bought checks isn't lost.
* `/privacy` says the link checker doesn't use the developer pages' sign-in, and no longer describes the QR code.
* Unchanged: older extensions and apps that send a pass to `/v1/analyze` still get a free check (the legacy pass view).

### Donations in production

* Production's `/donate` sends "Support Unfret" to the same Revolut payment link as dev (`UNFRET_DONATE_URL`).

### Production matches dev's split (the engine's production config)

* `config/deploy.production.yml`: kamal-proxy also answers `engine-production.internal` (the internal API, from the
  `kamal` network only); the payment, x402, OAuth and Solana settings and secrets are gone. The engine's production
  secrets are `PROD_POSTGRES_PASSWORD`, `PROD_SESSION_SECRET`, `PROD_ADMIN_TOKEN`, `PROD_INTERNAL_TOKEN` and
  `LLM_API_KEY`.
* The production gate's sweep on dev is the engine's (shoppers and the closed internal API); the developer service
  sweeps its own paths in its gate.

### The privacy statement matches the product (November 29, 2026)

* `/privacy` puts shoppers first: free quick and deep checks with no pass or sign-in, the proof of work, the free
  budget (deep checks pause when the day's free budget is used up) and what the browser, the extension (0.14.0) and
  the Android app keep. Passes, wallets, card and crypto payments, VAT records, MCP sign-in tokens, the paid-answer
  cache and what the developer pages keep in the browser move to one section, "For developers (API and MCP)". The
  hand-off of a pass to the extension, the extension's sign-in and the link checker's pass sign-in are no longer
  described as shopper features. US spelling.

### Dev's engine holds no payment secrets (the split, step 10)

* `config/deploy.dev.yml`, `.kamal/secrets.dev` and the dev deploy pass the engine only the LLM key, the database,
  the session secret, the admin token and the internal token; the hot wallets, cold addresses, Polar, the card
  webhook, Base and CDP are unfret_b2b's. Production's files are unchanged until production runs the split.

### The B2B tables move into their schema (the split, step 8; migration 51)

* Passes, wallets, sales, VAT quotes, the x402 audit and OAuth tables move into schema `b2b`, owned by
  `unfret_b2b_access`; the engine reads only `b2b.legacy_pass_hashes`. Usage events no longer look passes up
  (`returning` is the B2B service's to record).

### Upgrading

* **`/v1/analyze` no longer charges bought checks; use `/v1/check`.** A pass sent to `/v1/analyze` gets a free check
  under the normal free limits (proof of work, the per-network limit, the free pool). Bought checks stay usable on
  `POST /v1/check`, now served by the B2B service at the same URL.

### The B2B code leaves the engine (the split, step 7; migration 50)

* **Removed** (now in the private B2B service, `unfret_b2b`, behind the same URLs): x402 (`unfret.x402`), passes,
  wallets, top-ups, VAT and card payments (`unfret.credits`), OAuth and the remote MCP server (`unfret.oauth`,
  `unfret.mcp_remote`), the price book (`unfret.prices`), the routes `/v1/check`, `/v1/keys*`, `/v1/credits*`,
  `/v1/pricing/topup`, `/v1/auth/*`, `/v1/webhooks/*`, `/oauth/*`, `/mcp`, `/llms.txt`, `/.well-known/x402` and the
  OAuth documents, the developer and payer pages (`/developers*`, `/checkout`, `/connect`, `/pass`, `/key`,
  `/my-checks`, `/welcome`, the OAuth pages), the admin routes for x402 alerts, grants, sales and retiring passes, their
  settings, their lifespan work (sweeps, audits, the credit scanner, Polar) and the dependencies `solders`,
  `eth-account` and `mcp`. The engine holds no payment secrets.
* **`/v1/analyze` charges nothing.** A deep check is always a shopper's free one (a proof of work, or an older store
  client's pass or wallet session in its place, a few an hour); a quick check sent with an account still gets its
  report token. Bought checks are for `/v1/check` (the B2B service, through `/internal/v1/check`).
* **Older clients' passes** are recognised through the SELECT-only view `b2b.legacy_pass_hashes` (migration 50: a
  pass's id and the SHA-256 of its key, nothing else; `unfret.legacy_passes`), wallet sessions by the shared session
  secret (`unfret.auth`).
* **`/v1/pricing`** on the engine is the free tier (`free`, `reports`); `/v1/schema/page-facts` stays.
* **Readiness** drops the x402, credits and fiat fields and says `internal_api` (on or off).
* **The engine's dev sweep** (`make e2e`) covers what shoppers' clients use; passes, x402, top-ups and OAuth move to
  the B2B service's own sweep.

### The payment workers can be off (the split)

* `UNFRET_PAYMENT_WORKERS_ENABLED` (default on): off, the engine runs no x402 sweeps or outflow audits (Solana and
  Base) and no credit scanner, so only the B2B service does while both hold the same hot wallets. Payments settled
  in a request still work.

### The B2B service's schema and role (the split, step 4; migration 49)

* Schema `b2b` and group role `unfret_b2b_access` (NOLOGIN): read/write on the B2B tables (still in public),
  add-only on usage events and counters, nothing else. The login role `unfret_b2b` is made by hand per environment
  (README, "The B2B service's database role").

### The engine's internal API for the B2B service (the split, step 2)

* **`/internal/v1/*`** (`unfret.routes.internal`), for the B2B service that will own keys, top-ups, x402 and OAuth:
  `POST /internal/v1/check` (a verdict plus `meter`: the LLM cost in micro-euros and its `source`, `analysis` or
  `store`; `funding` `paid` never touches the free pool, `dev_free` draws from it and gets 429 `FREE_CHECKS_PAUSED`
  while it is paused; `recall_only` for the fast path before a payment settles), `POST /internal/v1/pages/fetch`
  and `GET /internal/v1/free`. Paid checks skip the PoW and the per-network limit.
* **Auth:** `UNFRET_INTERNAL_TOKEN` (bearer); 404 while it is empty, for a wrong token, and for any request that came
  through the edge (`CF-Connecting-IP` or `X-Edge-Peer`). Not in the public OpenAPI document; pinned in
  `tests/snapshots/internal-openapi.json`.
* **A semaphore** (`UNFRET_INTERNAL_MAX_CONCURRENT_CHECKS`, 4; `UNFRET_INTERNAL_CHECK_WAIT_S`, 10) keeps internal
  checks from crowding out the shoppers': past the wait, 503 `ENGINE_BUSY` with `Retry-After`.
* `spend.metered()`: a per-task meter of LLM cost, on top of the free/paid counting.
* Dev: kamal-proxy also answers `engine-dev.internal` (the `kamal` network only; Caddy has no site for it), and
  the deploy passes `DEV_INTERNAL_TOKEN`.

### Shared modules out of the payment code (the engine and B2B split, step 1)

* `unfret.verdict` (was `unfret.x402.verdict`), `unfret.pow` (the proof of work, was in `unfret.credits.keys`) and
  `unfret.edge` (whether a request came through Cloudflare, and its country; the ranges table moves to
  `src/unfret/cloudflare_ips.json`). No behavior changes; the OpenAPI schema `unfret__x402__verdict__Verdict` is
  renamed `unfret__verdict__Verdict`.

### /support counts the pool from the settings

* The pool's figures on /support (what the top-ups fill it to, what a day may use) come from the free pool settings
  and `public_cost_per_check_eur`, rounded down as /live counts them, instead of being typed in: about 1,800 and
  180 at €0.05 a check, about 3,000 and 300 at €0.03.

### The level judge runs only when the classifier is unsure

* **Fix:** with `UNFRET_LEVEL_JUDGE=true` the judge never ran. It waited for every registered skill, but a deep
  check runs only its page class's (product, peer-to-peer or service); it now runs on any complete deep check of the
  class, never on a quick check.
* **Judge only when unsure** (`unfret.level_judge.gate`): the classifier decides the clear cases. The judge runs when
  the scorer's confidence is below `UNFRET_LEVEL_JUDGE_BELOW_CONFIDENCE` (0.5) or there is no scorer (ads, service
  providers), or when a finding that fired points at a level `UNFRET_LEVEL_JUDGE_DISAGREEMENT_LEVELS` (2) or more
  above the classifier's (notes and modifiers don't count). `UNFRET_LEVEL_JUDGE` stays the master switch, off.
* **The card says it:** a judged check's `risk` has `judged` (`unsure` or `disagrees`) and `changed_from` (the
  classifier's level, when the judge set another); `because` lists the reasons the judge used, as before. The
  judge's calls are metered like the claim audit's, so a free check's judge draws from the free pool.

### The free pool's formula: a top-up to €90, a tenth a day

* **One pot.** At each 00:00 UTC rollover the developer tops the free pool up by `max(0, min(€3, €90 − pot))`, so the
  top-up stops by itself while donations hold the pot at €90 or more. A day may spend `max(€9, funds ÷ 10)`, never
  more than the funds (the pot at the day's start plus the day's donations): a donation raises today's limit at once
  (pot €90 + €50: €14 today). The base part's 30-day cap is gone. New settings `UNFRET_FREE_POOL_TARGET_DAYS` (30)
  and `UNFRET_FREE_POOL_LIMIT_DIVISOR` (10); `UNFRET_FREE_POOL_BASE_CAP_DAYS` is gone.
* **Migration 48:** `free_pool.micro_eur` (the pot) and `day_funds_micro_eur`; the top-ups get their own ledger,
  `free_pool_topups` (day, amount), apart from the donations, which /live keeps counting alone. The admin summary
  shows `topped_up_eur` and `topped_up_today_eur` instead of `base_eur`.
* /support says how the pool works, in checks.

### "Only 3 left" across visits

* **A new check, `scarcity`** (shop pages, deep checks): the page's "only N left" count (`page_facts.stock_left`, read
  from the whole page, the cart form included) is compared with the same product page's counts on earlier days. The
  same count on 3+ days over 7+ days is `scarcity_static` ("Stock count never changes"); a count that went back up
  twice or more is `scarcity_resets` ("Stock count keeps going back up"). Level 1 findings: they feed the level model,
  no band rule. Quick checks record the count after their answer.
* **Migration 47**, `scarcity_claims`: a hash of the shop's domain and the product, the day and the count, with
  provenance and a source count (supplied pages count once corroborated). No URL, caller, pass or IP address; 90 days.
  Off with `UNFRET_SCARCITY_OBSERVATIONS=false`.

### "Was" price against the page's own price history

* **Two new findings (level 1, manipulation), from Unfret's price history:** `was_price_unseen` (the "was" price shown
  today was the price on none, or barely any, of the days the page was seen over a month or more) and
  `discount_always_on` (a "was" price above the price on nearly every day seen over 45 days or more). Each says what
  it saw ("We saw this page on 10 days over 7 weeks, priced $39.99: it sold for its 'was' price of $79.99 on none of
  them."). A short history gives no finding: at least `UNFRET_WAS_PRICE_MIN_DAYS` (5) distinct days, over
  `UNFRET_PRICE_HISTORY_MIN_DAYS` (30) or `UNFRET_DISCOUNT_ALWAYS_ON_DAYS` (45). Both are in
  `GET /v1/catalogue/findings`, so "Wrong result?" can mark them wrong or missing. New features
  `pricing.was_price_unseen`, `pricing.discount_always_on`, `pricing.was_charged_share`, `pricing.discount_share`.
* **A web shop's product page without a public product ID now has a price history**, keyed by the SHA-256 of its
  domain and path (plus `?variant=`), as the image index keys a listing: same row as before (day, price, currency,
  "was" price, provenance), no address, caller or time. Only product pages. No migration.

### The LLM labeller proposes risk levels

* **`evals.llm_label` prompt v4 (the default)** answers with the page's overall risk level (0-4, higher is worse;
  lower levels can combine upward, protection moves it), a short "because" list and a verdict per finding. Each
  finding shows what it is evidence for (`FINDING_LEVELS`); older prompts read the same text as before, so their
  recorded answers still replay. Examples: the earliest non-blind level label per level, finding verdicts only until
  there are any.
* **Level answers go to the level label store**: `level` and `level_source` `llm:<model>:<prompt>` in `labels.jsonl`
  (the legacy label follows from the level), `level` and `because` in `llm_labels.jsonl`; human labels are never
  overwritten. `label --relevel` gives the older prompts' LLM labels a level.
* **`make deep-label` serves each level proposal until a person confirms it**: the screen shows the proposed level,
  the "because" list and the LLM's finding verdicts; Enter accepts the level, then each finding's verdict, any other
  key corrects it. Blind pages show none of it. Decisions log `proposed_level`.
* **`validate`** compares levels with Floris's level labels (exact, within one) and with his older labels' range,
  plus "any concern".

### A second LLM opinion decides what gets reviewed

* **`evals.llm_label second-opinion --model M2`** labels every page with a v4 level proposal again with a second
  model and the same prompt, into `llm_second_opinions.jsonl` (model and prompt recorded). It never touches the first
  proposal, `labels.jsonl` or a human label, so neither model's answer is a training label until a person confirms
  it. Same ledger and `--budget-eur` cap; resumable (pages with a second opinion from that model are skipped); least
  sure first proposals go first.
* **The review queue is by disagreement once second opinions exist** (`review-queue --by auto`): pages where the two
  models give different levels, the biggest level gap first, then the most finding verdicts they disagree on, plus a
  seeded random 5% blind audit of the pages where they agree. Pages without a second opinion yet fall back to the
  confidence rule. `--by confidence` keeps the old queue. The command prints agree, disagree by level gap and audit.
* **`make deep-label` shows both models' levels and "because" lists** (and the second model's finding verdicts);
  Enter still accepts the first proposal, blind pages show neither. Decisions log `second_level`.
* **`validate`** with two models (or none: the stored answers, no calls) reports each model's agreement with
  Floris's labels, also split into the pages the two models agree and disagree on.

### "Wrong result?" on /check, shorter on a phone

* **"Which findings are wrong?"** groups the findings by level, worst first, under the level's words, and shows only
  those on the result card; the rest fold under "Show all N" (ticked boxes stay ticked). "Something Unfret missed?" is
  grouped the same way. What a report sends is unchanged.

### The public count of free checks

* `free.deep_checks_left_today` and `/live` are the euros left today ÷ `UNFRET_PUBLIC_COST_PER_CHECK_EUR` (€0.03): €3 shows 100.
  It was the measured average (or the €0.005 estimate), which showed 600. `UNFRET_LIVE_CHECK_COST_EUR` is folded into it.

### Live stats

* **`/live` and `/live?stream=1`** (1920×1080, dark, no navigation, for a 24/7 stream), fed by **`GET /v1/stats/live`**
  (cached a minute): checks run today, this month and all time, free checks left today, funding this month, the
  database's size, verified reports and the top ten nicknames. Counts only, an allow-list of fields; counts under 5
  say "fewer than 5". No cookies, no third-party requests, inline CSS and JS allowed by hash.
* **Checks that answered are counted a UTC day and tier** in `usage_counters`, kept for good (migration 46 fills them
  from the usage events).
* **`/live` redesigned** in the site's look (logo, Figtree from `/static/fonts`, the site's colours, light and dark):
  donations in → free checks out, side by side, with a "Support Unfret" button at the top and by the donations;
  numbers count up (not with reduced motion); a ring for free checks left of today's amount; a bar towards the €90
  goal, "No donations yet this month" when there are none; checks a day for 30 days; icons for the database; ranked
  leaderboard rows. Stream mode adds a QR code to `/support` (drawn here as inline SVG with `segno`).
  `?app=play`: no support button, nothing about donations, a QR code to the home page, noindex.
* **`GET /v1/stats/live` adds** `checks.daily` (30 days; a day under 5 says only "fewer than 5"),
  `free_checks_given` (free deep checks today and this month), `free_checks_today` (today's whole free amount, in
  checks). `funding.raised_eur` and `funding.free_checks` stay hidden (`null`) until this month has 5 donations, so no
  single gift can be read; `funding.supporters` is every donation so far.
* **Leaderboard nicknames**: an offensive one is refused; a new one waits for the operator's review before `/live`
  shows it (`make nicknames`); rejected ones leave the apps' leaderboard too (migration 46).

### The Android page: Google Play first, the beta below, Unfret Dev on dev

* **/android leads with "Get it on Google Play"** (the stable app). The signed APK follows as "Beta: for testers and
  phones without Google Play" (for a stable APK: "The APK: …"): the same app and key, so it installs over the Play
  version and Play takes over again once its version is newer. The copy no longer mentions passes.
* **Unfret Dev on dev only** (`UNFRET_ANDROID_DEV_BUILDS`, on in `config/deploy.dev.yml`, off by default):
  `unfret.android_dev` reads the app repository's rolling `dev` pre-release (`dev.json`, cached 5 minutes) and shows
  its APK with version, CI run, commit, SHA-256 and the dev key's certificate. A build that isn't
  `net.unfret.android.dev` or is signed with any key but the dev key's (`DEV_CERT_SHA256`), the release key's
  included, is not shown. Production never fetches or shows it (tested).

### Several donations at once

* `make free-pool ARGS="add 25 10 5"` and `POST /v1/admin/free-pool/donations` `{"amounts_eur": [...]}` add several
  donations in one go, one ledger entry each (`free_pool_donations`: amount, day, note), so the entries count the
  donations (`spend.donation_count`). A donation is spendable at once, within the day's limit (three times the base).

### Top-ups by amount

* The packs are gone: a pass is topped up by any amount from 10 (dollars or euros) **before VAT**; checks =
  floor(amount ÷ $0.10, or €0.10 in the euro area), +10% checks from 50 and +15% from 100 (`UNFRET_TOPUP_MIN_AMOUNT`,
  `UNFRET_TOPUP_BONUS`). VAT is added at checkout (Polar for cards, the quote for crypto); fees are absorbed. A check
  is $0.10 (`UNFRET_PRICE_PER_CHECK_USD`, was $0.20): x402 deep follows, quick stays $0.01, and existing balances
  (micro-dollars) count twice as many checks.
* `GET /v1/pricing` → `topup` (least amount, price per check, bonus tiers, examples); new `GET /v1/pricing/topup`
  (what an amount buys, with the VAT for a country and a ready label: "€100.00 → 1,150 checks (incl. 150 bonus) ·
  €121.00 incl. 21% VAT (NL)"). `packs` and `suggested_packs` are empty lists.
* Purchases take `amount`; older clients' `checks` is priced as checks × price. `400 AMOUNT_TOO_SMALL` /
  `AMOUNT_REQUIRED`. `/checkout` has an amount field showing both prices.
* Polar: one top-up product with custom USD and EUR prices, tax exclusive (`UNFRET_POLAR_TOPUP_PRODUCT`, replacing
  `UNFRET_POLAR_PRODUCTS`; repo secrets `DEV_POLAR_TOPUP_PRODUCT` / `PROD_POLAR_TOPUP_PRODUCT`). The card price
  settings (`UNFRET_PACKS`, `UNFRET_CARD_PRICES_*`, `UNFRET_CARD_FEE_*`, `UNFRET_CARD_PRICE_STEP_USD`) are gone.

### The free pool

* All free LLM spend (shoppers' free deep checks, developer passes' free checks, background work) draws from one free
  pool: each UTC day adds its base (`UNFRET_FREE_POOL_DAILY_BASE_EUR`, €3), the base part capped at 30 days' worth;
  donations go in by hand on top (`make free-pool`, `POST /v1/admin/free-pool/donations`, a ledger of amount, day and
  note). A day spends at most three times the base. Empty pool or the day's limit spent: free deep checks pause until
  00:00 UTC (`FREE_CHECKS_PAUSED`, `scope: "day"`). LLM calls for bought checks and x402 are metered apart and never
  pause. `/v1/pricing` → `free.deep_checks_left_today` shows the pool as checks. Migration 45 (`free_pool`,
  `llm_spend_days`, `free_pool_donations`; the monthly `llm_spend` and its settings are gone).

### Free checks for shoppers

* **Quick and deep checks are free, with no pass and no identity** (the extension, the Android app, `/check`). A free
  deep check needs a proof of work (`GET /v1/analyze/challenge`, then `proof_of_work` with the check; 428
  `PROOF_OF_WORK_REQUIRED` without one), is limited per network an hour in memory, and carries no `report_token`. A
  pass is used only when it has bought checks. The client contract is in `docs/api-contract-v1.md` ("Free checks for
  shoppers").
* **A monthly LLM spend ceiling** (`UNFRET_LLM_SPEND_CEILING_EUR`, €100): every chat model call is priced from its
  token counts and added up per month (`llm_spend`, migration 43). At the ceiling free deep checks answer 429
  `FREE_CHECKS_PAUSED` (`reason: "spend_ceiling"`, `message_key: "free_checks_run_on_donations"`, `donate_url`)
  until the 1st of next month; quick checks, bought checks and x402 go on.
* **Developer passes** keep 20 free deep checks on `/v1/check`, paused at the ceiling too; the MCP OAuth sign-in
  makes a developer pass. Shoppers' passes lose their free checks (migration 43); the shoppers' daily budget is gone.
* **Support Unfret**: `/support` and `/donate` (a redirect to `UNFRET_DONATE_URL`, counted as a number a month). A
  donation buys nothing. The home page, `/why`, `/money`, the terms and the privacy statement say so.

### Removed

* **Affiliates, bonus codes, gift codes and report rewards.** The affiliate program (`/affiliates`, its stats page,
  `make affiliates` / `make bonus-codes`), bonus codes at checkout, the gift codes that came with a pack (and
  `POST /v1/invites/redeem`), and the checks a "Wrong result?" report earned once labelled. Reports still feed the
  corpus; they just pay nothing. Migration 40 drops the tables and columns (affiliate earnings and payouts stay if
  any were ever written). `docs/api-contract-v1.md` lists every field that went.

### One "Wrong result?" flow

* **A report's comment** (`comment` on `POST /v1/labels`, 500 characters, scrubbed like page text; migration 44),
  shown to the reviewer (`make reports`). **Every finding behind the level has a source** (`risk.because[].source`,
  as on the card's reasons).
* **`GET /v1/catalogue/findings`**: the finding types a shopper can mark as missing, each with a short title and its
  default level (public, cached a day), so the apps stop hard-coding them.
* **Reports and labels are one flow** (`POST /v1/labels`): the level the shopper thinks is right (0-4) and which
  findings are wrong (`wrong`, `disagree` accepted) or missing (`missing`), with the result's `label_token` and the
  analysed request. A report always keeps the page it is about, scrubbed as reports were (a URL-only check's page is
  fetched again), in the review queue (`make reports`, now with level keys 0-4 and what the reports on the page said),
  and never who sent it: reports no longer keep an account, the per-account monthly limit and its keyed hashes are
  gone, and the queue keeps the day only. No consent tick: the report is the act. `POST /v1/reports` stays as a
  compatible alias for the extension and app versions in the stores (`reason` real_brand = level 0, scam = 4; one
  report per result; `reports_used` is always 0). Migration 42 moves open reports (each confirmation an anonymous
  label) and the earlier labels into the one store (`report_labels`, `report_answers`, `report_tokens_used`; drops
  `report_votes`, `report_quota` and `reports.account`; `labelled_pages.level`). A reviewer's level settles the page's
  reports and gives contributors their points. Retiring passes no longer touches reports.
* **Labels from the product** (now part of the flow above): the result's `label_token` (every analysis result; no
  sign-in). Optional
  **contributor key** made on the device (sent only with labels, never with checks; kept as a keyed hash):
  reputation per key, probation for new keys, a daily limit; anonymous labels weigh little, count only where another
  agrees and are single-use per result. A page's answer settles (hourly housekeeping) only with enough weight, a
  two-thirds majority, two labels and one trusted contributor; a burst that lowers the level is held for a person.
  No IP address, time or page address is kept; the contributor link goes once the page settles or after 30 days.
  Migration 39 (`contributors`, `crowd_labels`, `crowd_tokens_used`, `crowd_answers`).
* **`POST /v1/contributors`** (profile: optional handle, opt-in public), **`POST /v1/contributors/forget`**,
  **`GET /v1/contributors/leaderboard`** (opted-in, past probation, by agreed labels), and `GET /v1/admin/crowd`
  (settled answers vs the level shown, findings people disagree with). The privacy page says what is kept.

### Risk levels

* **One overall risk level per result** (`verdict.risk`, and `risk` on `POST /v1/check`), higher is worse: 0 no
  concerns found, 1 pressure and tricks, 2 may cost more than it's worth, 3 may not work as described, 4 may not
  arrive or may not be safe (renumbered before any client read it: it was 1 for the most serious; stored labels and
  week-old label tokens are converted, migration 41); with the findings behind it (`because`, ordered by level), the combining step when smaller problems add up
  (`combined`) and the protection step when the payment raised or lowered it (`modifier`), in one line
  (`explanation`). Each card reason carries the level it is evidence for (`level`, the table in `unfret.levels`), and
  the card orders reasons by level. The three reasons shown are the strongest evidence (something seen before
  something missing, then severity), ordered by level, so a missing policy never pushes a proven trick off the card. Until a level model sets it, the level is the scorer's band translated
  (`source: "band"`). `verdict.band` stays, deprecated, until the clients read the level.
* **The level judge** (`unfret.level_judge`, off: `UNFRET_LEVEL_JUDGE=false`): the claim audit's model (GLM-5.3)
  sets a deep check's level from the page, every finding with its level, the scorer's risk and a few labelled
  examples (`UNFRET_LEVEL_JUDGE_EXAMPLES_PATH`, a private file). It answers in parts (the level, the reasons it used,
  which ones combined, the protection step); the card's texts are built from those, never the model's words. Any
  failure keeps the band's level. To be compared with a level classifier on level labels before it is turned on.
* **Level labels** (`make deep-label`): from the next batch on, a page is labelled with its OVERALL level (keys 0-4,
  higher is worse; n is 0), and each new finding correct / wrong as before. `labels.jsonl` gains `level` and
  `level_source` (only on records that have one); the legacy label follows from the level (0 legit, 4 scam, 1-3
  junk) so the current scorer keeps training. `label_decisions.jsonl` logs `level` and `level_before`.
* **`make levels`** (`evals.levels`): the ordinal level classifier, four calibrated thresholds trained on what each
  label settles (old labels only bound the level), refusing to train before 150 level labels; and the level judge
  against the level labels (exact, within one, any concern), pinning judge-scorer disagreements to the label queue.

### Usage statistics

* **Anonymous usage events** (`usage_events`, migration 37): passes made (by source), quick and deep checks (route,
  tier, how paid, outcome, a pass more than a day old), payments (card, Solana, Base), MCP tool calls and the OAuth
  sign-in steps, each with its real time and only coarse enums: no pass, key, address, wallet, user agent, OAuth
  client or checked page. Written in the background, never slowing or failing a request; deleted after 400 days;
  off with `UNFRET_USAGE_EVENTS_ENABLED=false`. `POST /v1/keys` takes an optional `source` hint (counted, never kept
  with the pass). The privacy page and README say exactly what is stored ("Usage statistics").
* **Read-only stats views** (`stats` schema: aggregates with no row per pass, plus the events and uptime probes) and
  the NOLOGIN roles `unfret_stats_read` (SELECT on them only) and `unfret_probe_write` (INSERT on `uptime_probes`
  only), for dashboards and an uptime probe running outside the app.

### Developer docs

* **Three ways to integrate, on every developer page.** `/developers` opens with the MCP server, the API with a pass
  and x402 pay-per-call, one working example each, then the details; `/llms.txt` opens with the same three (the
  developer pass's three calls spelled out, `/v1/credits` and `/v1/pricing`), so an agent reading raw docs gets to a
  paid or pass-based check without guessing. Base is shown only while `/v1/check` takes it (no more "coming next"),
  and the OAuth sign-in for `/mcp` only while it is on. Fixed: a paused developer pass answers 402
  `INSUFFICIENT_CREDITS` (the page said 429), the OpenAPI description sent passes to `/v1/analyze` instead of
  `/v1/check`, and the README's card prices ($6.50 / €6.50 and $21 / €21, tax included). `/.well-known/x402` points
  at the MCP server and the docs; `POST /v1/check` documents its 422, 429, 503 and 504 answers.

* **Copy-paste x402 examples** in `examples/python` and `examples/typescript`: a check with a pass, and a check paid
  per call over x402 on Solana (USDC or wSOL) and on Base (USDC, EIP-3009), with the official x402 SDKs. Linked from
  `/developers`, `/llms.txt` and the README; CI type-checks them.

### MCP server

* **`/developers/claude`: Unfret in Claude**, the connector's documentation for Claude's directory: adding it,
  signing in without an account, the four tools, what a check costs, example prompts, reading a result,
  troubleshooting, disconnecting and support (hello@unfret.net, security reports too). Only while OAuth sign-in to
  `/mcp` is on; `/developers` links to it
* **An end-to-end test of the MCP sign-in, as Claude's connector does it** (`make e2e-oauth`, marker `e2e_oauth`,
  with `UNFRET_E2E_OAUTH_URL` pointing at dev): lazy sign-in, the 401 that shows Claude's Connect card, discovery,
  claude.ai's and Claude Code's real client metadata documents and DCR, both ways through the sign-in page, the code
  exchange, refresh rotation, revocation and the error shapes. Free checks only; it makes one pass on dev a run.
* **A retried token refresh no longer signs you out.** When Claude refreshes twice at once, or retries a refresh
  whose response was lost, the rotated-away refresh token presented again within a minute gets the same tokens the
  first refresh gave (they are derived from that token and a random nonce kept for the minute only), where it was
  refused with `invalid_grant`. Presented after the minute, or an older rotated-away token at any time, it still
  revokes the whole grant: every rotated-away token's hash is now kept with its grant
* **unfret-mcp 0.3.0 pays USDC on Base** next to Solana (`UNFRET_MCP_BASE_KEY`; Base mainnet unless
  `UNFRET_MCP_BASE_NETWORK=base-sepolia`; `UNFRET_MCP_PREFER` picks the network with both wallets). Not published yet
  ([mcp/CHANGELOG.md](mcp/CHANGELOG.md))

### CI/CD

* **CI and CD are separate workflows.** `ci.yaml` only tests (pull requests, by hand); a merge to `main` no longer
  runs the whole suite again before dev deploys. `deploy-dev.yaml` deploys every push to `main` through the new
  reusable `cd.yaml`, after a tree guard: a merge whose tree is the pull request head CI passed deploys straight away,
  anything else (a pull request merged onto a `main` that had moved) is checked first. `deploy-production.yaml` keeps
  its gates and tag and deploys through the same `cd.yaml`. The production and publish gates read *Deploy dev*'s
  `Kamal deploy` status (older commits: `CI / check (push)`). Repo secrets are unchanged (README, "Pull requests and CI")

### MCP

* **The remote MCP server's tools are ready for Claude's connector directory.** Each tool now has a one-sentence
  description of what it does and returns (instead of its docstring), and all five annotations (`check_store_deep`
  stays not read-only and not idempotent: it uses one of the pass's paid checks, so a client asks first). The tools
  can only call `POST /v1/check`, `GET /v1/credits` and `GET /v1/pricing`, with the caller's pass and no other
  header, so no payment route (x402, wallets, card checkout) is reachable from `/mcp`; tests check the annotations, the
  descriptions and that no tool can pay.

* **Sign in to the remote MCP server with OAuth, for Claude's connector directory.** With
  `UNFRET_MCP_OAUTH_ENABLED` (on in dev; off in production until the release flips it in
  `config/deploy.production.yml`) Unfret is its own OAuth 2.1
  authorization server for `/mcp`: discovery documents (RFC 9728, RFC 8414), public clients by Client ID Metadata
  Document or dynamic registration, codes only to Claude's callbacks and loopback addresses, PKCE S256, the `iss`
  response parameter, one-hour access tokens and rotating refresh tokens, and revocation. The sign-in page
  (`/oauth/authorize`) lets the person paste a pass or make a new free pass (the same proof of work, limits and free
  checks as a new extension pass). A token stands for that pass at `/mcp` only, and ends when the pass is replaced
  from its backup code or retired. Only hashes of codes and tokens are stored, tied to the pass; nothing about the
  person (privacy page updated). `Bearer ufk_…` keeps working at `/mcp`, and a 401 there now says where to sign in
  (`resource_metadata`). Signing in is lazy: without it a client can connect, list the tools and call `get_pricing`,
  and only a check (or `get_checks_left`) asks for sign-in. The page is one Continue button (the pass is made in the
  background), with pasting a pass as the second option. Migration 36 adds `oauth_clients`, `oauth_codes` and `oauth_grants`.

### Fixes

* **`/v1/pricing` no longer says the card provider adds tax.** `vat.applies_to` now follows the card tax settings:
  with card prices including tax in both currencies (the default since 0.15.0) it reads "all purchases: card prices
  include sales tax/VAT (collected by the payment provider); crypto prices include VAT"; the old wording stays only
  while card prices are before tax. Stale "before tax" notes in the price code's docs and comments are fixed too
  (docs/api-contract-v1.md).
* **The domain history names Common Crawl's failure first.** With both archives failing, the error now reads
  "Common Crawl failed: HTTP 504 … The Internet Archive failed too: …" instead of only the Internet Archive's pace,
  which hid Common Crawl's real cause (its status or timeout). When the Internet Archive steps in, Common Crawl's
  failure is logged (`domain_history.common_crawl_failed`, never the address). The fallback is unchanged.

## [0.15.0](https://github.com/kroshtan/unfret_backend/compare/0.14.0...0.15.0) (2026-11-21)

### Prices

* **Card prices include tax: $6.50 / €6.50 and $21.00 / €21.00.** 25 and 100 checks by card now cost $6.50 and
  $21.00 in dollars and €6.50 and €21.00 in the euro area, tax included in both currencies (Polar sets tax behaviour
  for the whole account, now inclusive). New settings `UNFRET_CARD_PRICES_USD_TAX_INCLUSIVE` (on by default) and
  `UNFRET_POLAR_ORG_TAX_INCLUSIVE` (on by default: a Polar price with no tax behaviour of its own counts as inclusive);
  `UNFRET_CARD_PRICES_USD` and `UNFRET_CARD_PRICES_EUR` default to `25=6.50,100=21.00`. `/v1/pricing` reports
  `card_tax_inclusive: {"usd": true, "eur": true}`, and a dollar order is credited when its amount with tax is the
  pack's price. The crypto prices ($5 / $20, VAT included) are unchanged and still below card. This replaces the
  €6.00 / €20.00 and $6.00 / $20.00 (before tax) described below.

* **Crypto prices include VAT: $5 and $20 for everyone.** An EU buyer paying with SOL or USDC now pays the pack's
  crypto price as shown, VAT included, instead of the price plus VAT ($6.05 / $24.20 at the Dutch 21%), and is
  credited all of it (25 or 100 checks, as before). The VAT is worked out of the price at the buyer's rate
  (`net = price / (1 + rate)`, as manual transfers already were) and recorded in the sales records as before; affiliate
  commission still counts from the net. With the euro card prices VAT-inclusive too, crypto is again never dearer
  than card (€20 by card against $20 with crypto, while a euro is worth at least a dollar), and "never more than by
  card" on `/checkout` is true again. `/checkout` shows "$5.00, including 21% VAT ($0.87)"; the packs' labels, `/money`,
  the home page and the developer pages say "VAT included". A quote made before the change still credits what was
  paid (#300).

* **Euro card prices include VAT: €6.00 and €20.00.** Buyers in the euro area now pay exactly the price shown for 25
  and 100 checks, the same in every euro country, instead of €5.50 / €17.50 plus their country's VAT (€6.66 / €21.18
  in the Netherlands). The packs and their credits are unchanged (25 and 100 checks), and so are the dollar prices
  ($6 / $20, before sales tax/VAT, as US buyers expect) and the crypto prices. New setting
  `UNFRET_CARD_PRICES_EUR_TAX_INCLUSIVE` (on by default); `UNFRET_CARD_PRICES_EUR` now defaults to `25=6.00,100=20.00`.
  `/v1/pricing` says which card prices include tax (`card_tax_inclusive`), and the home page, `/nl`, `/checkout`,
  `/money` and the developer pages show the euro prices as they are, without adding VAT. A tax-inclusive euro order is
  credited when its amount with VAT is the pack's price; refunds and affiliate commission still count from Polar's
  amount before VAT. Each Polar product's EUR price must be €6.00 / €20.00 with the tax behaviour *inclusive*: until
  it is, euro checkouts are refused before anyone pays (and fall back to the dollar checkout) (#298).

### Evaluation

* **A labelling set for the deep check's new findings.** `make deep-candidates` collects unlabelled product pages
  where padded counts and inflated specs are common (marketplace listings in categories such as marker sets, tool
  kits, power banks, chargers, LED lights, storage and cosmetics sets; shops on the warning and 2023 scam lists that
  are live today; established shops and well-known sellers as the counterweight), live, only where `robots.txt`
  lets Unfret in, one request at a time per site; which shops is the private corpus's own seed file.
  `make deep-check` runs the deep check on them with the scorer the service runs, records the LLM answers in the
  corpus's cache and stops before a budget (`--budget-eur`, 25 by default) would be passed; `make deep-queue` orders
  them for labelling (a new finding fired and the scorer is unsure, then a new finding against a sure answer, then
  a random slice); `make deep-label BATCH=50` labels a batch, one key per page and one per new finding (correct,
  wrong, unsure), the finding labels kept apart so each check's precision can be tuned on its own. One page in five
  is labelled blind (the scorer's answer hidden), and every decision is logged with whether it was, to measure
  anchoring. `make new-findings` runs the claim audit and the photo check on every product page already in the
  corpus (an archived page's photos from the archive, as of its capture), recorded, as training features for
  `evals.train --extra-features`; the queue then also holds the `legit` pages on which a new check fired, to be
  relabelled by hand, and ranks every unlabelled page, none left out (#283).

### Page facts

* **Variant options on any platform** (`facts/variants.py`, new `PageFacts.variants`). A listing's variant picker
  as facts: each dimension as the page names it ("Größe", "Maat", "Size") with what it varies (`kind`: size, colour,
  count, pattern, material, flavour, style, other, from its name in any language), each option with its values, its
  price when the page gives it, whether it is available and selected, and which option the headline price belongs to
  (`headline`, and how that is known: `selected`, a `from` price or range, or the option whose `price` it is). Read
  from the first source with two or more options: Amazon's twister data on every locale (`dimensions`,
  `variationDisplayLabels`, `variationValues`, `dimensionValuesDisplayData`, `selectedVariationValues`, `currentAsin`,
  with each option's price from its swatch when the signed-out page shows one, and a price range as the "from"
  price), Walmart's `variantCriteria`/`variantsMap`, Shopify's product JSON (prices in cents; the `?variant=` in the URL
  or the first available variant on show, as Shopify's themes do), WooCommerce's variations form, a schema.org
  `ProductGroup`'s `hasVariant` and `variesBy`, else the page's own picker (a select or radio buttons named as a size,
  colour, style or variant, never quantity, country, currency, delivery or sorting, outside header, menu and footer;
  a price at the end of an option's label is its price). `variations` (Amazon's swatch labels) is unchanged. On the
  golden set, 38 of the 180 pages have variants (schema.org 18, Shopify 9, picker 6, Walmart 3, Amazon 2) (#285).

* **Every product page gives its gallery first, not only Amazon's.** A new step (`facts/gallery.py`) puts the
  product's photos at the front of `image_urls`, large and in order, on any shop system or marketplace: the main photo
  of the structured data (a schema.org `image` array or one) or the Open Graph image, then AliExpress's
  `imagePathList` and Temu's `gallery`, Shopify's product JSON (`ProductJson-…`, `data-product-json`), and gallery
  markup (zoom and full-size attributes such as WooCommerce's `data-large_image`, eBay's `data-zoom-src` and bol.com's
  `data-zoom-image-url`; images inside a gallery, carousel or slider, never in a header, menu, footer, video or related
  products, each at its largest `srcset` size). One photo in several sizes (Shopify's `_800x`, WordPress's
  `-300x300`, eBay's `s-l500`, AliExpress's `_220x220`) counts once; theme URL templates (`_{width}x`) are no photo.
  At most 12, on pages about a product only; the page's other images follow as before. Amazon (its own module) and
  Walmart keep their galleries. On the corpus's product pages it changes the photos of 221 Shopify, 62 other, 18
  WooCommerce pages (#281).

* **Amazon pages give the product's whole gallery.** A page's photos were the main image followed by everything
  else the page showed (thumbnails 40 px wide, banners, sprites, tracking pixels), so the steps that look at photos
  saw one product photo. Now an Amazon page on any locale gives its gallery, large and in its order: from the image
  block's data (`colorImages`), else the mobile page's carousel (`data-a-hires`), else the thumbnails made large;
  Amazon's product images only (no banners, pixels, video thumbnails or badges), one per photo, at most 12. Other
  platforms are as before (#277).

### Fixes

* **A recommended price on the brand's own shop, or next to the 30-day low, is a note.** Since "UVP: 109,95 €"
  with the currency after the number is read, a brand's own shop showing its recommended price gave "Discount on a
  'recommended' price", although there it is the maker's own recommended price. A recommended-retail label ("UVP",
  "RRP", "MSRP", "Adviesprijs", "Prix conseillé", "Prezzo consigliato", "PVPR", … in every language read) now gives
  a note instead of the `reference_anchor` reason on a web shop that is the brand's own (the shop's domain is the
  brand's name, or the seller is the brand, by the existing brand comparisons; not for a brand that looks generated):
  the `brand_reference` finding, "Discount on the brand's recommended price". The same label on any web shop that
  discloses the lowest price of the last 30 days (the EU's price-reduction rule: "30 Tage Bestpreis", "Laagste prijs
  van de afgelopen 30 dagen", "Lowest price in the last 30 days", "Prix le plus bas des 30 derniers jours" and the
  Italian, Spanish, Portuguese, Polish, Swedish, Danish, Norwegian, Finnish and Czech wording), with today's price
  at or below that low and the low at or below the "was" price, gives the `disclosed_reference` note, "Discount on a
  recommended price, below the 30-day low". Both are severity low and never move the band; the price history's
  `was_above_30d_low` still makes them the reason. Other web shops' labels, and "Compare at", "Usually", "Elsewhere"
  and the like on any shop, stay the reason. On the golden set one band changes: on the quick
  tier a German brand's own shop ("UVP: 109,95 €", "30 Tage Bestpreis: 88,95 €") goes back from Think twice to Worth
  a look; on the deep tier the same page shows the note instead of the reason, its band unchanged (#299).

* **A marketplace's own reference price is a note, not a warning.** Amazon prints its reference-price label on
  every discounted listing, so on amazon.nl, .de, .co.uk and .fr "Adviesprijs", "UVP", "RRP" and "Prix conseillé"
  gave "Discount on a 'recommended' price" whatever the seller did (only "List Price" and "Typical price" were
  treated as Amazon's own). Now every locale's label counts as Amazon's own, and so do bol.com's ("Adviesprijs",
  "Meestal") and Walmart's: the pricing skill gives a `marketplace_reference` finding and the shopper sees a note,
  "Discount on the marketplace's reference price" (severity low, never moves the band), instead of the
  `reference_anchor` reason. The reason fires there only once the price history shows the reference price wasn't
  charged (the "was" price above the product's lowest of the last 30 days). Web shops' "was" prices and a seller's
  own anchor in a listing's text ("Retail value: …") are unchanged. On the golden set no band
  changes on either tier (no page there showed the reason or shows the note) (#293).

* **A reference price with the currency after the number is read, on every site.** "UVP: 14,39 €", "Prezzo
  consigliato: 19,99 €", "Cena katalogowa: 1 299,00 zł", the usual order in most of the EU, never matched the pricing
  skill's reference-price check (a word boundary after "€" can't match before a space or the end of the text); only
  "€ 14,39" did. Now the currency may come before or after the number (also "EUR", "zł", "kr", eBay's "US $"), with
  "," or "." for decimals and ".", "," or a space for thousands. More reference-price labels are read: Italian
  ("Prezzo consigliato", "Prezzo di listino"), Spanish ("Precio recomendado", "PVPR", "Precio de venta recomendado"),
  Portuguese, Polish ("Cena katalogowa", "Sugerowana cena"), Swedish ("Rekommenderat pris", "Rek. pris", "Listpris"),
  Danish, Norwegian, Finnish, Czech, and "Unverb. Preisempf.". On Amazon they count as Amazon's own label (the
  `marketplace_reference` note), and so does eBay's struck "List price"; on a web shop they give the
  `reference_anchor` reason, as "RRP" does. On the golden set the deep tier's bands don't change; on the quick tier
  one page does: a German brand's own shop goes from Worth a look to Think twice on its "UVP: 109,95 €" (its 30-day best
  price is 88,95 €), and an Amazon.de listing's "UVP" becomes the note. Over the whole corpus only those two pages' pricing
  findings change (#296).

* **A short link is checked as the page it leads to.** A link pasted into a server-side check (the web link checker,
  `POST /v1/check`, the MCP tools) that redirects (a shop's or marketplace's short link, a link shortener) was checked
  under the short link: no product id, and the result cache, price history, fingerprint store and share link keyed on
  the short link. The page fetch now returns where the redirects ended (`unfret.net.fetch_public_page`; every hop
  through the same public-address check, at most five), and the check uses that address, without fragment,
  credentials or tracking parameters, for the facts, platform and product id, the result cache, what an account paid
  for, the verdict and price stores and the share token. The report token stays bound to the request as sent, and a
  report's re-fetch keeps the page's own address. Neither address is logged (#291).

* **Reference prices and reviews from the page itself, on every layout.** What a phone gets from Amazon (and the
  Android app's WebView, whose facts the server takes) is the mobile page, where the price's offscreen copy is empty:
  the price was missing, so a discount against Amazon's "Adviesprijs" ("List Price", "Typical price", "RRP", "UVP")
  went unseen and the app's check said "Worth a look" where the server's own read said "Think twice". The price to
  pay now comes from its accessibility label or its visible parts, before the older selectors (which also caught a
  sponsored product's price); the reference price is the price box's basis price or struck price above the price
  (not a price per unit). The mobile page's rating, review count, seller row and top reviews are read too, and on
  both layouts the reviews' titles and texts under Amazon's current hooks (they were empty). bol.com: the offer's
  price and reference price ("Adviesprijs", "Meestal") from its screen-reader sentence, a partner seller's name and
  score, the star distribution and the reviews on the page ("Meestal" joins bol.com's own labels for the pricing
  check). Any shop: a `StrikethroughPrice`/`ListPrice` price specification in its JSON-LD, a microdata rating;
  WooCommerce's sale price, rating and reviews; Judge.me's average, count, histogram and reviews; Loox and Stamped
  badges; eBay's struck "List price". Nine new fixture pages (`tests/fixtures/pages`), which the extension's parity
  test reads too (#282).

* **The answer is backed by what the screen shows.** A "Worth a look" (or lower) that no single reason explained
  said "Several small signals" while every area of "What we checked" was ticked fine: the scorer's signals that set
  the band (a discount below "big", a little pushy copy, a title full of search terms) were weighed but shown
  nowhere. Now the reason counts and names them ("One small sign: a sizeable discount"), the template headline names
  them, the written headline is told how many there are (never "a few" for one), and each sign marks its area as
  something to note, with its words. Stream `step` events add `check`, so progress can count the checks the result
  then says it ran rather than every step (#273).

### Deep checks

* **The claim audit weighs who each contradiction favours, and where the buyer can see it.** After the audit, one
  small follow-up call to the same model (only on pages with a contradiction told, at most 12 s and never past the
  skill's time) judges each one: `benefits` (seller, buyer, nobody, unclear), `buyer_facing` (the favourable side is
  in the title, the price, the headline bullets or the main photo, not a buried spec or data field), `likely_slip`
  (a data or extraction error rather than a claim made to sell) and a short reason. Only a contradiction that favours
  the seller, where the buyer sees it, and isn't a likely slip stays `claim_contradicted` ("91 pieces" in a title
  over parts that add up differently). Every other one is a new `data_inconsistency` finding and shopper reason
  ("Details on the page that don't match", low): a note that never moves the band. That includes a likely slip
  buried in a data field (an item weight of 0.023 oz on a phone case): the contradiction is real, so it is told,
  but it isn't misleading, so the page keeps its band. Nothing real is dropped; only a contradiction whose quotes
  aren't on the page is, as before. A piece count that is off stays `claim_contradicted` whatever
  the judgement, so its floor is unchanged; a judgement that fails leaves the contradiction told as before.
  `claim_audit.contradicted`, `.contradictions`, `.impossible` and `.across_pages` count the findings only; new
  features `.judged`, `.benefits_seller`, `.benefits_buyer`, `.benefits_nobody`, `.benefits_unclear`,
  `.buyer_facing`, `.likely_slips` and `.inconsistencies` are for the learned model, and no rule reads
  them. On the 374 corpus pages where `claim_contradicted` had fired, rerun: 342 contradictions told, of which 112
  stay findings and 230 become notes (90 pages keep a finding, 177 have notes only). The judgement costs about €0.006 a page that has a contradiction (about 37% of the audit's cost on those
  pages; roughly a fifth of product pages have one) and a second or so (#304).

* **A shop's earlier copies come from Common Crawl first; the Internet Archive is the fallback.** The Internet
  Archive refused connections after about 40 requests at 4 a minute, which would cost every later deep check its
  look. `domain_history` now asks Common Crawl first: the crawls nearest about 1, 3 and 12 months ago (from its
  `collinfo.json`, kept a day), each crawl's index for the home page, and the page's WARC record by byte range from
  data.commoncrawl.org, all through `fetch_public` with timeouts and size limits (a record of 1 MB at most, its page
  of 3 MB). Common Crawl asks clients to stay well under ten requests a second, to slow down on a 503 or a rate-limit
  refusal and never to retry quickly, and to cache its crawl list: Unfret asks at most `UNFRET_COMMONCRAWL_PER_MINUTE`
  (20) times a minute per process and not at all for `UNFRET_COMMONCRAWL_PAUSE_S` (10 minutes) after a 403, 429, 503,
  504 or refused connection. The Internet Archive is asked only when Common Crawl has no usable copy (none, only
  pages too thin to read, or it can't be asked), now at `UNFRET_WAYBACK_PER_MINUTE` 3 (was 8) and at most
  `UNFRET_WAYBACK_DAILY_CAP` (100) requests a day per process, with the same pause after a refusal. Each archive's
  answer is cached per address for a week. The comparison rules and the reason's wording are unchanged; the findings
  and the source name the archive used ("Common Crawl's copy from October 2026 shows …", source "Earlier copies of the
  site (Common Crawl, commoncrawl.org)"), and a Common Crawl copy links to its record in Common Crawl's index (it has
  no page viewer). The privacy page names Common Crawl (#295).

* **An address's first sighting from Common Crawl, the Internet Archive or Unfret itself.** Where the registry gives
  no date, `domain_age`'s "online since at least" is now the oldest of: Common Crawl's oldest copy of the home page
  among the crawls nearest 10, 5 and 3 years ago (three index requests at once, cached per address), else the
  Internet Archive's first copy as before, and Unfret's own first check of the shop. For that the shop store keeps the
  first day a page Unfret fetched itself showed a shop (`first_fetched`, migration 35; content a client sent never
  sets it, and existing shops a fetched page described start from their first day), also past a network's daily write
  limit, where a fetched page now still notes the shop's domain and the day and nothing else. New features
  `domain_age.first_seen_common_crawl` and `.first_seen_unfret`; `archive_first_capture` and "Established shop" name
  the source ("per Common Crawl", "per Unfret's own checks") (#295).

* **The photo check against the listing's count and size picks its photos from the whole gallery.** With pages now
  giving their gallery (Amazon and other shops, above), `photo_claims` fetches up to 8 of its photos and, when there
  are more than it asks about, shows them to the vision model once as one numbered contact sheet: which photos show a
  person or common object next to the product (for a size: the lifestyle shots) and which lay out the whole set (for
  a count). Photo 1 and those go to its three questions (one of each in turn), the rest in gallery order; without an
  answer, the first photos as before. A finding names the photo's place in the gallery. The false-alarm rules are
  unchanged. On the evaluation (`python -m evals.photo_claims --corpus --abo 150`): 0 flags on 179 checks before, 0
  on 201 after (more corpus pages state a count or size now that their facts are read better); photos asked about
  per corpus check 1.38 → 2.10; cost per check €0.00064 → €0.00072 (the sheet is one call more on 117 of 201
  checks; €0.00031 → €0.00058 on the corpus's pages, which had one photo). On an Amazon.nl felt-tip set: 1 photo
  before, the gallery's 4 now (3 asked about, chosen by the sheet), €0.00026 → €0.00085, no flag (#287).

* **The claim audit reads the shop's other pages too.** On a web shop's own site (not a marketplace listing), the
  deep check's claim audit now also reads the shop's returns, shipping, about and contact pages (then imprint and
  terms: at most four, linked from the page on the shop's own domain, never a PDF; fetched in parallel through the
  safe fetch, 6 s each; visible text only, of a long page the lines about returns, shipping, addresses and the company,
  at most 4,000 characters a page and 12,000 in all) and holds the product page's claims against them, and the pages
  against each other: "Proudly made in the USA" or "family business in Ohio" against a return address in Shenzhen,
  "30-day free returns" against "14 days, return shipping at the buyer's cost", "ships from our US warehouse" against
  "delivery takes 10-25 business days", a company or address that differs between imprint, terms and contact page.
  Both quotes must be on the pages they're told from, and the shopper is told which page says what ("The page says
  “30-day free returns”. Its returns page says '…'."). A contradiction across the shop's pages is the shop
  contradicting itself: told, the band unchanged. The VAT check's contact and terms pages are read through the same
  fetch, once per page for both (6 s rather than 8; a bot check is now a page not read). New features `claim_audit.shop_pages` and `claim_audit.across_pages`; a page's
  `policy_links` may name its `about` page. `UNFRET_CLAIM_AUDIT_SHOP_PAGES=false` reads the product page only.
  `evals.shop_pages` records the shop pages of the golden set and a junk and scam sample and compares the deep check
  with and without them: on the golden set of well-known sellers (180 pages, 158 web shops whose pages were read)
  it adds one note across pages (a prize valued differently on a product page and in the terms) and changes no band
  (174 Looks fine, 3 Worth a look, 3 Think twice, as before); on 40 junk and scam shops it catches "delivery 3-6
  working days" against a shipping page's "4 to 45 working days". The audit reads about 1,400 more tokens (about
  €0.003 more a check, €0.013 in all); the pages are fetched while the other checks run (0.5 s median, 1.9 s at the
  90th percentile, 6 s at most) (#280).

* **The variant check: different products grouped as a listing's sizes, and a price shown for one of them** (new skill
  `variant_check`, deep checks only). Sellers put different products under one listing as its "sizes", "colours" or
  "styles" (a phone case, a screen protector and a charging cable as "Size"), so that all of them share one star
  rating and review pool and the listing shows the cheapest one's price. Options that are plainly one product's sizes,
  amounts and colour names (S/M/L, 42 2/3, 500 ml, "2 stuks", "Sea Glass Aura") cost nothing; for the rest one
  structured call to the claim audit's model (GLM-5.3, same provider, timeout and concurrency) says what the title
  sells and, for each option, what it is and whether it is that product (another size, colour, amount, model or a
  bundle with it) or a part, an accessory, a refill, a single unit or a different item. Every option it names must be
  one of the page's own, its nouns plain words, the grouping confident (`UNFRET_VARIANT_CHECK_MIN_CONFIDENCE`, 0.85)
  with at least one option that is the title's product and one that isn't. Two reasons, source "Unfret's read of the
  page": `variants_grouped` ("Different products under one listing", low: "This listing groups different products as
  sizes: “Hülle” (€19.99), “Panzerglas 2 Stück” (€8.99) and “Ladekabel USB-C 1 m” (€6.99); the €8.99 option is a
  screen protector; the €6.99 option is a charging cable. Its star rating covers all of them."), a note that never
  changes the band; and `variant_bait_price` ("The price shown is for a different item", medium: "The price shown,
  €6.99, is for “Ladekabel USB-C 1 m”, a charging cable, not the phone case in the title; the phone case itself is
  from €19.99. …"), when the "from" price, the selected option or the option the headline price is belongs to an
  item that isn't the title's product (and, when the page prices both, costs at most 60% of it): a page the scorer
  calls fine is "Worth a look" with it, whoever sells it. Next step "Pick the option you actually want and check its
  own price, photos and reviews". How far the prices spread beyond what the options' own amounts explain is a feature
  and context for the model, never told by itself. `UNFRET_VARIANT_CHECK=false` turns it off; each call logs its
  tokens and cost (`variant_check_usage`) (#285). The model is told plainly that a refill, a spare part or an accessory of the
  title's product isn't the same product, even from the same brand and line (brush heads under a toothbrush's title),
  and an option's noun takes the article it sounds like ("a USB-C cable", "brush head refills") (#290, #292).

* **The claim audit: a stronger model reads every checkable claim on a product page and says which don't add up.**
  A new deep-check step (`claim_audit`) lists the page's checkable claims (piece counts, sizes and specs, battery
  capacity and runtime, wattage, lumens, certifications and approvals, materials, origin, awards, warranties,
  reference prices, sales claims) and checks them against physics (a 20,000 mAh power bank of 80 g), the rest of the
  page (128 GB in the title, 64 GB in the spec table), the price (100% mulberry silk at $8.99) and what an authority
  approves (an "FDA approved" phone case). A piece count and the parts the page lists it as are checked by arithmetic:
  "91-delig | 80 felt-tip pens and 12 clips" is told as "That count includes 12 clips: the set has 80 felt-tip pens.
  The parts it lists, 80 felt-tip pens and 12 clips, make 92, not 91." Only clear contradictions are told, quoted and
  explained plainly ("A claim that doesn't add up"), and only when the claim (and the line it contradicts) is really
  on the page and not in text addressed to a checker. The model is GLM-5.3 on the same provider
  (`UNFRET_CLAIM_AUDIT_MODEL`, without its reasoning step: 1-5 s), about €0.01 a check; `UNFRET_CLAIM_AUDIT=false`
  turns it off. A claim physics, the price or an authority rules out makes an unvouched page "Worth a look" at most; a
  page that only contradicts itself is told and keeps its band. On the golden set of well-known sellers it adds no
  "Worth a look" or worse. The claims and the piece count are shared with other steps in one call per page
  (`claim_audit.listing_claims`). The golden report now counts every reason shown, notes on "Looks fine" included
  (#274).
* **A piece count that is padded or doesn't add up is "Worth a look", whoever sells it.** When the claim audit finds
  a set's count padded with accessories ("91 pieces" that are 80 pens and 12 clips) or its listed parts not making the
  stated total, the page is "Worth a look" at best, also for a known brand or a shop with a track record (a new
  feature, `claim_audit.count_off`). The audit's other self-contradictions stay a note that leaves the band as it is
  (#279).

* **An older address with a new shop on it.** An address that expired and was bought again, or was taken over, keeps
  its age, and that age made a brand-new shop look established. When a deep check finds a web shop on an address of 3
  years or more that already looks doubtful by the other checks (the verdict they alone would give isn't "Looks
  fine"), it now looks at the shop's home page in the Internet Archive from about 1, 3 and 12 months ago
  (`domain_history`, planned by the triage next to the photo search). A parked page with the address for sale, an
  empty placeholder or a different site (another language, not a shop, nothing in common; never with the shop's own
  name in it) becomes the reason "Older address, new shop": "This web address is 12 years old, but as recently as
  March 2026 it showed a parked page, with the address for sale. So its age says little about the shop on it now.",
  with links to the archived copies (`reasons[].links`, shown on /check and shared results). The address's age then no
  longer counts for the shop, and the verdict is "Worth a look" at best. No copies say nothing. Cheap rules only, no
  LLM; the archive is fetched like any outside page (public addresses, size limit, timeouts, no cookies) and what the
  copies show is cached per address for a week. The archive blocks clients that ask too often, so a server asks it at
  most `UNFRET_WAYBACK_PER_MINUTE` times a minute and not at all for `UNFRET_WAYBACK_PAUSE_S` (15 minutes) after a
  refused connection (Common Crawl is now asked first, with its own pace, above); a look that doesn't fit is skipped. Off with `UNFRET_DOMAIN_HISTORY=false`. Quick checks are
  unchanged (#272).

* **An address's age from the Internet Archive where the registry gives none.** Many registries (.nl, .de and other
  EU country domains) publish no registration date: 107 of the 169 golden storefronts had no age. On a web shop whose
  registry gives no date, `domain_age` now asks the archive's index once for the home page's first copy (one request,
  within the same `UNFRET_WAYBACK_PER_MINUTE` pace and pause as the look at earlier copies, cached per address; paced
  out, refused or unreachable, it is skipped and asked again next time). That date is a minimum ("online since at
  least 2009, per the Internet Archive"), never the registration date: it is kept apart (`domain_age.archive_age_years`,
  `.archive_first_year`, `.age_from_archive`, finding `archive_first_capture`), and `age_years` stays the registry's
  (or the first certificate's). An age of 3 years or more from the archive plans the look at earlier copies on a
  doubtful page like a registered one. Because an expired address bought again keeps its old copies, an archive-only
  age gives "Established shop" (new positive `established_archive`, source "Earlier copies of the site (Internet
  Archive, web.archive.org)": "This web shop's address has been online since at least 2009, per the Internet Archive,
  and its earlier copies show the same shop.") and counts as a decade-old address only once that look compared copies
  and none showed another site; when one did, "Older address, new shop" reads "This web address is at least 17 years
  old, …". Service sites, quick checks and `UNFRET_DOMAIN_HISTORY=false` never ask (#288).

### The product photos against the listing's own claims

* **A deep check compares the listing's piece count and size with its own photos** (new skill `photo_claims`). When
  the title or the product's structured data states one piece count ("52 pcs marker set", "set of 12") or one size
  ("30 x 40 cm"), the first three product photos are fetched (the photo check's size and time limits), downscaled and
  shown to a basic vision model, one call per photo, with the title's numbers hidden: what the set is made of, whether
  the whole set is shown, how many of the main items are visible (caps, lids, boxes and accessories not counted), and
  whether a person or a common object shows the scale. Only clear mismatches count, from confident answers, and never
  against another photo that agrees: a photo of the whole set, out of its packaging, with 25 markers for "52 pcs"
  while caps, a box or a case make up the difference (not lids: storage and cookware sets count them as pieces,
  honestly; and not a photo of a few examples, which on Amazon's branded catalogue was all a far larger count ever
  meant), or a 30 × 40 cm canvas that looks 120 cm wide next to a child. Two new reasons, source "The listing's photos
  (Unfret's AI read of them)", area "The product and the brand", next step "Go by the measurements and the number of
  pieces in the listing's text, not the photos, …": `photo_count_mismatch` ("Fewer pieces in the photo than the
  listing says") and `photo_size_mismatch` ("Looks bigger in the photos than its stated size"), both medium; with
  either, a page is "Worth a look" at best, never worse because of it alone. The quick check is unchanged. The model
  is `UNFRET_PHOTO_CLAIMS_MODEL` (Scaleway's Mistral Small 3.2, the model the analysis already uses; it reads images);
  `UNFRET_PHOTO_CLAIMS=false` turns it off. Each check logs its photos, tokens and cost (`photo_claims_usage`). New
  features (`photo_claims.*`) that the shipped scorer doesn't use. `python -m evals.photo_claims` runs it live on the
  corpus's pages that state a count or size and on Amazon Berkeley Objects listings (#275).

### Development

* **Social videos** (`scripts/social-videos`, scripts only, nothing in the service): portrait videos (1080×1920 MP4
  plus a GIF) that each show one trick on a page, then Unfret's real result for it from a deep check on dev, then the
  end card; an animated mascot (`--mascot`); five test-shop videos and six on real pages, which this repository
  doesn't name and which are blurred as the content guide asks (#294, #297, #301, #303, #305).
* Unfret Dev 0.12.0.154 → 0.13.0.176 on the dev extension channel (`updates-dev.xml`) (#276, #278, #284, #286, #289,
  #302).
* Migration 35: `shops.first_fetched`, the first day a page Unfret fetched itself showed a shop (#295).

## [0.14.0](https://github.com/kroshtan/unfret_backend/compare/0.13.0...0.14.0) (2026-11-20)

### Your pass on your phone

* **"Use on your phone" opens the Android app when it's installed.** The QR code on /my-checks now holds
  `<site>/pass#pass=<pass>`, a verified Android App Link: `/.well-known/assetlinks.json` names Unfret for Android
  (`net.unfret.android`) and its release certificate, so Android opens the link in the app. Without the app (or on an
  iPhone or a computer) `/pass` forwards to `/check#pass=…` in the browser, fragment intact, which asks before it uses
  the pass as before; `/pass` is `noindex`, never cached and sends no referrer. Codes that hold `/check#pass=…` still
  work (#264).
* **/android offers Unfret for Android 0.1.0-beta.2**, as a beta, for a direct install (#258): 5 free deep checks on
  a new install, "Use on your phone" opens the app, and the free quick check always on offer. Signed with the same
  release key as 0.1.0-beta.1, so it installs over it.
* **`/android` offers a beta as a beta**: `make android-release TAG=v0.1.0-beta.1` takes a pre-release tag, and
  `release.json`'s `"prerelease": true` (written by the app's release workflow) must agree with the version. For a
  beta the page shows a "Beta" label next to the version and one sentence: an early version, things may still change,
  and tell us what doesn't work at hello@unfret.net. The install steps and the certificate check are unchanged; with
  no release the page still says "coming soon" (#253).
* **`/check` is a web page again, not an app to install.** On a phone, Unfret is `/check` in the browser: "Check a
  link on your phone: open unfret.net/check". The web app manifest (`/manifest.webmanifest`, with its Android share
  target), the "Keep Unfret on your home screen" box with its Install button, the home-screen icon link and the
  installed app's own look are gone, and `/check` no longer registers a service worker. `/extension`'s phone section
  says to open `/check` in the phone's browser (its QR code opens it there) instead of how to install it, and My
  checks' "Use on your phone" no longer says to add Unfret to the home screen. Phones that installed the old web app
  drop its service worker: `/check-sw.js` is now a worker that clears any caches and unregisters itself, and `/check`
  unregisters it too. The privacy statement no longer describes the worker (#256).

### The result card

* **The result card says when part of the check didn't finish**: a result whose AI read of the page failed or ran out
  of time (`assessment.degraded`) got a milder verdict and fewer checks with no word about it. The card now says, under
  the headline: "Part of this check didn't finish (the AI read of the page), so this answer may be milder than it
  should be. It still counted as a check. Checking again after an hour may help." (`verdict.incomplete`; a shared
  result says only the first sentence). Charging is unchanged: such a result is charged like any other, and the same
  input within the hour gets it back from the result cache (#261).
* **"What we checked" adds up**: the heading reads "What we checked: 16 checks in 5 areas" and each area says how many
  checks looked at it ("Who's behind the shop · 4 checks"; `checklist[].checks`). A check that serves two areas counts
  once, in the first, and an area the page doesn't have no longer adds its checks to the heading's number. An area
  where everything passed is read out as "nothing to note" (#261).
* **What a check cost, as a sentence**: `/v1/analyze` responses carry `charge_note`, shown under the result: "This
  check used one of your free checks; 4 are left.", "This check used one of your checks; 23 are left.", "Quick checks
  are free.", "You checked this page recently, so no new check was used.", "This page couldn't be assessed, so no
  check was used." `/check` shows it instead of the lone "One of your free checks." (#261).

### Checking pages

* **Every LLM step gets a time limit per attempt**: the classification, the triage's question, the headline, the LLM
  judge (without a scorer) and the review embeddings had only the client's 60 s timeout, so one call that didn't stop
  writing could push the whole analysis to its 90 s limit. Each attempt now gets 15 s
  (`UNFRET_LLM_ATTEMPT_TIMEOUT_S`; these ask for a short answer, and the headline takes 4-8 s on dev) and a runaway is
  tried once more: two attempts and the backoff fit within the skill timeout, and within the analysis timeout next to
  a skill round that runs to its limit. The content read keeps its own 20 s. Prompts and model settings are
  unchanged, so the evaluation's recorded responses still replay (#261).
* **A runaway content read no longer degrades the check**: now and then (about 1 in 20 reads of the test shop)
  the model quotes the page's text, gets lost in its own JSON and keeps writing whitespace until it is cut off. That
  used up the content step's whole 45 s, so the check came back degraded (no hard-to-believe claims, pushy sales
  talk or text aimed at AI; confidence capped, "Think twice" instead of "Serious concerns"). Each attempt of that
  read now gets 20 s (`UNFRET_CONTENT_ATTEMPT_TIMEOUT_S`; normal reads take 2-14 s) and a runaway is tried once more,
  so both attempts fit within the step's time. The prompt and model settings are unchanged, so the evaluation's
  recorded responses still replay (#255).
* **The brand from a marketplace byline, in every language**: Amazon's byline is a link to the brand's store, and
  its phrase was taken as the brand ("De Air Max Store openen" on amazon.nl), then looked up and judged twice
  ("A brand with no presence of its own" and "Known brand" about the same phrase). The byline's phrase is now taken
  off in en, nl, de, fr, it, es, pt, pl, se, tr and ja (`unfret.facts.brand`, ported line for line to the extension),
  the product's structured brand comes first (JSON-LD, the overview and detail tables' brand row, the byline link's
  brand filter), and a name that reads like a sentence or a store link is no brand at all: a quiet result instead
  of a wrong claim. The same rule applies to the brand a client sends. Of the corpus's recorded pages, 2 get another
  brand (one nl, one de real Amazon page) and 1 loses a trailing space; no seller changes (#262).
* **A seller is the brand when its name holds the brand's as whole words** ("Airmax nasal dilator", "AIRMAX-Store
  BV", "Air Max Benelux" sell Airmax), so "Sold by another company" isn't said of them; "Nikee" no longer counts as
  Nike by containing it. A seller named almost like a brand known elsewhere ("Nikee", "N1ke", "Nike-e") gets its own
  reason, "Seller named like the brand" (medium), in place of "Sold by another company", when the brand is known
  elsewhere (Wikidata, or its own domain for five years). The seller's whole name must be a slip away (a letter added,
  dropped or swapped, a digit or lookalike character for a letter; two edits for names over six letters), not a word
  in it, and a changed letter in a short name doesn't count ("Boss" isn't a lookalike of Bose). On the corpus no page
  gets it (86 pages name both a brand and a seller), and `listing.seller_not_brand` changes on none (#262).
* **"Known brand" and "A brand with no presence of its own" are never both said**: when the content read knows the
  brand but Wikidata and the domain lookups find nothing, neither is (#262).
* **The seller on Amazon's current offer box, in every language**: the offer box names shipper and seller in one
  label when one company does both ("Verzender / Verkoper" on amazon.nl, "Shipper / Seller", "Expéditeur /
  Vendeur"), and amazon.nl's wasn't recognised at all, so those listings had no seller. Such a row now fills both the
  seller and where it ships from, and the labels of the other Amazon languages are known too (de "Verkauf durch",
  fr "Vendeur", it "Venditore", es "Vendedor", pl "Sprzedawca", se "Säljs av" / "Säljare", tr "Satıcı", and their
  shipper words). A page without a seller label still has no seller. On the corpus's recorded pages, 2 get a seller
  (both amazon.nl) and 5 a "ships from" (amazon.nl and amazon.de); no other fact changes. Facts a client sends
  can't be re-read (the server doesn't get the page's markup with them): the extension extracts them the same way
  (#265).

### Website and pages

* **A Play variant of the four pages the Android app's Google Play build opens**: `/privacy`, `/objection`, `/about`
  and `/terms` with `?app=play` have no menu and no footer links, and every link in the text becomes plain text
  except mail addresses, links among these four pages (which keep `?app=play`) and the Dutch data protection
  authority, so nothing on them leads to `/checkout`, `/money` or anything else that sells checks (Google Play's
  payments policy). The text is word for word the same. The variant is `noindex` (meta tag and `X-Robots-Tag`) with
  the normal page as its canonical link; any other `app` value gets the normal page (#271).
* **`/accuracy` tells the open model from the private one**: the page calls them "Open model (in the code)" (in this
  repository, what a self-hosted server runs) and "Private model (unfret.net)" (retrained, not published), the same
  in the side-by-side table, the earlier versions' boxes, the prose and the changelog, where 0.6.0 and 0.7.0 are
  marked as open-model releases (0.7.0's is still the open model). `/about`, `/developers`, the README, the API
  contract and `/v1/health`'s `model_version` description in the OpenAPI schema use the same words; the site no
  longer says "open baseline" or "retrained scorer". The open model has a history too: 0.6.0's scorer
  `v1-20261108-C`, replayed on today's test set (recorded LLM answers only), is under "Earlier versions" with its
  release date, and says it was measured afterwards: 85% of unreliable product pages warned about, 84% of warnings
  right, 18% of legitimate shops warned about (2.8% "Serious concerns"), ROC AUC 0.918.
  `make accuracy ACCURACY_ARGS="--publish VERSION --kind public --released DATE"` publishes such an earlier open
  model from its replay (`evals.accuracy`'s docstring has the steps) (#260).
* **`/accuracy` says what its numbers count**: the product section names its pages as the shops' and marketplaces'
  product pages, part of all the test pages, with how many of the rest are ads and tradespeople; the side-by-side
  table shows the pages behind each share ("1.6% (12 of 753)"); "Earlier versions" no longer says there are none
  while the changelog lists older scorers (they weren't measured on this test set, so only their changes are
  listed); the well-known sellers' counts say what they are out of; the "Serious concerns" threshold's numbers say
  which test set they come from and how they lead to the table's; and the tradespeople section says plainly that
  most measured pages are synthetic (329 of 348), so its numbers say little yet about real sites (#250).
* **Site feedback**: the footer (English and Dutch) gives the contact address, hello@unfret.net. The home page says
  what a pass is where the word first appears ("a code saved in your browser … No name, no email"), and the home page
  and `/developers` say that passes and checks don't expire (what ends a pass, and that the operator's one-off
  clean-up refuses passes that bought checks by default). The hero says "nothing to install to try it"; the test
  shop's discount is 79% in both places on the home page. Next to the prices: card prices include VAT in the EU, the
  crypto price is plus VAT where it applies, and the page's own default prices are before tax (also on `/developers`,
  `/developers/http` and `/money`). The price tiles on `/` and `/nl` and the packs at checkout no longer run their
  words together for screen readers and agents ("Free5 deep checks"). The scope reads the same everywhere it is
  listed: products on marketplaces and web shops, second-hand ads, and the websites of tradespeople and local
  services. `/developers` and `/developers/http` say that x402 is Solana only today, with Base coming next (the Base
  steps show only while Base is on), and `/llms.txt`'s errors table names Base only while it is on. `/developers` says
  the TypeScript client is a reference to copy, not on npm, with its link. On `/check` the three example shops are
  links (a click still checks one), and the note under the shops that need the extension says why (#251).
* Plainer words: the home page's FAQ said Unfret answers "in one of four words" (it gives one of four answers), and
  "it can be wrong, in both directions" on the home page, /about, /why and /terms now says what that means: it can
  miss a bad shop, and it can warn about a good one (#257).

### For AI agents and developers

* **The Python client is on PyPI**: `pip install unfret-client` (0.1.0). `/developers` and `/llms.txt` no longer
  explain how to install it from the source (#249).
* **Developer passes' free checks are for the API**: a pass made with `"developer": true` is flagged as one
  (`api_keys.developer`, migration 34; nothing about who asked), and its 20 free deep checks count on `POST /v1/check`
  only (the API, the MCP servers, the clients). On `/v1/analyze` (the website, the extension, the phone app) it is a
  pass without free checks: its bought checks pay as anywhere, and without them it gets the `402` an empty pass gets.
  Its free checks don't move to another pass, and none move onto it. `GET /v1/credits` reports them apart as
  `api_free_checks_remaining`, outside `checks_remaining` and `free_checks_remaining`, so the website and the extension
  don't offer checks they can't spend; `/check` adds "a developer pass: its 20 free checks are for the API" next to
  the count. `POST /v1/keys` and `/v1/keys/recover` add `developer`; the remote MCP server's `get_checks_left` counts
  them in. `/developers`, `/developers/http`, `/llms.txt` and `/.well-known/x402` say where they work. Passes made
  before have no flag and keep working as they did (#254).
* **Developer passes can't use up the shoppers' free checks**: a developer pass's free deep checks come out of their
  own day's budget (`UNFRET_DEVELOPER_FREE_DAILY_BUDGET_EUR`, 1.00: 200 checks, ten full developer passes; counter
  `developer_free_checks`), never the shoppers' `UNFRET_FREE_DAILY_BUDGET_EUR`, and the other way round. Once it is
  used, a developer pass with only free checks gets `402 INSUFFICIENT_CREDITS` on `/v1/check`: "Today's free developer
  checks are used up; they're back at 00:00 UTC. Bought checks still work." A given-back free check goes back to the
  budget it came from. Making a developer pass needs a developer challenge (`GET /v1/keys/challenge?developer=true`),
  `UNFRET_DEVELOPER_POW_EXTRA_BITS` (4) bits harder than an ordinary pass's (16 times the work; about 1.5 s on average
  in Python on a laptop); ordinary passes keep their difficulty. `POST /v1/keys` with `"developer": true` and an
  ordinary challenge answers `400 BAD_CHALLENGE`. `unfret-client` 0.1.1, the TypeScript reference client,
  `/developers`, `/developers/http`, `/llms.txt` and `/.well-known/x402` follow, and say a developer pass is for
  trying Unfret out: one per network a day. The site's proof of work (`/check`, `/checkout`, `/developers`) now
  hashes in plain JavaScript, several times faster than one Web Crypto call per hash, with the same answer (#266).

### Removed

* **Intro codes are gone** (retired in 0.13.0): the redeem path, the operator endpoints (`/v1/admin/codes`),
  `make codes` and its script, and the `UNFRET_INTRO_CODES_ENABLED` and `UNFRET_INTRO_DAILY_CHECKS_CAP` settings.
  Migration 33 drops the `intro_codes` table and its day counter. A former intro code (`FRIENDS`) at
  `POST /v1/invites/redeem` answers like any other code that isn't a gift code: `400 INVALID_INVITE`. An old
  `/key?code=…` link opens `/checkout?for=key`, and `/checkout?code=…` with anything but a gift code opens as if the
  link had none (no more "free checks when you install" note). The buyer counts the codes list had (through a code or
  not) are now in `GET /v1/admin/invites`. Gift codes, affiliates and bonus codes are unchanged (#254).

### Development

* The private model store is read from the corpus's `main` branch (was `master`; `MODEL_STORE_REF` still overrides it) (#252).
* `make audit` keeps pip-audit's cache in `.audit-cache`: platformdirs 4.14.8 refuses a `~/.cache` that another user
  can write, which the CI runner's is, so every audit failed (#267).
* Migrations 33 and 34: the intro codes' table and day counter dropped, the developer flag on passes.

## [0.13.0](https://github.com/kroshtan/unfret_backend/compare/0.12.0...0.13.0) (2026-11-18)

### Free checks and the Unfret pass

* **Free checks: install and check, no code, no purchase.** A new pass can come with 5 free deep checks (the extension
  asks for one on install, `/check` on a browser's first check), spent before any bought checks. Quick checks (rules
  only, no AI) are free for everyone, with or without a pass. All free deep checks share one budget a day; when it
  runs out, "free deep checks are back tomorrow" and quick and bought checks go on. A check that fails or can't be
  assessed is given back. The extension's first page after installing says how many free checks you have and leads
  straight to checking a page (#168).
* **`/check` works without a pass**: a first-time visitor pastes a link and gets the browser's free checks, then
  quick checks, and is told why a check was quick. It offers three examples to try: the test shop, its sister shop
  and a clean made-up shop with none of the tricks, to compare (#168, #236).
* **No second round of free checks after reinstalling the extension**, even when the browser doesn't sync: the
  welcome page tells the extension whether this browser already had its free checks before the pass is made, and
  says why a pass starts without them (#195).
* **Plain words: the Unfret pass and its backup code** (were "API key" and "recovery code"). "My checks" shows your
  pass or wallet, its balance and how to use it on your phone; buying again tops up the pass you already use. The
  phone app starts with "Get checks to start" instead of a sign-in wall (#155).
* **A pass reaches this browser or the extension only when you say so**: a pass from a QR code or link asks "Use this
  pass here?", and "Send to the extension" works on a click (#165, #155). The checkout and connect pages show a button
  when the extension needs a click, and wait for the extension's own confirmation window before switching passes
  (#188).
* **New passes and recoveries can't be used up for everyone**: they are limited per visitor network only; mass
  creation gets more expensive instead of locking anyone out (#171).
* **Old passes can be retired by the operator** (`make retire-passes`, a dry run that only counts unless confirmed;
  it refuses passes that hold a balance or bought checks unless told otherwise). A retired pass answers like any
  unknown pass, and `/check`, My checks and the welcome page say the old pass has ended and start over with the free
  checks (#238).

### Verdicts and the result card

* **The four verdicts are called Looks fine, Worth a look, Think twice and Serious concerns** (were Looks fine, A few
  things to check, Some warning signs, Many warning signs), on the site, shared results (also older ones), the API
  docs and `llms.txt`. "Serious concerns" only shows when the scorer is sure; otherwise it reads "Think twice". A
  verdict below "Looks fine" always names a reason. The band identifiers in the API are unchanged (#164).
* **The result card**: every result shows its evidence, the same on `/check`, shared results, the extension and the
  phone app: the same product sold elsewhere first (with both photos), each finding with its source ("Domain
  registry (RDAP)", "Unfret's price history", "The page"), one suggested next step, and what was checked, area by
  area. A clean result says how many checks it passed. "Wrong result?" and "Object to this result" links on every
  result. New fields in the API are additive (#205).
* **Delivery and returns are with the prices**: a long delivery time, returns sent abroad, a withheld return address,
  a costly restocking fee or no return policy found now show under "Prices, delivery and returns" instead of "Who's
  behind the shop" (#245, #247).
* **The same product sold elsewhere** also when a shop names its main photo by a path instead of a full address
  (#222).
* **The same photo under other brand names**: a product photo also sold under another brand name ("Same photo under
  other brand names", at worst "Worth a look": relabelled generic goods are mostly overpriced, not fraud), or a known
  brand's catalogue photo on a page naming another brand ("Photo of another, known brand", at worst "Think twice").
  Neither fires for a brand that is known beyond the page or on the brand's own site, and neither ever gives "Serious
  concerns". On marketplaces the photo is also compared with the marketplace's other listings (#234).
* **Quick results say whether a deep check is worth it**, what it would add for this page and what it would cost
  you: suggested for "Worth a look" and "Think twice", quietly for "Looks fine" (not on a big marketplace's own
  listing), never for "Serious concerns" or when a deep check would add nothing. The quick verdict itself is
  unchanged; the API adds a `deep_check` field (#231).
* **Results read more easily**: the headline no longer repeats the verdict above it, and each reason shows what it
  means right under its title (#155).

### Reporting a wrong result

* **Quick results can be reported too** ("Wrong result?") when you check with a pass or wallet; the report says which
  tier it was (#229).
* **Report rewards in two steps**, to the first reporter and only after a person has labelled the page: 5 checks when
  the score was far off, 1 check when it was somewhat off; nothing for a correct result. Up to 15 reports a month.
  The review queue keeps the most useful reports first, and an EU-hosted AI model suggests a label for each queued
  report; a suggestion never labels, trains or pays until a person confirms it. Nothing about the reporter is sent to
  it. The report dialog and the privacy statement say so (#225).

### Accuracy and the scorer

* **How accurate is Unfret? (`/accuracy`)**: per verdict, how many pages got it and how many of those were really
  unreliable, false alarms on legitimate shops (EU and US), the method and the limits, from a replay of the labelled
  test set (aggregates only) (#180). The page shows the open baseline next to the newest retrained scorer Unfret runs,
  each named, with the one this server runs marked, and earlier versions folded below with their release dates; the
  data is in `accuracy-history.json` (#236, #244).
* **Fewer false alarms on well-known sellers**: a retailer selling a brand on its own site is no longer "seller isn't
  the brand"; a brand written in capitals is no longer "unknown" by itself; settings in a page's source no longer
  read as dropshipping apps by accident; "costs revealed later" only for fees on top of the price, not "shipping
  calculated at checkout". Replay on the labelled corpus: ROC AUC 0.897 → 0.903 (#224).
* **The scorer in this repository is the open baseline**; a server can run a scorer of its own
  (`UNFRET_MODEL_PATH`, `UNFRET_MODEL_QUICK_PATH`), checked at start-up. `/v1/health` names the scorer versions
  (#198).
* **Quick checks feed Unfret's photo, price and review records** in the background (the answer is unchanged), and
  every record is guarded against forged content: something seen only in content a client sent counts in a verdict
  once enough independent sources saw it, or when Unfret fetched the page itself. No link between a pass and a page
  is kept (#227). The same guard now covers the shop links Unfret records (shared IDs, addresses, other shops'
  identifiers): links that only a client sent need corroboration before they link another shop (#237).
* **Quick checks give the same answer whether Unfret fetched the page or the extension sent it**: the extension can now
  send the names of a page's classes, ids and data attributes (never their values) and the other sites it links to,
  so shop apps hidden in the markup count either way (#235).

### Checking pages

* **Shops that turn the server away say so in seconds**, and `/check` lists the big shops that only the extension
  and the Android app can read (a technical note, not a judgement). A product link that can't be read says to use
  the extension or the app, instead of "try the link to the product"; Zara's product links count as product links
  (#196, #216).
* **The product photo, not the header's logo**: when a product page's structured data names no photo, its Open Graph
  photo is taken as the main photo, so quick checks record the product's photo (#237).
* **On a phone, "Check a link" is the main button** on the home page and checkout (#196).
* **Second-hand ads and tradespeople's websites are checked in production too**, as a secondary feature (#157).

### Website and pages

* **A new home page: "Check before you pay."** A paste-a-link field in the hero, Unfret's real answer for the test
  shop beside it (with its sources), what Unfret checks, pricing with the free tier first (in euros for euro-area
  visitors), questions, then ads and tradespeople lower down. AI agents get their own way in. The main button fits
  the visitor's browser. The footer and the welcome page carry the same line (#156, #155, #207, #211, #236).
* **The tricks Unfret catches, as cards**, each with a made-up example; the "Spotted recently" showcase is retired
  and its routes answer 404 (#159).
* **A test shop at `/test-shop`** to demo and test against, with every trick Unfret catches, a sister shop selling
  the same product under another made-up brand, so a check shows "the same product, sold elsewhere", and a clean
  shop with none of the tricks (#161, #217, #236).
* **One Dutch page at `/nl`**, with iDEAL | Wero, euro prices and a Dutch footer (#207, #245).
* **New pages**: `/about`, `/money` (how Unfret makes money), `/press` (with Unfret's result for the test shop),
  `/terms`, `/objection` (for shop owners, with a request form) and `/why` (Unfret next to free scam checkers and AI
  assistants; a Fakespot alternative) (#176, #190, #218, #220). The terms describe the affiliate program in full
  (#202), name the company's details and the court for disputes (#230), and say that their fair-use rules cover the
  service, not the MIT-licensed code (#232). The terms are approved, so no page shows the "draft, not in force" note
  any more; the switch stays for future drafts (#239).
* **`/android`, the Android app's download page**: what the app does, the signed release with its checksums, install
  steps and permissions in plain words. Unlisted and noindex for now, and it says the download is coming soon until a
  signed release is published (#243).
* **`/sitemap.xml` and `/robots.txt`**: the public pages for search engines; the production site welcomes search
  engines and AI agents and points agents at `/llms.txt`, `/.well-known/x402` and `/openapi.json`; the dev site asks
  every crawler to stay out (#245, #247).
* **One look for every page**: one header and footer, a typeface served by the site itself, light and dark, phone
  width; `/extension` ("Get Unfret", now with the phone app) no longer scrolls sideways on a phone, and the
  backup-code field on `/my-checks` is wide enough (#155, #167, #162).
* **US dates everywhere** ("November 18, 2026"), on results, `/accuracy`, the privacy statement, the terms and
  `/android` (#236, #245).
* **The footer and README link the source of every app and its GitHub mirror**; the README opens with accuracy, the
  model note, how to run your own server and a demo (#175, #179, #185).

### Payments, packs and codes

* **Two packs: 25 checks for $6 and 100 checks for $20** by card (€5.50 / €17.50 in the euro area); the 50-pack is no
  longer sold. Checks already bought keep working (#197).
* **Card prices include VAT** where it applies, and the crypto price shows before a country is chosen (#155, #167).
* **Card and iDEAL | Wero first, crypto one step away**; checkout says who handles a card payment and that they ask for
  an email for the receipt; "Connect wallet" instead of "sign in" (#155, #167, #196). Card payments no longer stop
  when crypto payments are unavailable (#155).
* **Gift codes of 5 checks**, one per 25 checks bought, for any pass except the buyer's own; a pass or wallet redeems
  one a month (#183, #197).
* **Affiliates and bonus codes**: a `?ref=` link or a code at checkout gives extra checks on a first pack; affiliates
  earn a share and have a private stats page. Codes give checks, never a lower price (#183, #186).
* **Intro codes are retired** now that every new pass gets free checks: redeeming one says so, and an old intro-code
  link points to the free checks instead. They stay off unless the operator turns them back on (#183).
* **A cached result costs a check**, like a fresh one, except for the pass that already paid for it within the hour
  (#191).
* **A card purchase can be picked up in another browser** (common when a bank app brings you back elsewhere), only
  while its pass holds exactly that purchase (#155, #166).

### For AI agents and developers

* **An Unfret pass pays `/v1/check`** next to x402, and developer passes come with 20 free deep checks (#201).
* **A remote MCP server at `/mcp`** (streamable HTTP), paid from an Unfret pass; it never pays from a wallet (#203).
* **A Python client** (`unfret-client`): `check(url)` → allow, warn or block. It is not on PyPI yet; until then it
  installs from the repository. A TypeScript reference client is in the repository too, not published to npm (#204,
  #242). An example agent checks a shop with Unfret before checkout, against the test shop (#210).
* **`/developers`, complete**: calls in three lines, a real response, measured speed, limits, and a button that makes
  a developer pass (#155, #212). **`/developers/http`, "Use Unfret from any language"**: both ways to pay, the proof of
  work for a developer pass, the request and response, errors and retries, with examples in curl, JavaScript, Go and
  PHP (#242).
* **x402 directories can find `/v1/check`**: `openapi.json` marks it as paid, with a clearer description (#214), and
  a request without a payment gets the 402 with the price before its body is checked, so directory probes see the
  price (#219). The server can sign its own origin for x402scan's ownership check (#223).
* **x402 in USDC on Base, behind a switch that is off**: through a facilitator, with Bazaar discovery, a hot wallet
  swept to a cold address as on Solana, and every network listed in `/.well-known/x402` (#193, #194, #221, #228).
  Nothing changes while it is off.

### Privacy and security

* **The privacy page is complete**: what the site and extension store, server logs, the legal basis, your rights and
  how to complain, where processors work, how long records are kept. Contact: hello@unfret.net (#167). It names the
  controller's address (#230).
* **No request log at the proxy**: no visitor addresses or query strings are written (#215).
* **Page addresses lose sessions, tokens and e-mail addresses** like tracking parameters, the same in the server and
  the extension (#195).
* **Limits against abuse**: code redemptions and price quotes per visitor network (#169), uncharged analyses per
  account (#172), photo thumbnails (#170). Fetched pages are decoded within the size limit (#163).
* **x402's outflow audit**: changing the cold address no longer raises a false alarm, the audit survives restarts and
  a pass that fails half-way, and the operator sees why x402 is paused (#160, #174).

### Development

* CI checks a pull request once it is ready (no `WIP:` in the title); `main`'s runs queue and are never cancelled
  (#208).
* `make golden` measures false alarms on well-known sellers; `make train` writes retrained scorers outside the
  repository; `make accuracy` regenerates `/accuracy` and publishes a scorer's aggregates to its history (#180, #198,
  #224, #236, #244). `make android-release` writes the `/android` page's release facts from a signed app release
  (#243).
* Migrations 22 to 32: card pick-up records, x402 audit state, the showcase table dropped, free checks, affiliates
  and bonus codes, shop-owner requests, monthly gift-code limit, provenance on photo, price and review records,
  report values and suggestions, brands on seen photos, provenance on shop links.

## [0.12.0](https://github.com/kroshtan/unfret_backend/compare/0.11.1...0.12.0) (2026-11-16)

### Bug fixes

* **Verdict polish from real pages on dev** (corpus replay with URLs, `--split all`: the 1,582 product pages with the new classes off and on and the 879 p2p and service pages score exactly as before, ROC AUC 0.897 and 0.932, precision/recall at <50 0.838 / 0.804 and 0.938 / 0.756, p2p 1.0 / 0.476 with no legit ad under 50; one legit product page loses a "Hard-to-believe claims" note)
  * **Marktplaats and 2dehands ads can look fine** (with the new classes on): 10 of 15 real ads said "little to go on" next to an account of 2–20 years and pickup or the platform's payment. "Looks fine" now needs, with nothing against the ad and its text read, an account of two years or more with pickup or the platform's payment protection (or, well rated, a checked normal price); those platforms show no rating count, and a low or missing rating is its own reason. It is held back when the content read leans towards paying off the platform, even without a quote. 13 of the 15 real ads now look fine locally (the other two: no account shown, a phone number in the ad), none of the corpus's 147 unreliable ads does (all synthetic ads keep their band)
  * **"Same text in other ads"** no longer fires on its own for an account of two years or more: three bike ads from one 17-year account found each other. With any other reason, or on a younger account, it counts as before (the ad store keeps no seller to tell a seller's own ads from someone else's)
  * **An account's real age**: "on the platform for 17 years" instead of a capped "10 years"; the `seller_profile.account_days` feature keeps its ten-year cap
  * **"Text aimed at AI" on ads and service pages** only from the injection skill's quoted phrase, as on product pages; the content read's yes/no no longer counts
  * **"Little shop information" on a decade-old shop** (fonq.nl, 20 years) that shows its return policy is no longer said when its legal pages couldn't be read that time; and a **"Hard-to-believe claims"** note is not shown when it would be the only note on a page that looks fine from an established shop (address three years or more, or return policy and company details shown): mrmarvis.nl's "reduces microplastics by up to 90 %". The band comes from the scorer as before; in the corpus the claim showed on a "Looks fine" page only for legit pages (2, 0 unreliable)
  * **A service platform's page without the provider's profile isn't judged**: Houzz answers our server with real pages for some profiles but nothing of the provider for its `/professionals/` pages, which gave "a few things to check" with no reason at all. A link to such a page is now `PAGE_BLOCKED` before anything is charged ("check it in your browser with the Unfret extension"), and a profile page sent with nothing of the provider in it is not analysed (score -1, not charged) instead of "a few things to check" about nothing
* A town called Evergreen ("Evergreen, CO" in a Denver plumber's list of areas served) was read as an "evergreen" countdown script that restarts on reload, which gave Mr. Rooter's Denver page a high-severity "fake countdown"; only a timer named so counts now. A US address with a directional ("2500 SW 7th Ave", "4040 SE International Way … USA") no longer reads as a Dutch postcode, which made US firms "Dutch" and missing a KvK number
* **With the new page classes on, product pages are classified exactly as with them off.** The LLM classification of a page the rules leave open now always starts with the unchanged product prompt; only a page that step would not analyse (an article or "not a product"), or a "shop" with nothing to buy (no price, product data, basket or checkout) that names a trade service, gets a second, separate question about the service classes, and the answer counts only with evidence on the page (a trade such as plumber or loodgieter, a licence, call-out terms, towns served, service structured data). A peer-to-peer ad now comes only from the platform table (no more "a private seller on eBay" for a shop that isn't on eBay), and a provider profile only on a service platform. On the 1,256 labelled product pages, no page changes class with the flag on (in one of three runs, a scam chargeback-recovery "service" went to `service_site`), against 53 before (13 early exits that let 11 scams escape, 2 shops as eBay ads); no product page becomes an early exit or an ad. Peer-to-peer and service-listing pages classify as before; service sites 275 of 311 (297 before), the rest being analysed as shops
* **Marktplaats and 2dehands ads are read from the ad's own JSON** (`window.__CONFIG__`), which the server-fetched page carries while its seller box and deal area are built in the browser: bidding, pickup or shipping, the platform's payment protection, the date placed, the town, the category, the price and the whole gallery, and the account (private or business, how long on the platform: "4 maanden", "11 jaar"). Most real ads used to come back "little to go on" with no account and no delivery at all. The JSON names the seller and links their profile (and has the seller's coordinates): only the listed fields are copied out of it, so no name, id, profile link or coordinates are ever kept
* **Fewer false warnings on real ads**: a rental deposit "due at lease signing after a viewing" (or "bij ondertekening", "na de bezichtiging") is no longer payment up front, while a deposit before any viewing, wired, or for keys sent by post still is; a bank transfer offered next to cash, card, PIN or the platform's own payment is no longer a warning unless something else about the payment is risky (shipping only, the seller abroad, a deposit, untraceable methods, the platform's payment refused); and the LLM's "moves the deal off the platform" counts only when its quote names a way off (WhatsApp, a phone number, e-mail, a payment method, shipping only, abroad), so "neem contact op voor specifieke prijzen" (ask through the platform) no longer does
* **A domain that no longer resolves gets "The site couldn't be reached"** (`PAGE_UNAVAILABLE`) instead of "That isn't a public web address" (`INVALID_URL`), which stays for addresses that resolve to private or internal networks
* The synthetic Dutch service sites of the label collection (`evals.sources.service_pages`) now show VAT numbers with a valid check digit; the 17 corpus pages that had one failing it were corrected
* **Fewer false warnings on established shops' product pages**, from real pages checked on dev (ikea.nl, bever.nl, fonq.nl, mrmarvis.nl, hema.nl). Corpus replay (1,256 pages): ROC AUC 0.897 → 0.897, precision/recall at <50 unchanged (0.843 / 0.804, 101 legit pages under 50), only 5 scores move (4 legit up, one scam 9 → 29); on legit pages "No company details" as a reason drops from 178 to 11 and "Unknown brand" from 29 to 4, on unreliable ones "Unknown brand" stays at 184
  * **"No company details"** (`no_imprint`): established shops keep their company details on a contact or legal page, not on each product page. When an EU shop's page shows no imprint but links to its contact page or terms on its own site, `eu_registry` reads those (at most two, cached per shop domain, not in evaluations or the quick tier; new `legal_pages_checked` feature): a register number (KvK, Handelsregister, …) or a VAT number there counts as the imprint, so the score gets the same credit as an imprint on the page. The reason is said only when those pages were read and showed nothing, or the page links to none ("found on the page or on the shop's contact and terms pages"), never for a VAT number the EU register knows or a shop whose domain is ten years old or that is the brand's own site with the brand on Wikidata (ikea.nl renders its legal pages with scripts). A "Bedrijfsgegevens" or "Company details" link is an imprint page (mrmarvis.nl)
  * **"Reviews about something else"** (`off_topic_reviews`): the similarity threshold (0.35 against the product title) was calibrated on marketplace reviews, where pooling happens; a shop's own short Dutch reviews about fabric and washing sit at 0.3–0.5 (ikea.nl: 40% "off topic", all on topic). On a shop's own page a review now counts only when it is also 0.1 below the page's median review (marketplace listings unchanged), the reason needs half the reviews there (0.3 on marketplaces), and it is medium instead of high
  * **"Unknown brand"** (`generic_brand`): a name that merely looks generated ("HKLIVING") is no longer called unknown when the content read knows the brand, Wikidata has it, or its own `.com`/`.nl` domain is at least five years old (hkliving.com, 2008); outside evidence like that also lets "Known brand" show
  * **"Text aimed at AI"** (`ai_text`): only from the quoted phrase the injection skill finds; the content read's own yes/no fired on as many legit pages as unreliable ones in the corpus (9 vs 8; bever.nl's cookie banner)
  * **"Registered for a year"** (`short_registration`) next to "existed for 29 years": a registry that publishes no expiry date (.nl) gave a term of 0, which read as "one year". The reason now needs a known term of at most a year on a domain younger than three years, and says so: "New, short registration: registered less than a year ago, and only for one year"
  * **"Little shop information" next to "Shop details present"** (mrmarvis.nl): the deterministic check wins. When the page's legal information shows a return policy and company details, the content read's "little shop information" isn't said; the two are now mutually exclusive
* **bol.com seller names without their rating label**: "Verkoop door Light Gallery NL beoordeeld met een" is now "Light Gallery NL" (label and rating dropped; the page text only as a fallback when the offer's JSON-LD names no seller), in parity with the extension
* **`make codes list` counts only buyers who kept their purchase**: an account whose card orders were all refunded in full or disputed is no longer an "organic buyer" or "via code, bought" (crypto purchases always count); the list says what a buyer is

### Features

* **A new key signs the browser extension in by itself.** Of three people who redeemed an intro code on the website, none used a check: after getting a key they had to open the extension, choose "API key" and paste it. Now every new key `/checkout` shows ("I have a code" → "Get my free checks", the card payment's return, "Lost your key?" recovery, the crypto tab's "Make a new key") is offered to the Unfret extension in the same browser (`static/handoff.js`, `window.postMessage` to the page itself, relayed by the extension's content script on `/checkout*` only, from extension 0.11.0). Signed in: "✓ Your Unfret extension is signed in with this key — you can start checking pages now." No answer within 2 s: "Don't have the extension yet? Add Unfret to Chrome or Firefox" with the store links, and "choose API key and paste your key". Signed in with another key or a wallet: "Switch it to this new key?", and nothing changes unless the user agrees. The key goes only from the page to the extension; the answer is a status, never a key or account. The key and recovery code stay on screen with "I've saved my key", as before; `/check` still signs itself in with the new key
* **`/welcome`**, the page the extension opens once after a new install: "Shop without the worry", then three ways in: "I have a code" (`/checkout?mode=code`), "Buy checks" (`/checkout`) and "I already have a key" (how to sign the extension in). Static, no script, the site's design in light and dark
* **"Top up my key" with the key filled in.** `/checkout?mode=topup&key_id=<key ID>` opens the top-up tab showing "Topping up key abcdefghij · use another key", ready to pay. Only the 10-letter public key ID goes in the link, never the key. `/check`'s "Buy checks" and, out of checks, "Pay by card" link there for someone signed in with a key (they used to open the tab that makes a new key; "Pay with crypto" opens the crypto tab); the extension (0.11.0) does the same
* **Service providers: verdicts that tell rogue traders from real firms (behind `UNFRET_EXPANSION_CLASSES`).** Measured on the labelled corpus (replay, with URLs): on **real** archived sites (95 pages of 20 ACM-named Dutch locksmith and plumber lead sites, 166 real firms) "some" or "many warning signs" now covers 83 of the 95 rogue pages (was 9) and 19 of the 20 sites (was 2), still with no warning on any of the 166 firms; on platform profiles (279 synthetic) every scam profile got "a few things to check" like every honest one, now 136 of 150 get a warning and all 129 established profiles "looks fine" (ROC AUC 0.5 → 1.0). New derived signals, no register lookups: a site named after nothing but a trade and a town the page says it works in (`zwolle-slotenmakers.nl`, `loodgieters.nl`) that doesn't say which company it is; the page saying its tradesperson "isn't necessarily based in" the town; only national phone numbers (085/088, 0800, 0900, US toll-free) on a page about a town or with a Dutch number rented anywhere; an address in another town than the one the page is about; company details "on request"; another unrelated site giving the same postal address (the fingerprint store, twice or more); and on a platform a profile without a track record (under six months, under five reviews) and a low rating over ten or more reviews. "Some warning signs" for the anonymous local site (a trade-and-town name or only national numbers, with no KvK number and no street address, or in the US no street address, licence number or legal name) and for a profile without a track record that makes emergency, call-out, payment or pricing promises; "many warning signs" when the not-local statement comes with another mark of a call centre. Copy in `copy/en.json`, factual and about the page
* **Platform profiles read as the platforms write them**: "4.5 ★ uit 160 beoordelingen" was read as a rating of 1 from 60 reviews (the rating is no longer the first digit of the count); "★ (350 reviews)", "4.9 ★★★★★ (143)", "312 verified reviews", "Years in Business: 15", "Responds within about 2 hours", "Reageert meestal binnen 2 uur", "356 klussen via Werkspot" and "KvK-nummer gecontroleerd" are read; "No reviews yet" / "Nog geen beoordelingen" counts as zero reviews. **HomeGuide** joins the platform table (`PageFacts.platform` `homeguide`; a pro's profile `/<state>/<city>/<trade>/<pro>` is a `service_listing`), with Houzz's "Best of Houzz" and "Verified License" badges. Houzz `/professionals/` pages answer a server with Fastly's "Client Challenge", now recognised as a blocked page (`PAGE_BLOCKED`, check it with the extension) instead of being judged as an empty profile
* **`page_type` in the `/v1/analyze` response** (and the stream's `result`), the same value the stream's classify step carries, so a client of the plain endpoint knows which kind of page was checked

### Changed

* **The intro-code daily cap is an emergency brake, off by default**: codes already have their own max uses, so `UNFRET_INTRO_DAILY_CHECKS_CAP` (was 250) now applies only when set (0 still pauses every code). `make codes list` says "no daily cap" when it's off, and `/v1/admin/codes` returns `today.cap: null`
* **The product corpus is less lopsided; the scorer stays as shipped.** The labelled storefronts were 92.5% scams when US and 19.6% elsewhere, and their scams came mostly from one dataset, so "a US shop" and "this source" predicted the label by themselves. Two new collectors (`make balance`): `evals.sources.us_shops` takes archived product pages of long-established US shops (Wikidata and OpenStreetMap seeds, Internet Archive captures 2021–mid 2025 of shops first archived at least five years earlier, US-market product pages only, Shopify capped at 40%), `evals.sources.coi_shops` the shops on the Czech Trade Inspection Authority's open-data list of risky e-shops, captured within the period of the warning. The archive's redirects find the captures (`wayback.fetch_closest`, `earliest_capture`), since its index took 40 s a query. Both datasets are strict in `evals.second_opinion` (`STRICT_DATASETS`, `--dataset`): a page keeps its label only when the labeller confidently agrees. 168 of 234 US pages and 158 of 200 ČOI pages were kept (1,108 new recorded LLM responses). Each origin dataset is now its own split stratum, which moved no existing page between train and test. The leakage test adds the label AUC of the source or dataset alone: "a US shop" now predicts the label with AUC 0.654 (was 0.866), the source alone 0.771 (was 0.844). A retrain with the constrained procedure is better on US shops (TEST AUC 0.897 vs 0.862, F1 at <50 0.845 vs 0.811, 9 vs 10 legit warned of 62) and overall by AUC (0.906 vs 0.896) and Brier (0.124 vs 0.135), but warns about more legit pages (37 vs 28 of 220, all of the increase on non-US shops) at lower precision (0.840 vs 0.863), so `model.json` and `model-quick.json` are not replaced. `looks_like_shop` reads Czech prices and carts

## [0.11.1](https://github.com/kroshtan/unfret_backend/compare/0.11.0...0.11.1) (2026-11-16)

### Bug fixes

* Fewer false warnings on service companies' sites, found by checking real sites on dev: a street address written out in the footer or contact block (several branches, "12111 Menchaca Rd Austin, Texas 78748", "Tingietersweg 129 2031 ER Haarlem") now counts, so an established firm with many branch pages is no longer "pages for many towns, no address"; a licence number with a dot ("License #MP.00188386") counts as shown; and the payment and call-out checks no longer read the customers' testimonials ("no call-out fee, he was there in 20 minutes" is a customer's story, not the company's terms). On a private seller's ad, "bought abroad" is no longer read as "the seller is abroad"

### Features

* **The country checkout uses is shown and can be changed.** The card currency and the iDEAL | Wero button no longer change silently with the visitor's location. "Buy checks" and "Top up my key" now say "Paying from: Netherlands (change)" above the pay buttons (Cloudflare's country hint, or "Choose your country" without one); "change" opens a country list, and the chosen country decides the card prices (euros in the euro area, dollars elsewhere) and whether a local method's button shows (Netherlands: "Pay €5.50 with iDEAL | Wero"). The choice lives only in the page (not stored) and also starts the crypto tab's VAT country. The home page's price tiles say why they are in euros ("Card prices in euros for the Netherlands · change at checkout"), and the privacy page explains where the country comes from and that it is never stored. API: `/v1/pricing` adds `euro_area` (the countries priced in euros) and `local_payment_methods` (`{country: {id, label, currency}}`); `card_currency` and `local_payment_method` stay, as the values for the suggested country
* **"Pay with iDEAL | Wero" as its own button for Dutch visitors.** Polar shows iDEAL | Wero only when the buyer's billing country is the Netherlands, and with no country it shows cards only, so Dutch buyers rarely saw it. `/checkout` now gives Dutch visitors two buttons in "Buy checks" and "Top up my key": "Pay €5.50 with iDEAL | Wero" (first) and "Pay €5.50 by card", priced for the selected pack; it replaces the single "Pay … by card or iDEAL | Wero" label. Everyone else keeps the one card button. The Wero checkout is a EUR checkout with `customer_billing_address: {"country": "NL"}` prefilled; metadata, claim, crediting and refunds are unchanged. Table-driven so more countries can follow with one entry each (`unfret.credits.local_methods.LOCAL_METHODS`, after checking at Polar that the method really shows for that country). API: `/v1/pricing` adds `local_payment_method` (`{id, label, currency}` or `null`); `POST /v1/credits/fiat-checkout` takes an optional `payment_method` (`card` | `wero`; `wero` is a 400 while euro prices are off or with `currency: "usd"`) and answers with the checkout's `payment_method` (`card` when Polar refused the euro checkout and the dollar one was made instead).

### Changed

* **dev.unfret.net runs with the new page classes on** (`UNFRET_EXPANSION_CLASSES: "true"` in `config/deploy.dev.yml`), so peer-to-peer ads and service providers get their own checks and verdicts there; production keeps them off
* **Scorer training (`evals.train`) guards against learning the corpus instead of shops; the shipped scorers are unchanged.** A retrain on today's labels and features had looked much better (TEST AUC 0.951–0.953 against the shipped 0.908) only through a leak: two columns set on one single training page (`listing.seller_not_brand`, `us_identity.mailbox_only`) got coefficients of +68 and −68, and because a column's never-measured pages train at its mean, the pair rebuilt an indicator of "a US shop" (`us_identity` applies), which alone separates the corpus's storefronts with AUC 0.866 (92.5% of its US storefronts are scams, 19.6% of the others). The fit now keeps each coefficient on the side of zero its feature can mean (`FEATURE_SIGNS`: a timer, hidden characters or fee wording never make a page safer, a named company or an imprint never makes it riskier), gives no weight to a feature seen on fewer than five training pages, and picks the L2 strength by the held-out balanced log loss (a sign-bounded L-BFGS fit instead of `LogisticRegressionCV` by AUC). The largest coefficient is now 1.80 (`listing.discount_pct`). A **source-prediction leakage test** runs with every training and goes into the report: how well the features tell the corpus sources apart within one label (legit live vs archived: AUC 0.70; scam dataset vs archived: 0.83, mostly `listing.is_shopify` and `eu_registry.withdrawal_right`), the label AUC of each skill merely applying (`us_identity` 0.866), and the scorer's TEST AUC within the one source that holds both labels (archived shops: 0.900; the shipped model 0.913). Without the leak the retrained variant C is not better than the shipped model on TEST (AUC 0.898 vs 0.908, precision at <50 0.867 vs 0.877, recall 0.753 vs 0.747, F1 0.806 vs 0.807, Brier 0.129 vs 0.127, legit pages warned about 22 vs 20 of 170), and the quick model retrained the same way is worse (AUC 0.664 vs 0.739), so neither `model.json` nor `model-quick.json` is replaced

## [0.11.0](https://github.com/kroshtan/unfret_backend/compare/0.10.5...0.11.0) (2026-11-15)

### Features

* **Card payments in euros, with iDEAL | Wero for Dutch buyers.** Visitors from the euro area (Cloudflare's country hint; the 21 euro countries) see and pay the card prices in euros: €5.50 / €10.00 / €19.00 for 25 / 50 / 100 checks (`UNFRET_CARD_PRICES_EUR`, one per pack, before VAT like the dollar prices; empty: dollars for everyone). Their Polar checkout is in EUR, which is what makes Polar offer iDEAL | Wero in the Netherlands, and for Dutch visitors the button reads "Pay €5.50 by card or iDEAL | Wero". Everyone else stays on dollars; `POST /v1/credits/fiat-checkout` takes an optional `currency` (`usd` | `eur`, which the checkout page sends) and answers with the checkout's `currency`. A euro order credits the same checks and invites as the dollar pack, only at exactly the pack's euro price; refunds and lost disputes take credits back pro rata as for dollars; other currencies stay refused. `/v1/pricing` adds `price_eur`/`price_eur_cents` per pack, `card_currency`, `fiat.currencies` and `fiat.min_eur_cents`; the home page's price tiles show euros to euro-area visitors too. Migration 21 adds `fiat_payments.currency` (`usd` for earlier orders). Each Polar product needs a EUR price equal to its pack's; until it has one, a euro checkout falls back to the dollar one rather than failing
* **Foundation for new kinds of pages, behind `UNFRET_EXPANSION_CLASSES` (default off).** Three page types join `aggregate_listing` and `storefront`: `p2p_listing` (a private seller's ad on Marktplaats, 2dehands, Vinted, Craigslist, Facebook Marketplace, or a private seller on eBay), `service_listing` (a service provider's profile on Werkspot, Thumbtack, Angi, HomeAdvisor, Checkatrade, …) and `service_site` (a service company's own website). Classification stays rules first: a host and path table of known platforms settles their listing and profile pages without the LLM (an eBay listing whose seller the page labels a business stays a marketplace listing), their other pages go to the LLM instead of counting as a shop, structured data naming a trade (`Plumber`, `Locksmith`, …) makes a service site, and the LLM's prompt names the new types. With the flag off, classification is exactly as before (same rules, same prompt) and such pages are treated as they always were
* **One LangGraph subgraph per page class** behind the shared preprocess and classify steps: product (today's pipeline: cheap skills, triage, reverse image, judge), p2p and service. The new classes' judge is an interim one: never "looks fine", "a few things to check" (or "some warning signs" when a skill found something serious), with a headline that says the checks are new; the class-specific judges replace it. Existing skills now declare the new classes where they clearly apply (content and injection everywhere, reverse image when asked for; domain age, EU registry, US identity, shop links and dark patterns on service sites). `POST /v1/analyze/stream` streams every class's skill steps
* **Retries on the nodes that call the LLM or fetch outside data**, with LangGraph's own RetryPolicy: a dropped connection, a provider 5xx or a rate limit gets `UNFRET_GRAPH_RETRY_ATTEMPTS` attempts (default 2) before a skill counts as unavailable. langgraph, langchain-core and langchain-openai are pinned to their minor release, and LangSmith tracing is forced off (no hosted LangChain service)
* **Business facts in `PageFacts`** (all optional): public product IDs (GTIN/EAN, MPN, ASIN), payment methods mentioned, published phone numbers (typed: mobile, local, national, toll-free, premium for NL and US) and e-mail addresses (own domain, webmail), addresses, "since 1998" claims, business name and legal form, KvK numbers, US licence numbers with their state, certification, pricing-term and response-time snippets, cities served, same-site links, Organization/LocalBusiness JSON-LD; and, for the platform extractors to fill, `seller_profile` (member since, rating, badges, jobs, response rate: never a name) and `listing` (a peer-to-peer ad's condition, delivery, payment protection, contact methods and payment requests). Contacts and addresses come only from what the business publishes (structured data, `tel:`/`mailto:` links, the footer, contact, legal and imprint sections), never from forms, account menus, checkout, billing or delivery areas. `PageFacts.platform` recognises the peer-to-peer and service platforms; on a peer-to-peer platform the seller's name is dropped (also from the offer's structured data), and only product IDs and payment methods are read as business facts there

* **Product-page upgrades: seven new checks, reasons and positives for shoppers; scores unchanged.** Each reports new features that the shipped scorer ignores until it is retrained (the corpus replay scores every page exactly as before), and reaches the shopper as a reason or positive only on concrete evidence:
  * **Payment methods** (`payment_methods`, storefronts): only payments that can't be reversed (bank transfer, crypto, Western Union, MoneyGram) and no card, PayPal, iDEAL, Klarna or other protected method in the text, logo alt texts or a payment provider's script → "Only payments you can't get back" (high); Shopify shops and gift cards alone never. Protected methods → positive "Payment with buyer protection". On the corpus it fires on 11 pages, all scams
  * **Claims vs facts**: "since 1998" / "founded 20 years ago" about the shop itself on a domain younger than a year by both its registration and its first certificate (`domain_age`) → "Says it's long-established, but the site is new"; "a Dutch company", "family business in Amsterdam" while every address given is in another country, and "visit our showroom" with no address, postcode or phone anywhere (`claims`) → "Not where it says it is", "Mentions a store, gives no address". The evidence quotes the claim and states the fact
  * **Price vs market** (`market_price`): a product with a barcode at 40% or less of the median price at least three other shops charged for it in the last 90 days, from a new anonymous store (migration 18, `market_prices`: SHA-256 of the barcode and of the shop's domain, the day and the price; 90 days) → "Far below the usual price"
  * **Cross-shop reviews** (`review_copies`): the same review texts on other shops, from a new review fingerprint store (migration 18, `review_fingerprints`: SHA-256 of the normalised text and of the shop's domain, first and last day; no text, reviewer or URL; 90 days) → "Reviews copied from other shops", for an unknown brand with other resale signs only
  * **Shared addresses** (`shop_links.shared_address_shops`): the shop's postal address, normalised (a Dutch one as postcode and house number) and stored as a keyed hash like contacts (180 days), counted on other unrelated shops; never used to link shops. Five or more → "Address shared by many shops" (low). `POST /v1/admin/contacts/forget` takes `kind: "address"`
  * **Brand web presence** (`brand_presence`): the brand on Wikidata (a business or brand item) and its own `.com`/`.nl` in RDAP, cached as store-level facts. Wikidata also gives the "Known brand" positive; no presence anywhere → "A brand with no presence of its own", on marketplace listings with other white-label signs only
  * **EU Safety Gate** (`safety_gate`): the product in the EU's alerts on dangerous products, by barcode or by brand and whole model number, from a vendored index of the Commission's open data (CC0; `make safety-gate`, checked monthly by the "Vendored data" workflow) → "On the EU list of dangerous products" with the alert's reference, date, risk and link
* The privacy page describes the new stores (prices across shops, review fingerprints, hashed postal addresses) and the Wikidata lookup
* **Service providers, behind `UNFRET_EXPANSION_CLASSES` (default off): a full verdict for a service company's own site (`service_site`) and a provider's platform profile (`service_listing`), for the Netherlands and the US.** No register is looked up (no KvK API, Companies House or state licence boards): the signals are derived from the page, the shop fingerprint store and the photo index, plus VIES for a VAT number. New skills: `service_identity` (NL: KvK number shown and eight digits, VAT number, company name, legal form, street address; US: company name, street address, and "says licensed but shows no licence number"; two different company names on one site), `doorway_pages` (landing pages for five or more towns, "Loodgieter Utrecht" or "Plumber Austin", with no street address and often only a central number), `service_terms` (payment in full or a deposit of half or more before the work, cash only, a call-out "from €0/$0" or next to nothing, a price set only on the doorstep, prices only on request, "24/7, there in 20 minutes", a premium-rate 0900/1-900 number; a written quote or fixed price as the positive), `testimonials` (copies and templates with a town or name swapped, all 5 stars, repeated or placeholder names, dates within a week; on a platform, its reviews) and `platform_profile` (member since, jobs, rating and count, badges, response rate). `shop_links` now records service sites like shops and links them on their published phone numbers (national formats too) and their e-mail domain (not webmail), hashed like other contacts (migration 19), so one call centre behind many "local" brands shows up; its findings speak of sites. The service triage runs the photo search (on the first photo that isn't a logo) when the cheap skills found something it would confirm. The judge's hand-written rules (`graph/services.py`): "Many warning signs" for doorway pages plus links to other sites, a premium-rate number plus payment up front or cash only, copied photos plus doorway pages, links or a brand-new site, or three serious signals; "Some warning signs" for one serious or two medium ones; "Looks fine" only with an established domain, a complete identity, a street address, no doorway pattern and no upfront or cash-only terms (on a platform: two years and twenty reviews averaging four stars); "A few things to check" otherwise, and whenever all there is is something missing. Copy in `copy/en.json` (factual, about a business, never "scam"); the headline is the catalogue's template, no LLM. Service results carry no share token
* **Testimonials and platform profiles in the page facts.** `PageFacts.testimonials` holds `{text, name, rating, posted}` from the company's structured data (its `review`s) or, failing that, elements marked as one testimonial or review (and Review microdata), never from forms or account areas, and not on a product page (its reviews are in `reviews`); the name only as the site prints it. On Werkspot, Thumbtack, Angi and the other service platforms, `seller_profile` (with the new `years_in_business`) is read from the profile's structured data and the platform's wording outside the visitor's areas, and the platform's reviews go into `reviews` without names
* **Peer-to-peer ads get their own checks and a full verdict (still behind `UNFRET_EXPANSION_CLASSES`, default off).** Platform extractors for Marktplaats, 2dehands, eBay, Vinted, Craigslist and Facebook Marketplace fill `listing` (price handling, condition, category, listing date, location, delivery, platform payment protection, the contact methods and payment requests the ad text mentions, and the ad's own text as `listing.description`) and `seller_profile` (seller type, member since, rating and count, badges, other ads, reply time; never the name), from a few page areas matched by wording in Dutch, English, German and French. Four new skills: `seller_profile` (new account, no or low ratings, many ads on a young account, slow replies), `off_platform` (WhatsApp, phone or e-mail in the ad, bank transfer, gift cards, crypto, payment apps, deposits, "shipping only", "I'm abroad", refusing the platform's payment; quoted from the ad, rules first, with the content read's own judgement for ads), `price_outlier` (the same product new from the price store, else conservative floors for the goods bait ads use most and for rentals) and `duplicate_ads` (the same ad text or phone number in other ads of the last 90 days). The photo check runs for every ad with a photo and compares it with other ads too. The verdict comes from cautious hand-written rules (`unfret.shopper_p2p`): "Looks fine" only with concrete positives and nothing worrying, "many warning signs" only for strong combinations, plain-English reasons and positives in `copy/en.json`
* **The ad store** (migration 20, `unfret.ad_store`): per ad only a simhash of its words, the platform, a hash of the listing and the day; contact details written in an ad only as a keyed hash; kept 90 days, a contact removable with `POST /v1/admin/contacts/forget`. Photos of ads in the image index are kept 90 days (shops' 400) and never match a shop's photo. An ad naming a barcode is compared with the shop prices in `market_prices` (ads are never recorded there)
* The privacy statement says what a check reads on a private seller's ad (never the seller's name) and what the ad fingerprints keep

### Changed

* Pages on the recognised peer-to-peer and service platforms (eBay among them) are never recorded or looked up in the shop fingerprint store as a web shop, like Amazon's

* **Unfret is on Firefox too.** The home page (hero and closing section) and `/extension` now offer "Add to Chrome" and "Add to Firefox" side by side, with "Check a link instead" as the quieter option; `/extension` says which browsers each store serves (Chrome Web Store: Chrome, Brave, Edge, Vivaldi, Opera; Firefox Add-ons: Firefox) and no longer says Firefox is on its way. The Firefox link comes from `UNFRET_FIREFOX_STORE_URL` (default the Unfret listing on addons.mozilla.org), filled in like the Chrome one

### Development

* **Automatic labels for the new page classes** (`p2p_listing`, `service_site`, `service_listing`), so their verdicts can be measured and later trained, without hand labelling. New collectors in `evals/sources/`: `patterns` (scam and normal patterns, each tied to the public pages that document it: Fraudehelpdesk, the Marktplaats safety centre, ACM, Consumentenbond, Kassa, FTC; fetched with robots.txt respected to confirm them, only the verdict is kept), `p2p_ads` (synthetic ads for Marktplaats, 2dehands, eBay private sellers, Vinted, Craigslist and Facebook Marketplace built from the confirmed patterns, since those platforms' robots.txt or terms forbid collecting real ads; never a seller's name), `service_pages` (synthetic service sites and Werkspot/Thumbtack profiles, NL and US), `acm_traders` (the rogue locksmith and plumber sites named in ACM's KeyService, Allfree and Leadle decisions, from the Internet Archive) and `osm_trades` (trade businesses on OpenStreetMap whose domain the Internet Archive has seen since before 2015, their 2020 home page). Synthetic pages say so in `source` and `notes`. `make new-classes` runs them all
* The second opinion has a rubric per new class and is strict there: a page keeps its label only when the labeller confidently agrees, anything else drops the label with the reason in `notes` (`reports/<class>/second_opinion.json` counts kept and dropped pages); nothing of theirs is queued for a human. `--class` limits a run to one class
* `evals.run --class p2p_listing service_site …` scores the new classes with `UNFRET_EXPANSION_CLASSES` on and reports metrics per class under `reports/<classes>/`. Product runs, metrics, reports, training (`evals.train`, `evals.markets`, `evals.us_market`) and the product train/test split only ever see product pages; the new classes have their own split strata

## [0.10.5](https://github.com/kroshtan/unfret_backend/compare/0.10.4...0.10.5) (2026-11-15)

### Bug fixes

* Hidden buttons stayed visible: the new button style (`display: inline-flex`) beat the `hidden` attribute, so checkout showed "Pay in your wallet app" above a card or code result. `[hidden]` now always hides

### Changed

* **Buy checks is four short paths instead of one long form.** Tabs: **Buy checks** (pick a pack, one "Pay $6.00 by card" button: the key is made just before the card checkout and shown after paying, with Copy buttons and how to use it), **I have a code** (one field and "Get my free checks": a new key is made and the invite or intro code redeemed in one click), **Top up my key** (paste the key, pay by card; "Lost your key?" with the recovery code lives here) and **Pay with crypto** (the wallet/key, SOL/USDC, country, wallet and QR flow as before). Before, a new buyer had to make a key, save two codes and tick a box before "Pay by card" even turned on, and a code took six steps. A key made on the page waits in the browser until its owner confirms saving it (so the card provider's round trip or a closed tab can't lose it) and signs in `/check` if nothing else is. `?mode=new|code|topup|crypto` picks a tab; `?code=` opens the code tab, `?for=wallet` (or a wallet signed in) the crypto tab

### Bug fixes

* **Pages always get the stylesheet and scripts of their own build**: every page now names its static files under a folder for the running commit (`/static/v-<commit>/site.css`), which the static server ignores when it finds the file, so each deploy uses addresses no cache has seen. Cloudflare overrides the `no-cache` header from 0.10.4 (a Cache Rule or Browser Cache TTL keeps `/static/` for 4 hours), and 0.10.4's new price tiles came out with 0.10.3's styles. Files under a build folder are served as immutable; the old addresses still work and are revalidated

## [0.10.4](https://github.com/kroshtan/unfret_backend/compare/0.10.3...0.10.4) (2026-11-15)

### Changed

* Intro codes give at most 250 free checks a UTC day across all codes (`UNFRET_INTRO_DAILY_CHECKS_CAP`, was 100): 25 people a day at 10 checks each

### Changed

* The home page's price tiles are links: each opens checkout with that pack selected (`/checkout?checks=25`), with a "Choose →" line and a hover state

### Bug fixes

* **A deploy no longer shows a new page with an old stylesheet**: files under `/static/` are now served with `Cache-Control: no-cache`, so Cloudflare and browsers check with the server before reusing them (an unchanged file is still reused after a quick ETag check). Before, Cloudflare kept them for up to 4 hours, and 0.10.3's new home page came out with 0.10.2's styles

## [0.10.3](https://github.com/kroshtan/unfret_backend/compare/0.10.2...0.10.3) (2026-11-15)

### Changed

* **A fresh, calmer website.** One design for every page (`site.css` rewritten: mint-tinted surfaces, deep green ink, soft result tones instead of alarm colours, light and dark, phone first, still system fonts under the same strict CSP), with a shared header (Check a link · Buy checks · Sign in · Get Unfret) and footer on every page. The home page is new: "Shop without the worry", the product drawn in HTML (a shop page with Unfret's "Looks fine" answer, no images), how it works in three steps, what Unfret looks at for you, live pack prices from `/v1/pricing` (card first, crypto as the discount), an intro-code box that opens checkout with the code filled in, privacy promises, "Checked by us recently", and a section for developers and agents (new `home.js`; the home page now gets the store link from `UNFRET_CHROME_STORE_URL` like `/extension`). `/extension` shows the answer and how to get started after installing; checkout's "Pay by card" is the primary button with "Or with crypto" below it

## [0.10.2](https://github.com/kroshtan/unfret_backend/compare/0.10.1...0.10.2) (2026-11-14)

### Bug fixes

* **A "Looks fine" result with a note no longer contradicts itself**: it showed "No warning signs: Nothing suspicious found" (the fallback for a reliable page with no positives) right next to its note, e.g. "Hard-to-believe claims". That fallback now appears only when there is nothing to note, and the template headline names the note ("Looks fine, but one thing to note: hard-to-believe claims.") instead of "Nothing worrying stood out on this page."

### Development

* The evals find the private corpus next to this checkout (`../unfret-corpus`) instead of at a fixed `~/repos/unfret-corpus`; `UNFRET_CORPUS_DIR` still overrides it. `.gitignore` also covers `venv/`, `node_modules/` and `coverage/`

### Features

* **Intro codes**: named codes per channel (`FRIENDS`, `DEV`, one per newsletter) worth 5 checks each to a new account, usable a set number of times, redeemed wherever invites are ("Have an invite or intro code?" on checkout, sign-in and /check). Same rule as an invite: new accounts only, one invite or code per account, the same `invite_redeemed` flag and never which code. All codes together give at most `UNFRET_INTRO_DAILY_CHECKS_CAP` checks a UTC day (default 100; then "back tomorrow"). The operator makes and watches them with `make codes` (`list`, `create CODE --uses N`, `off`, `on`, `add CODE N`, `link CODE`), and the list counts accounts that came through an invite or code, how many of those bought, and organic buyers (new `wallets.purchased` flag; card buyers backfilled, earlier crypto buyers can't be). Share links: `unfret.net/key?code=FRIENDS` opens checkout for a new key with the code filled in

### Changed

* Card and API keys come first across the site: `/check` lists "Use an API key" above "Solana wallet" and names the key first for invites and intro codes, and the home page says "pay by card, or a little less with crypto" and points invites and intro codes to a new API key at checkout first
* `/checkout` puts the API key first and picks it by default (a wallet when the link says `?for=wallet` or a wallet is signed in on the page), and "Pay by card" comes first under "3. Pay", above the crypto options ("Or with crypto"); the card option hides while a crypto payment is under way

## [0.10.1](https://github.com/kroshtan/unfret_backend/compare/0.10.0...0.10.1) (2026-11-14)

### Bug fixes

* **unfret-mcp 0.1.1**: a paid check whose analysis failed reported `status: "ok"` with `ok: false`; it is now `status: "refunded"`, and `ok` always means a verdict

### Changed

* A paid check whose analysis fails now logs where it failed (`where`: our own innermost frames and the frame that raised, as file:line:function) and, for an LLM provider error, its status, code, type and message with URLs removed; never the exception's own message, which can carry the analysed URL

## [0.10.0](https://github.com/kroshtan/unfret_backend/compare/0.9.3...0.10.0) (2026-11-12)

### Features

* **The MCP server is ready for publishing** as `unfret-mcp` on PyPI and `net.unfret/mcp` in the official MCP Registry (`mcp/server.json`, an `mcp-name` marker in its README, PyPI metadata, `py.typed`, its own `mcp/CHANGELOG.md`), released by the new manual workflow "Publish MCP server" (`.forgejo/workflows/publish-mcp.yaml`): it refuses unless CI passed on main's newest commit and the versions agree, builds the package, smoke-tests it in a clean environment, publishes to PyPI (`PYPI_TOKEN`) and then to the registry with DNS authentication on unfret.net (`MCP_REGISTRY_KEY`), and tags `mcp-v<version>`; each publish step skips a version that is already out

### Changed

* **The MCP server defaults to mainnet** (`UNFRET_MCP_NETWORK=solana-mainnet`), matching https://unfret.net, its default API; devnet is for `UNFRET_API_URL=https://dev.unfret.net`. An unknown network is refused at start, and a payment offer on the wrong network names the setting to fix
* The README's status note describes the live service instead of "prototype, not maintained for production use", and its License section says what is open (all code, the trained scorers) and what isn't (the training corpus, the image seed)
* **`/extension` points to the Chrome Web Store listing** (`UNFRET_CHROME_STORE_URL`, default the Unfret listing): one "Get Unfret from the Chrome Web Store" link, for every Chromium browser, plus the link checker for phones. The self-hosted install (browser-policy commands, CRX download, ungoogled-chromium and developer-mode instructions) is no longer offered; `updates.xml` and its release files are still served for copies already installed by policy, and Unfret Dev's channel is unchanged

### Removed

* Kamal no longer routes the old names (`unfret.kroshtan.com`, `dev.unfret.kroshtan.com`): the forge's Caddy redirects them to unfret.net and dev.unfret.net (308, any path and method)

### ⚠ BREAKING CHANGES

* **Unfret moves to unfret.net**: production is https://unfret.net and dev https://dev.unfret.net. `UNFRET_PUBLIC_BASE_URL` and `UNFRET_SIWS_DOMAIN` follow (sign-in messages name `unfret.net`, so sessions signed for the old name no longer verify: sign in again), as do the settings' defaults, the MCP server's default `UNFRET_API_URL`, the e2e sweep's target and the production gate. Kamal still routes the old names (`unfret.kroshtan.com`, `dev.unfret.kroshtan.com`) to the same containers until the forge's Caddy redirects them to the new ones; then they are removed here. Polar's webhook moves to `https://unfret.net/v1/webhooks/fiat`

## [0.9.3](https://github.com/kroshtan/unfret_backend/compare/0.9.2...0.9.3) (2026-11-10)

### Changed

* The privacy page reads better: plain section titles ("What a check sends", "What we keep", "For shop owners", "Reporting a wrong result"), card payments and shop owners as their own items, shorter sentences. Same content

## [0.9.2](https://github.com/kroshtan/unfret_backend/compare/0.9.1...0.9.2) (2026-11-10)

### Bug fixes

* The privacy page still described card payments as "once available" without naming the provider: it now names Polar as merchant of record (payment details, e-mail, country, VAT and receipt, under its own policy) and says Polar gets the pack and the key's public ID
* `/connect` is for wallets only and said nothing to someone holding an API key (for instance after paying by card): it now points them to `/check`, "Use an API key", which also shows the key's balance
* `/checkout`: "Pay by card" did nothing when clicked without a usable API key (none entered, or a new key whose "I've saved both" box wasn't ticked): it stayed enabled, silently returned, and with an empty key field showed no message. It is now disabled until a key is ready, and the key field says "Enter your API key or its ID, or create a new key, to pay."

## [0.9.1](https://github.com/kroshtan/unfret_backend/compare/0.9.0...0.9.1) (2026-11-10)

### Features

* **Card payments in production**: the deploy-production workflow passes the optional repo secrets `PROD_POLAR_ACCESS_TOKEN`, `PROD_POLAR_PRODUCTS` and `PROD_FIAT_WEBHOOK_SECRET` (all three or none, else it refuses) to the app, with `UNFRET_POLAR_ENVIRONMENT` fixed to `production` in `config/deploy.production.yml`. Without them card top-ups stay off, as before

### Bug fixes

* **A Polar order is credited only by the site that made its checkout.** Dev and production share one Polar organisation, so each receives the other's order webhooks; an order without our checkout record was credited to the `key:<id>` in its metadata, which on the other site names no key, creating a balance nobody holds and a payment row for someone else's order. Checkouts now carry the site's address (`UNFRET_PUBLIC_BASE_URL`) in their metadata, and an order for another site answers `{"status": "other_site"}` and changes nothing

### Removed

* The last of the rename's one-time machinery: the deploy jobs no longer run `free-host.sh` or `adopt-db.sh` (both scripts and the cutover runbook are gone; the services and databases from before the rename are removed from the server), and `/extension`'s install command no longer deletes a `veridex.json` policy file. The connect page's message types keep their names until the extensions in use understand the new ones

## [0.9.0](https://github.com/kroshtan/unfret_backend/compare/0.8.0...0.9.0) (2026-11-10)

### Features

* **Share a result** (migration 16, `unfret.shares`): every assessed `POST /v1/analyze[/stream]` result carries a `share_token`, an HMAC over the product address (without fragment, credentials and tracking parameters), a hash of the result as a share shows it, whether `checkout_content` was sent, the product title and an expiry (7 days), naming no account. `POST /v1/shares/preview` shows exactly what would be public and `POST /v1/shares` stores it (`{id, link: "/r/<id>", delete_code, expires_at}`), both sent without `Authorization` (refused with `AUTHORIZATION_NOT_ALLOWED`); the token must match the url and result (`BAD_SHARE_TOKEN`, `SHARE_TOKEN_EXPIRED`), and a check that included the checkout page is never shared (`CHECKOUT_NOT_SHAREABLE`). Public: the showcase's wording (no score, never "scam" or "fraud") without the page's own words (quoting details and headlines left out, flags without evidence), title, shop, product link and the day of the check. Table `shared_results`: no account, wallet, IP, time of day or view count; the delete code only as a SHA-256 hash; expires after 90 days (`UNFRET_SHARE_DAYS`, deleted by the hourly housekeeping). 20 shares per visitor network per day (`UNFRET_SHARES_PER_VISITOR_PER_DAY`, in memory) and `UNFRET_SHARES_DAILY_CAP` (1000). `GET /v1/shares/{id}` and the page `/r/{id}` (the showcase renderer: "Checked by an Unfret user on …; the page may have changed", a nofollow product link, `X-Robots-Tag: noindex` and a robots meta tag); `DELETE /v1/shares/{id}` with `X-Delete-Code`; `POST /v1/shares/{id}/object` hides a share at once for review via `GET /v1/admin/shares`, `POST /v1/admin/shares/{id}/unhide` and `DELETE /v1/admin/shares/{id}`. CORS allows `DELETE` and `X-Delete-Code`. `/check` gains "Share this result": a preview with "Anyone with the link sees this verdict and the product link. It never says who checked.", then the phone's share sheet or the clipboard, and the delete code shown once. The privacy page, `llms.txt`, the README and the API contract describe it
* Result pages fill their template in one pass, so a title can't bring in a placeholder of its own
* **Invites** (migration 15, `unfret.credits.invites`): every credited pack, with crypto or by card, comes with invite codes to give away, one per 25 checks (25 → 1, 50 → 2, 100 → 4), each worth 3 checks, so the packs bring 28, 56 and 112 checks. `/v1/pricing` adds `invites` per pack (`count`, `checks_each`, `checks`) and the pack labels say "comes with 1 invite of 3 checks to give away". Redeem with `POST /v1/invites/redeem` `{code}` and the account's own sign-in (wallet session or API key): only for an account that never had any credit (a new wallet, a key never topped up), once per account, each code once; 3 checks. Storage: only each code's SHA-256, the day issued and the day redeemed (no buyer, redeemer or IP), and `wallets.invite_redeemed`. **Shown once**: `purchase-tx`, the QR code (`X-Unfret-Claim`) and `fiat-checkout` hand the buyer's page a random claim token (stored hashed, never on chain or sent to Polar); the codes are made in the crediting transaction and kept with the quote or card checkout until the first status request carrying the token (`GET /v1/credits/quotes/{id}`, new `GET /v1/credits/fiat-checkouts/{id}`) takes them and wipes them in one statement; uncollected card codes are wiped after 7 days. A gift, not a sale: no VAT record, no `crypto_sales` or fiat revenue, a `credits_granted kind=invite` log line; `GET /v1/admin/invites` counts those outstanding. `/checkout` shows the codes with Copy and "Give this to someone who hasn't tried Unfret: it adds 3 checks to a new wallet or a new API key." on the "Payment received" panel (card payments too, back from Polar), keeps pending claims in localStorage for three days, and offers "Have an invite?" for a new API key; `/connect` (after a same-browser sign-in) and `/check` (signed in) offer it too. The home and checkout pages mention the invites, and the privacy page describes them. CORS allows `X-Unfret-Claim`
* **Production deploys are gated on an end-to-end sweep of dev** (`tests/e2e/test_dev_sweep.py`, `make e2e`): after "Check the release", the deploy-production workflow waits for dev to report the release's commit, then runs the sweep against it with real infrastructure on devnet (API keys, credit analyses and every free error path, wallet sign-in, x402 with the MCP client in USDC and wSOL with replay and refusals, credit packs in USDC and by Solana Pay reference alone, card-top-up webhooks against live Polar without a real order, the showcase, the operator endpoints, and no checked URL left in dev's logs or database). Nothing is tagged or deployed unless it passes. It refuses to run against anything that isn't devnet, checks the payer is funded first, and leaves the e2e key and wallet where they started. New repo secrets `DEV_E2E_PAYER_KEY` and `DEV_E2E_KEY` (README, "End-to-end sweep")
* **The vendored EU VAT rates and Cloudflare ranges are checked monthly in CI** (`.forgejo/workflows/vat-rates.yaml`, 06:00 UTC on the 1st, or by hand): `make vat-rates-check` on the public runner, no secrets. A change fails the run with the file that is out of date, what differs (each country's rate in the table and in TEDB; the ranges added and removed) and the script that rewrites it; an unreachable source says so instead. `make vat-rates-check` now runs both checks even when the first fails
* `GET /v1/credits` adds `invite_eligible`: whether an invite can still be redeemed onto the account (it never had credit), so clients offer "Have an invite?" only where it can work
* `/v1/health` and `/v1/health/ready` report `commit`: the commit the image was built from (Dockerfile `GIT_SHA` build argument, passed by Kamal from CI; `null` outside a built image)
* `POST /v1/admin/keys/{key_id}/debit` (operator token): take up to $10 back from an API key per call, never below zero (409); the sweep nets its test key with it
* **Made-up EU VAT numbers** (`unfret.facts.vat_ids`, `eu_registry`): a VAT number is checked against its country's check digit (AT, BE, CZ, DE, DK, FI, FR, IT, LT, LU, NL, PL, PT, SE; other countries aren't judged), with no lookup, so the quick tier and a VIES outage catch it too. When every VAT number on an EU shop's page is shown whole and can't exist, it earns no credit as a VAT number (`vat_present` 0), reads as not valid (`vat_valid` 0, finding `vat_fake`, the "Invalid VAT number" reason, high) and is never sent to VIES, and the verdict is "careful" at best, however good the rest looks. A number run into other digits on the page (a typo) isn't judged. On the corpus no legitimate page's VAT number fails its check; real numbers of the member states' examples and of large shops pass
* **Per-market evaluation** (`evals.markets`, `make markets`): the shipped full and quick scorers on TEST per market (all, EU, EU archived, EU fetched live, non-EU, US, other) with AUC, Brier, legit pages warned about ("careful" or worse, as the shopper verdict says it) and unreliable pages caught, recomputing the page-only skills with the current code and reusing an earlier run's LLM features, so no LLM calls; `--train` fits variant-C candidates at `--prior` 0.5 next to them and `--ship` writes one (`evals.train.write_artifact`, shared with `evals.train`). Measured on the shipped models: legit EU pages are warned about far more often than US ones (deep 14/103 vs 1/40, quick 12/103 vs 1/41)
* **Legitimate EU shops in the corpus** (`evals.sources.eu_shops`, `make eu-shops`): 287 hand-picked home pages of established retailers, brand shops and smaller brands in 18 EU countries, fetched the way a URL-only check is (`page_fetch.fetch_page`) where `robots.txt` lets Unfret in, kept when they look like a shop, as `legit` dataset labels with their own `source` (`live`), so the existing TEST set is unchanged. 91 were added (blocked, empty or not shop-like pages are recorded and skipped). The models are not retrained on them yet: the full model needs their LLM features first, and a quick model retrained with them is better on EU pages (warned 13 → 6 of 129) but worse elsewhere (non-EU AUC 0.79 → 0.75), so it isn't shipped

### Bug fixes

* Quick tier: a countdown that doesn't restart on reload is no longer enough to say "careful" on its own (it is an ordinary promotion, Black Friday banners, as often as pressure); one that restarts still is, and the deep tier is unchanged. On the corpus (`evals.markets --split all`): legitimate shops warned 54 → 27 of 573 (EU 50 → 23, live EU shops 9 → 1), unreliable caught 160 → 152 of 683
* The "'Was' price never charged" reason named the wrong prices: it read the first two numbers of the pricing evidence, the "30" of "the last 30 days" and the 30-day low, so a €79.95 "was" price against a €19.95 low read "sold for €30.00 …, yet the 'was' price is €19.95". It now reads the two prices
* **US shops' company names, from the copyright line and without stray words** (`us_identity`): the footer's "© 2026 Acme Outdoor LLC. All rights reserved." never reached the skill, because the page text has no footer; up to three copyright lines now travel in the new `PageFacts.copyright_lines` (100 characters after the © or "Copyright", not cut at "Co." or "L.L.C."; API contract and snapshot updated) and a company in a copyright line is preferred to any other on the page, with the year, © and "Copyright" left out, across the line breaks inline tags leave ("©<span>2026</span> <a>Acme</a> LLC"). Elsewhere a name no longer reaches across lines, so menu items and table labels don't join it ("About Us\nFAQ\nAcme Outdoor LLC", "Manufacturer\nKao USA Inc."). Names keep "&", "and" and "of" ("Smith & Sons LLC", not "Sons LLC") and may start with a digit ("5econds Pte. Ltd."); leading sentence words are dropped ("Sold By Acme LLC") and names made only of them don't count ("We Are Not An LLC", "Our Company LLC"); "The Acme Company LLC" now counts. Platforms, payment providers and the like are never the shop's company ("Powered by Shopify Inc.", "Square, Inc.", "Google Ireland Ltd" in a cookie notice), nor is whoever a credit names ("Website by Pixel Studio LLC"). On the corpus, 51 of 1,294 pages change: 17 gain a company (mostly from the footer), 8 lose a platform or a non-name and 26 lose stray words. A copyright line is no imprint: `eu_registry.imprint` outside the EU reads exactly as before (any company form in the page text and legal snippets, `names_any_company`), so the shipped scorer's scores don't change (`evals.us_market`)
* `eu_registry`: a bank account number that starts like a VAT number (a Lithuanian shop's `LT70 4010 …` IBAN) is no longer looked up in VIES, quoted as the VAT number or judged by its check digit, so a legitimate shop showing its IBAN before its VAT number isn't told its "VAT number" is invalid. It still counts as `vat_present`, as the scorers were trained
* `/checkout`: a failed card checkout re-enables the "Pay by card" button (it read `event.currentTarget` after an `await`, when it is already `null`)

### Removed

* **The Dutch translations: the app is in English only.** `Accept-Language` is no longer read (`shopper.pick_language`, `shopper.LANGUAGES` and `copy/nl.json` are gone; `shopper.copy_for(language)` is `shopper.catalogue()`), so the verdict's label, reasons, positives and template headline, the flag labels, the early-exit explanations and the pack labels are always English; numbers and amounts use English formatting. The LLM-written headline is asked for in English, and without a scorer the judge's own sentence is the headline for everyone. `verdict.language` stays on the wire, always `"en"`; `/v1/pricing` pack `label` keeps its shape with only `en`. The result cache no longer keys on a language (an analysis with a different `Accept-Language` is the same cached result), and report tokens issued before still match. The privacy page loses its Dutch section, `/check` no longer sends `Accept-Language`, and `/checkout` names countries in English. API contract: "English only"
* `scripts/grant_credits.py`, which wrote a column renamed long ago (`balance_lamports`) and so no longer worked; grant an API key credit with `POST /v1/admin/keys/<key_id>/grant`

## [0.8.0](https://github.com/kroshtan/unfret_backend/compare/0.7.0...0.8.0) (2026-11-10)

### ⚠ BREAKING CHANGES

* **The Veridex name is gone**: the Python package is `unfret` (`src/unfret`, `python -m unfret.…`, `uvicorn unfret.main:app`), the settings are `UNFRET_*` (no `VERIDEX_*` aliases), payment memos are `unfret:quote:<id>` and `unfret:credit:<account>` (purchases are matched by their Solana Pay reference first, so quotes issued before still settle), and the MCP server is the `unfret_mcp` package with only the `unfret-mcp` command, reading `UNFRET_*` only. Deploys: one Kamal service `unfret` and image `kroshtan/unfret` for both destinations (containers `unfret-web-dev-<sha>` / `unfret-web-production-<sha>`, so production deploys dev's image as it is), databases `unfret-dev-db` / `unfret-prod-db` with user and database `unfret`, and the shared repo secret `LLM_API_KEY`. Each deploy job first frees its host on kamal-proxy from any other service (`scripts/deploy/free-host.sh`: route removed, old web containers stopped, not removed) and, once, copies the old database into the new empty one (`scripts/deploy/adopt-db.sh`: `pg_dump` in one transaction, old container stopped, not removed; production refuses to start on an empty database) ([docs/production-cutover.md](docs/production-cutover.md)). The web pages' session storage key is `unfret-session` (sign in again); `/extension` no longer serves `veridex-*` file names; the local admin-token file defaults to `~/kroshtan_secrets/unfret-prod-admin-token` and the corpus to `~/repos/unfret-corpus`. Repository links point at `kroshtan/unfret_backend`

## [0.7.0](https://github.com/kroshtan/veridex_backend/compare/0.6.0...0.7.0) (2026-11-10)

### ⚠ BREAKING CHANGES

* **No free trial**: a wallet's first sign-in no longer grants free checks; every new account (wallet or API key) starts at zero and buys a pack. `/v1/pricing` loses `trial_checks`, and the `VERIDEX_TRIAL_*` settings (checks, wallet age, signatures, per-visitor limit, daily cap) are gone, with the on-chain history lookup and the in-memory limiter that served only the trial. Balances already granted stay. The `wallets.trial_granted` column (migration 5) is left in place, unused. The home page no longer mentions a trial. The reward of 3 checks for a good report is unchanged
* **Credit purchases are packs, with VAT** (pricing v2): `POST /v1/credits/purchase-tx` and `GET /v1/credits/solana-pay.svg` take `checks` (25, 50 or 100) and `country` instead of an amount; `POST /v1/credits/fiat-checkout` takes `checks` instead of `amount_usd_micros`. Purchase bonuses are gone. `/v1/pricing` loses `bonuses` and `purchase`. Analyses and x402 deep checks now cost $0.20

### Features

* **Deploy production from the Actions page alone**: the workflow's `ref` defaults to `main`, deploys main's newest commit and tags it `v<version>` itself (refused if that tag names another commit); an existing release tag still deploys that release again. The first run also takes `unfret.kroshtan.com` off the pre-split devnet service (route removed, containers stopped, not removed, for rollback)
* **Fewer false warnings** (models `v1-20261109-222323-C` and `v1-quick-20261109-222308-C`): both scorers are calibrated to an even base rate (`evals.train --prior`, default 0.5) instead of the corpus share of unreliable pages (57%), which tilted every page towards "unreliable". On TEST, legit pages scored "careful" or worse fall from 35 to 24 of 143 for deep (unreliable caught 168 → 151 of 190) and from 78 to 24 for quick (166 → 103); AUC unchanged. The quick tier also warns only with a concrete reason: things missing from the page alone (no imprint, return policy, withdrawal right or trust information) make it "concerns" at most, however sure its scorer is (`shopper.build(concrete_only=…)`)
* **Checkout confirms the payment** (migration 14): after paying from a browser wallet or showing the phone QR code, `/checkout` replaces the payment choices with a "Waiting for your payment…" panel (the QR code stays above it) and then "✓ Payment received: 25 checks added" (to the wallet, or "to key <id>", with the key and a recovery-code reminder when the key was made on the page, and the new balance when a session or whole key is at hand); after about three minutes a calm "still settling" message with "Check again"; wallet errors show in the same place. No sign-in needed any more before paying from a browser wallet. Driven by the new `GET /v1/credits/quotes/{quote_id}` (`{"paid", "checks"}`, no auth, `no-store`), backed by `vat_quotes.paid_at`, which the scanner sets in the crediting transaction. `purchase-tx` returns `quote_id`; the QR code's response carries `X-Unfret-Quote`, and the page fetches it to read the header
* The Solana Pay message is "Unfret checks" (was "Unfret credits")

* **"Spotted recently" showcase** (migration 13, `veridex.showcase`): real checks of real product pages, run by the operator and published only after the owner's review; no demo data. `make showcase ARGS="add URL | list | show ID | publish ID | remove ID --reason … | screenshot ID FILE | title ID TEXT"` drives `/v1/admin/showcase…`; the server fetches the page and runs the full analysis itself, without an account or charge, and stores a draft (title, host, product URL, checked at, the analysis response, an optional screenshot of at most 800 kB in the row). `make reports` offers to promote a page whose label agrees with the model: only its address is sent and the page is checked afresh, so no case carries anything from a report or an account. Public: `GET /v1/showcase[/{id}]` (published only, `Cache-Control: public, max-age=300`), a "Spotted recently" section on `/` and `/check`, and `/showcase/{id}` in the link checker's presentation (its result rendering moved to `static/check-render.js`, shared by both). Factual wording: each band is phrased as what Unfret would tell a shopper about the listing, no score, never "scam" or "fraud" (such a headline or quote is left out), "Checked on …; the page may have changed since", a nofollow link to the product and a removal route for shop owners. The privacy page (en/nl) describes it
* **Link checker** at `/check`, phones first: paste or share a product link and check it, signed in with a wallet or an API key (kept in the browser's localStorage until sign-out; no history). Installable as a web app (`/manifest.webmanifest`, `/check-sw.js`) with an Android share target; the service worker turns a shared `/check?url=…` into `/check#url=…` so the link never reaches the server's logs. Backed by URL-only `POST /v1/analyze[/stream]`: the server fetches the page before charging, and a page it can't check (`PAGE_UNAVAILABLE`, `PAGE_BLOCKED`, `PAGE_TOO_THIN`, `INVALID_URL`) is a free 422, shown as "this shop blocks automatic checks" with a pointer to the extension, never as a verdict. httpx request logging (which carries full URLs) is kept below the log level
* Extension 0.7.0 at `/extension` (same key and ID, permissions unchanged), now published as `unfret-0.7.0.crx`: the Unfret name and icon, the softer labels, "Check this page", and up to three photo thumbnails under a photo-reuse reason (loaded only from this server's image proxy)
* `POST /v1/admin/keys/{key_id}/grant` (operator token): add up to $10 of credit to an existing API key per call, for support and for test checks for a store reviewer
* **Renamed to Unfret** (user-facing only): page titles, the home page, the sign-in statement ("Sign in to Unfret"), the Solana Pay label, `llms.txt`, the x402 discovery document and payment requirements (`serviceName`/`service`: "Unfret"), the OpenAPI title ("Unfret API"), the README and the API contract. The MCP server is now the `unfret-mcp` package and server `unfret`, reads `UNFRET_*` settings (the `VERIDEX_*` names and the `veridex-mcp` command still work) and defaults to `https://unfret.kroshtan.com` (it still pointed at the retired veridex host). The Python package, `VERIDEX_*` settings, database names, payment memos (`veridex:credit:`) and key prefixes keep their names
* **Softer verdict labels** for shoppers (en/nl): "Looks fine" / "Ziet er goed uit", "A few things to check" / "Een paar dingen om na te gaan", "Some warning signs" / "Een aantal waarschuwingssignalen", "Many warning signs" / "Veel waarschuwingssignalen". The machine fields (`action`, `risk_score`, the band keys) are unchanged
* **Home page** at `/` (was a redirect to `/docs`): what Unfret does, for shoppers and for agents, with links to the extension, checkout, privacy statement and API reference
* `/extension` serves releases named `unfret-*` as well as `veridex-*`; the Linux policy command writes `unfret.json` and removes the old `veridex.json`
* **One price per check** (`VERIDEX_PRICE_PER_CHECK_USD`, $0.20, `veridex.credits.packs`): the analysis price, the x402 deep tier and every pack derive from it, so changing it moves every sales route (`/v1/pricing`, x402 402s, `/.well-known/x402`, `/llms.txt`, the MCP server's `get_pricing`, the checkout). Packs of 25/50/100 checks cost $6/$11.50/$22 by card (the pack's value plus the provider's worst-case 6.5% + $0.50, rounded up to $0.50; the provider adds sales tax/VAT) and $5/$10/$20 with SOL or USDC plus VAT. The card price is presented as the price and crypto as the discount (`packs[].label`, en/nl), never as a card surcharge
* **VAT on crypto purchases** (migration 10, `veridex.credits.vat`): the buyer states their country, prefilled from Cloudflare's `CF-IPCountry` only when Caddy saw the request come from Cloudflare (`X-Edge-Peer`, checked against the vendored ranges); the IP is never stored. `nl_under_threshold` (default): Dutch 21% for every EU buyer, none elsewhere; `per_country`: each member state's standard rate, vendored from the EU's TEDB (`scripts/update_vat_rates.py`, `make vat-rates-check`, a `vat_rates_stale` warning after 45 days). The purchase's quote is named in the memo (`veridex:quote:<id>`), so the scanner credits the net and records the VAT; a transfer without a quote counts as an unknown country at the Dutch rate. One sales record per crypto credit (day, country, mismatch flag, net, rate, VAT, asset, amount, signature; no IP, no wallet column), kept ten years; `GET /v1/admin/sales/{YYYY-Qn}` exports a quarter as CSV. The privacy page (en/nl) says so
* **Own image index** (migration 11): `reverse_image` looks the main product photo up in Unfret's own index. A match needs both perceptual hashes (pHash, dHash), a DINOv2-small embedding (Apache-2.0, ONNX on the CPU) and a colour grid to agree, with thresholds tuned on 48,777 ABO catalogue photos and 4,881 held-out queries (0 false matches: under 0.061% per query at 95%; 54% recall on edited copies) ([docs/image-index.md](docs/image-index.md)). Small images, banners and blank images are skipped; a photo on more than 50 shops is a stock image; the own shop and the same listing (a changed listing is an update) don't count. Filled by analyses; an operator can import a seed of Amazon Berkeley Objects photos (CC BY 4.0) with `python -m veridex.image_seed import`. Runs in the quick tier too. Findings carry up to three thumbnails, served by `GET /v1/images/{id}/thumbnail.jpg`
* Reasons `photo_reused` (an unknown brand with other resale signs only) and `linked_new_shops`
* **Known-listing fast path** for `/v1/check` (migration 12): the answer of a full analysis of a page Unfret fetched itself is served again for a day (`source: "fingerprint"`, still paid) while the shop's fingerprint is unchanged. Never kept from or served instead of caller-supplied `page_content`, nor from degraded analyses
* **Shop fingerprint store** (migration 7, `veridex.shop_store`): every analysed web shop (not marketplaces) is recorded after the answer, in the background: first/last day seen (days, never times), platform and apps, a template simhash, the RDAP/CT dates the analysis already looked up, and the account identifiers on its pages (Google Analytics/Tag Manager/Ads, AdSense, Meta/TikTok/Pinterest pixels, Stripe and PayPal merchant IDs, the `*.myshopify.com` name). Contact e-mail addresses and phone numbers only as HMAC-SHA256 hashes (enforced by a check constraint), never shown, deleted after 180 days; the rest after 400 days. No URL, caller, score or verdict is stored. `DELETE /v1/admin/shops/{domain}` and `POST /v1/admin/contacts/forget` handle removal requests. Off in evaluation runs. The privacy page (en/nl) describes it
* **API keys** (migration 8, `veridex.credits.keys`): an account without a wallet. `GET /v1/keys/challenge` + `POST /v1/keys` (a proof of work, 5 new keys per visitor network per day) create an empty key (`ufk_<id>_<secret>`) and a recovery code; both are shown once and stored only as SHA-256 hashes. `POST /v1/keys/recover` rotates both and keeps the id and balance. Keys work as `Authorization: Bearer` wherever a session does. Top up with SOL/USDC (`purchase-tx` with `key_id`, memo `veridex:credit:key:<id>`; a memo naming an unknown key credits the payer) or, once a Merchant of Record is wired in, by card. `/checkout?for=key` creates, recovers and tops up keys
* **Card payments for API keys through Polar** (`veridex.credits.polar`), off unless `VERIDEX_POLAR_ACCESS_TOKEN` (an Organization Access Token, scope `checkouts:write` only), `VERIDEX_POLAR_PRODUCTS` (`25=<id>,50=<id>,100=<id>`) and `VERIDEX_FIAT_WEBHOOK_SECRET` are all set; `VERIDEX_POLAR_ENVIRONMENT` picks `sandbox` (default) or `production`. A checkout is the pack's Polar product in USD (`currency: "usd"`, discount codes off), our account id in the metadata, success URL `/checkout?paid=1`, nothing about the buyer; a checkout Polar prices in another currency or amount is refused (503) before anyone pays. Webhooks at `/v1/webhooks/fiat`: `order.paid` credits the pack's value only for a USD order of a configured pack's product at exactly its card price before tax (`net_amount`), otherwise nothing (logged as `polar_order_not_credited`, no buyer details); `order.refunded` debits the refunded share (`refunded_amount`, before tax); `refund.created`/`refund.updated` carrying a lost dispute debit the whole order (Polar has no dispute webhook). `/v1/health/ready` reports `fiat` (`off`, `polar:sandbox`, `polar:production`). The dev deploy passes the `DEV_POLAR_*` and `DEV_FIAT_WEBHOOK_SECRET` repo secrets through. `FiatProvider.create_checkout` now takes the pack instead of an amount
* **Fiat interface, shaped for Polar** (`veridex.credits.fiat`, no real provider yet): hosted checkout (USD, at least $10) with our account id in its metadata and a server-side checkout → account mapping; Standard Webhooks verification with a replay window; paid orders credited once; refunds debit pro rata, disputes debit the whole order, and may take a balance below zero (which blocks paid use). Per order: provider, order id, account, amount, credits, refunded/disputed, for 180 days; never the buyer's details. Tested with a fake provider
* **Reports of wrong results** (migration 9, `veridex.reports`): results carry a `report_token`; `POST /v1/reports` (with consent) sends that one check's page back. Personal details are scrubbed on the server (greetings, delivery lines, emails, phones, IBANs, cards, URL query strings; raw HTML reduced to facts and text; no checkout page). Duplicates are closed before the queue (`already_reported` counts as confirmation, `already_known` within 90 days of a label); 5 reports per account per month, one per page, about 200 open. A label at least 30 points from the model's score pays the reporter 3 checks; the report is then deleted and the page kept as training data without the account. Unhandled reports go after 30 days. `make reports` labels the queue (most confirmed and least certain first) with one keypress per page, straight into the corpus. The privacy page (en/nl) describes keys, card payments and reports
* Extension 0.6.0 at `/extension` (same key and ID, permissions unchanged): "use an API key" in the settings as an alternative to a wallet sign-in, and "This is wrong" under a result (reason, consent for that one check, the outcome in plain words), in English and Dutch
* `shop_links` skill (quick and deep tiers): shops sharing an identifier, one hop only, ignoring identifiers held by more than 25 shops; evidence names the shared public ID and the shops, never a contact. Features are logged but have no weight in the scorer until the corpus has them

* **US market**: Walmart.com product pages (`platform: "walmart"`, read from the page's `__NEXT_DATA__`: price and "was" price, seller, Walmart fulfilment, rating histogram, verified reviews; product id `walmart:<id>` in the price store), and the current amazon.com buy box ("Ships from"/"Sold by" as sibling elements, `avp-badge-linkless` verified badges, the media "Format:" suffix off the byline). A shop counts as US (`veridex.market.shop_market`) only on positive evidence: US dollar prices (structured, or "$" prices outnumbering €/£ in the text), no EU VAT ID, not on an EU/UK country domain. On a US shop a named company or a US business address counts as the imprint, the missing-returns reason doesn't cite EU law (`no_return_policy`), and US sales tax is left out of the checkout drip-pricing comparison. New skills `us_identity` (company, US address and phone, mailbox-only addresses; no state registry lookup: there is no free, terms-permitted API) and `shop_policies` (15+ day delivery, returns abroad, return address withheld, restocking fees above 20%, doubtful "Made in USA"), in both tiers, with shopper reasons in en/nl; their features have no weight in the scorer until the corpus has them (`python -m evals.us_market` reports the effect per market). A skill can now report `<skill>.not_applicable`, which the scorer reads as neutral

### ⚠ BREAKING CHANGES (x402)

* **The x402 quick tier ($0.01) is a rules-only first-pass filter**: it no longer runs the LLM read (`content`), `reviews` or `reverse_image`, nor the price history; it never calls the LLM (classification by rules: a page without a product and a price is not assessed and is refunded) or the image index. It runs `listing`, `pricing` (on-page checks), `html_source_signals`, `dark_patterns`, `injection`, `eu_registry` (no VIES), `us_identity`, `shop_policies` and `shop_links`, scored by a new `model-quick.json` trained on those features only (`python -m evals.train --quick --ship C`, `v1-quick-20261109-203641-C`). Deep ($0.20) is unchanged: every skill and `model.json`, the same as an analysis. Each 402 option says what it buys (`extra.tier`, `extra.includes`), as do `/.well-known/x402` (`tiers.<tier>.includes`), `/llms.txt` and the README. Measured on TEST (333 pages): quick AUC 0.746 (US 0.782, EU 0.673; storefronts 0.769, marketplaces 0.606), legit pages flagged 29/143 (US 4/39, EU 25/103), recall 114/190 = 0.60; deep AUC 0.894 (US 0.964, EU 0.828; storefronts 0.836), legit flagged 25/143, recall 0.82. Before this change quick ran the deep skills minus domain age and VIES with the deep model, so it scored like deep. A quick model with the rule-mirroring columns (variant B) measured AUC 0.857, but its marketplace AUC of 0.9997 comes from relearning the rules that labelled the synthetic marketplace pages (storefronts: 0.761, no better than C), so C ships; scoring the quick features with the deep model was unusable (content and reviews neutral: 76/143 legit flagged; read as 0: recall 0.03)

### Bug Fixes

* **Purchases whose wallet drops the memo reach the right account** (migration 14): Phantom sent a purchase without the `veridex:quote:` memo, so the scanner credited the paying wallet instead of the API key the quote named. Each quote now has a Solana Pay reference (a random public key, `vat_quotes.reference`), carried as an extra read-only account on the transfer instruction of `purchase-tx` and as `reference=` in the Solana Pay link; the scanner finds the quote by it first, then by the memo. The reference is never credited

* **x402 rough edges an agent hit on devnet**: `/.well-known/x402` and `/llms.txt` now name the network by the same CAIP-2 identifier as `accepts[].network` (`solana:EtWTRABZaYq6iMfeYKouRu166VU2xqa1`; the cluster name moved to `network_name`). A payment whose simulation fails still answers `error: "simulation_failed"` and now adds `reason` (`insufficient_funds`, `source_token_account_missing`, `mint_mismatch`, `blockhash_not_found`, the error class, or `custom_program_error_<code>`), derived from the simulation's error and logs only. Each `accepts` option's `extra` gains `decimals` (9 wSOL, 6 USDC), `quoteToleranceBps` (200 wSOL, 0 USDC) and `feeCapNote`, which says that `constraints.maxPriorityFeeLamports` is in lamports on the USDC option too (5% of the price, converted at the SOL rate); `llms.txt` says so and tells clients to re-fetch the 402 right before paying
* Checkout: the API key option now says to choose "API key" in the Unfret extension's popup (extension 0.8.3) instead of its settings
* **A well-known US brand's own product page was called "careful"** (a paid check of allbirds.com came back `warn`, risk 0.61, with "No company details" as its only reason). Three causes, all fixed:
  * Product JSON-LD of type `ProductGroup` (schema.org's variant markup, which Shopify themes emit) was ignored, and so was a product's `AggregateRating` in a separate block: the page had no brand, rating or JSON-LD, and the content read was told `Brand: unknown`, so it scored a famous brand as white-label. Both are read now (a ProductGroup's price comes from the page's Open Graph price or, failing that, its first variant's offer; a shop's or organisation's rating never counts as the product's)
  * On a US shop a missing EU imprint and VAT ID counted against it (in the scorer, +0.12 log-odds, and as the shopper reason "No company details"), although `veridex.market` says a US shop must not be marked down for lacking them. `eu_registry` now reports them as not applicable on a US shop (a named company or US address still counts as its imprint), which the scorer reads as neutral feature by feature (`<skill>.<feature>.not_applicable`, also in `evals.train`) and which gives no reason
  * A page whose only reasons were absences (no imprint, no return or withdrawal policy, missing trust information, or none) could be "careful" or worse while the scorer was unsure. Below `VERIDEX_VERDICT_ABSENCE_ONLY_MIN_CONFIDENCE` (0.2) it is now "concerns" ("A few things to check"); a concrete red flag or a sure scorer still warns. The x402 `action` (from the risk score and the caller's policy) is unchanged
  * Measured on the corpus TEST split (333 pages) with the shipped scorer `v1-20261108-C`, unchanged: AUC 0.901 → 0.895 overall, 0.967 → 0.964 US, 0.832 → 0.832 EU; pages shown "careful" or worse: legit 35/143 → 25/143 (US 1/39 → 1/39, EU 34/104 → 24/104), unreliable 166/190 → 155/190; precision of that band 0.826 → 0.861. A retrained candidate was worse on EU (AUC 0.812) and is not shipped. Regression test on a hand-made page with the same structure: `tests/fixtures/pages/shopify-productgroup-us.html`
* **Fewer false alarms for agents and shops outside the EU**:
  * x402: under the `balanced` and `lenient` policies an agent is no longer told to `warn` (or `block`) about a page a shopper would see as "reliable" or "concerns" (`balanced` warned from risk 0.4, below the shopper's "careful" at 0.5, so 37 of 143 legit TEST pages drew a warning against 25 shown "careful"). `strict` is unchanged; a degraded analysis still warns. Also for answers served again from the fingerprint store. `/.well-known/x402` lists the exempt bands per policy (`never_warns_on_bands`), `/llms.txt` and the README say so
  * A third market, `other` (`veridex.market`): a shop on a country domain outside Europe and the US (.ca, .au, .br, …) or pricing in a currency of neither (CAD, AUD, …) is no longer judged by EU law. A shop with no evidence at all keeps the EU rules (in the corpus such pages are 6 scams to 1 legit shop)
  * Outside the EU (US and `other`), a missing return/withdrawal policy is not applicable, like the imprint and VAT ID: neutral for the scorer and no "No return policy found" reason. A policy the page does link to still counts. Sales tax added at checkout is no drip pricing outside the EU either
  * The content read can be told which policy pages a shop's page links to (`VERIDEX_CONTENT_POLICY_LINKS`, off): its text has the footer stripped, so it scored "missing trust information" without seeing the returns or contact links. Off until measured, since it changes the prompt (recorded eval responses for those pages miss; a re-recording of the storefront pages costs roughly 4M input tokens) and the meaning of a feature the shipped scorer was trained on
  * Measured on TEST (333 pages), shipped scorer unchanged: x402 `balanced` warn-or-block on legit pages 37/143 → 25/143 (US 2/39 → 1/39, EU 35/104 → 24/103), recall 176/190 → 155/190 (now the same as the shopper's "careful or worse"); shopper bands unchanged (legit 25/143, recall 155/190); AUC overall 0.8946 → 0.8943, US 0.9643 → 0.9643, EU 0.8315 → 0.8292 (with the same market membership; 6 pages moved to `other`: 1 legit, 5 scams, 4 of them still "careful or worse")
* **No "discount on a reference price" for a marketplace's own label**: amazon.com's "List Price" / "Typical price", Walmart's and bol.com's "Adviesprijs" appear on every discounted listing whatever the seller does, so on those platforms they no longer count as a reference anchor on their own (a seller's own anchor such as "Retail value" still does, and on a web shop "List price" still does). Made-up reference prices on marketplaces are left to the price history check

### Removed

* **The USDC→SOL swap** (`veridex.x402.swap`, the Jupiter client, `VERIDEX_SWAP_*` settings, the `swap_failing` alert): the product never swaps. USDC is swept to the cold address's USDC account as USDC (`VERIDEX_USDC_SWEEP_THRESHOLD_UNITS`, $5, or ≥$0.50 older than a day; on mainnet and devnet alike), creating that account idempotently with the hot wallet paying the rent. The hot wallet signs only verified payments and the two sweep shapes, and the outflow audit accepts a token transfer by the hot wallet only as a USDC `transferChecked` into the cold address's USDC account, so a swap now counts as an unexpected outflow. `hot_usdc_units` in readiness stays (USDC not yet swept); `usdc_above_threshold` now means USDC sweeps are failing
* The Google Cloud Vision photo lookup (`reverse_image` skill, `VERIDEX_VISION_API_KEY` / `VERIDEX_VISION_MONTHLY_BUDGET`, the `vision` status field and the "same photo on wholesale sites" reason): no external image services any more. Product photos will be matched against Unfret's own image index instead. The privacy page no longer mentions Google

## [0.6.0](https://github.com/kroshtan/veridex_backend/compare/0.5.0...0.6.0) (2026-11-08)

Open-source release.

### Features

* Agent experience: every error is JSON with `detail` and `error_code` (request validation errors too, as `VALIDATION_ERROR` with `errors`, and unknown routes as `NOT_FOUND`); an errors table (what each code means, whether you were charged, what to do) in `/llms.txt` and the README; each 402 option states what the payment transaction must look like in `extra.constraints` (memo, compute budget and priority-fee caps, allowed programs, no lookup tables). MCP: a free `get_pricing` tool, described parameters, and `status: unavailable` with a retry hint when Veridex is paused or rate-limiting
* Performance: payments settle in parallel (the wallet lock covers verification and signing only, not the wait for confirmation); the hot wallet's balances are read in one `getMultipleAccounts` call
* **Prices in US dollars**: x402 quick $0.01, deep $0.15, an analysis $0.15; purchase bonuses ≥$5 +10%, ≥$25 +20%; packs of 10/50/200 checks. USDC pays exactly; SOL is converted at quote time with Pyth's SOL/USD price read on chain (fully verified, ≤60 s old, confidence ≤1%; charges round up, credits round down) and refused while the oracle fails those checks, when only USDC is offered. x402 offers wSOL (≤2% drift from the quote) then USDC once the hot wallet's USDC account exists. Balances are micro-dollars (`balance_usd_micros`; migration 5 converts lamport balances so every wallet keeps its number of checks). `/v1/pricing`, `/checkout`, `/llms.txt` and `/.well-known/x402` show dollars with live SOL amounts. All prices come from one `PriceBook`
* USDC alongside SOL on both payment tracks
* USDC→SOL swaps before sweeping (mainnet): Jupiter routes, verified by simulation before the hot wallet signs (exact USDC out, at least the slippage bound and a Pyth floor in, fee-only SOL debit, no delegate/close authority/owner change); the cold wallet only ever receives SOL. The sweep job also creates the hot wallet's USDC account; the outflow audit recognises swaps by their net effect
* The MCP server pays in USDC when offered and held, otherwise SOL, with per-currency spend caps; `/checkout` has a SOL/USDC switch
* Minimum credit purchase raised to one check ($0.15)
* Credits door replaces accounts: Sign-In With Solana (stateless nonces and session tokens; the signature grants no spending rights) and a balance per wallet (micro-dollars since migration 5), the only user state stored. `/v1/analyze` (and its stream) debits atomically and refunds pages that can't be analysed and failed analyses
* Buying credits with SOL: `/v1/pricing`, `/v1/credits`, `/v1/credits/purchase-tx` (unsigned transfer + Solana Pay link) and a QR endpoint; a scanner credits finalized incoming transfers to the hot wallet exactly once (cursor moved by compare-and-swap), with purchase bonuses
* `/connect` (sign in, hand the session to the browser extension, which confirms receipt) and `/checkout` (buy credits from a browser wallet or a phone via Solana Pay QR): static HTML and vanilla JS with a strict CSP, Wallet Standard discovery without dependencies
* Smart-wallet purchases: `purchase-tx` takes a `beneficiary`, recorded in a `veridex:credit:<pubkey>` memo the scanner credits (exactly one well-formed memo, else the sender), so a vault can buy for the key that signs in
* `/v1/analyze/stream` emits contract `step` events (`{"skill", "findings"}`); the scanner's first start waits for the newest hot-wallet transaction to finalize, so funding just before start-up is never credited
* Free trial on a wallet's first sign-in, only for wallets with on-chain history, within a per-visitor limit and a daily cap kept in memory
* Paid x402 checks whose analysis fails are refunded as credits to the paying wallet
* `/v1/schema/page-facts` serves the `PageFacts` JSON schema; `/v1/analyze` accepts `page_facts` without `page_content` and returns the scorer's assessment and the balance
* `POST /v1/check`: pay-per-check for AI agents over x402 v2 (`exact` scheme, wSOL on Solana; a hot wallet receives payments and pays their fees), with quick/deep tiers, caller-chosen policies and a machine-actionable verdict; `/llms.txt` and `/.well-known/x402` describe it
* Background sweep from the hot wallet to a cold address above a threshold, through a single signing choke point that only accepts verified payments and sweeps to cold
* Smart-wallet payments (Squads and other CPI-paying wallets): behaviour-based verification by simulation, capped compute budget, and a post-settlement check of the real wSOL delta
* x402 verdicts use the trained scorer's assessment (`model_version` in the response)
* `mcp/`: an MCP server (`check_store`, `explain_flag`) that pays checks from the agent's own wallet, wraps SOL into wSOL when needed, and enforces a per-call and per-session spend cap
* Readiness reports the x402 status, the hot wallet's balances and alerts (sweeps failing, low fee reserve, outflows to anywhere but cold); payments pause on the last two

### Security

* x402 fee drain closed: payments may not reference slot-dependent sysvars or use address lookup tables, may run only known wallet programs (System, Token, ATA, Compute Budget, Memo, Squads v3/v4, Lighthouse; checked at top level and, from the simulation, by CPI), and may set a priority fee of at most 5% of the tier's price. A failed-settlement breaker (per payer, per visitor network, global, per hour) answers `503 SETTLEMENTS_PAUSED` once failures that cost the hot wallet a fee pile up
* Readiness shows the hot wallet's balances and the alert names only with `VERIDEX_ADMIN_TOKEN` (others get the alert count)
* Image and review-page downloads are protected against SSRF (private/link-local addresses blocked, redirects re-validated, size capped)
* Login no longer leaks whether a username exists through response timing; bcrypt runs off the event loop
* Internal error details are no longer returned to API clients
* Outbound fetches connect to the address that passed the SSRF check, closing a DNS-rebinding gap
* Request bodies are capped (`VERIDEX_MAX_PAGE_BYTES`, default 2 MiB) before parsing
* All dependencies upgraded; `pip-audit` reports no known vulnerabilities (was ~180 across 20 packages, including starlette, Pillow and python-multipart)

### Bug Fixes

* x402 correctness: the post-settlement check uses only the landed transaction's metadata (the token balance can't tell a payment from a concurrent credit purchase; an unindexed transaction stands on its confirmation, logged); a payment that already landed (or failed) is looked up before it would be sent again; every client signature is kept when co-signing (multi-signer payments used to lose all but the first); non-ASCII session tokens and nonces answer 401 instead of 500; trial and pairing limits count an IPv6 /64 as one visitor, and expired pairings no longer count towards the pairing cap
* MCP: the spend guard gives a reservation back only when Veridex refused before taking the money; a timeout is retried once with the same payment (Veridex answers it idempotently), and a timeout, 5xx/524 or unreadable answer is reported as `status: unknown` with the payment kept counted. `check_store` results now have `status` (`ok`, `not_paid`, `pending`, `unknown`), `ok`, `http_status`, `payment` and, when it matters, `next_step`
* x402 settlement robustness: retrying with the same payment returns the same answer instead of `duplicate_settlement` (and a payment the network never accepted can be retried); a payment still pending at the timeout is credited if it lands later; a paid page that can't be assessed (score `-1`) is refunded; the analysis is capped at 60 s; bot-check pages are refused before payment (`PAGE_BLOCKED`); `/v1/check` is rate-limited per visitor network (`429 RATE_LIMITED`); page fetches have a total timeout; RPC transport errors are `RpcError`s and confirmation polling (every 0.4 s) survives them; one pooled RPC connection; database queries time out after 10 s
* Swaps: only Jupiter's aggregator, the token programs and compute budget may run at top level of a swap transaction
* The outflow audit no longer raises a compromise signal for failed transactions or ones the hot wallet didn't sign, pages back to the last audited transaction instead of looking at the newest 20 (a burst of payments could hide an outflow), keeps a bounded memory, and its sticky alerts can be cleared by the operator (`POST /v1/admin/x402/clear-alerts`) instead of only by a restart
* A credit purchase, or a memo naming a wallet, no longer uses up that wallet's free trial (a `trial_granted` flag replaces "has a row")
* Relative "see reviews" links were resolved against the site root instead of the page
* Daily quota now resets at midnight UTC regardless of database timezone
* Reverse image search reported "no dropship domains" when every search had failed
* `httpx` was only a dev dependency but is used at runtime

### Maintenance

* Logs are one JSON object per line, and a processor drops page and visitor fields (`url`, `ip`, …) and masks URLs and IP addresses in every other value; the start-up log states the configuration without secrets (`VERIDEX_LOG_JSON=false` for readable local logs)
* Settings that contradict each other (purchase limits below one check, unsorted bonus tiers, a wide quote tolerance, a sweep reserve above its threshold, …) are refused at start-up
* Ruff now also runs Bandit (`S`), blind-except (`BLE`) and unused-`noqa` (`RUF100`) checks; the real findings are fixed
* `chain_id` removed from `GET /v1/auth/nonce` (unused since sign-in stopped sending a chain ID); leftover Paddle and signup test settings removed
* `docs/api-contract-v1.md` is the API contract, and an OpenAPI snapshot test (`tests/snapshots/openapi.json`) flags any contract change
* `make bump VERSION=x.y.z` sets the version and dates the CHANGELOG (no commit, tag or deploy)
* **Breaking:** removed username/password accounts, the signup key, Paddle billing and webhooks, admin routes, tiers and daily limits, and the analysis log (migration 4 drops `accounts` and `analyze_log`); `bcrypt` and the email-validation extra are gone. `scripts/grant_credits.py` replaces `promote_admin.py`
* LLM provider is configurable: any OpenAI-compatible API (`VERIDEX_LLM_BASE_URL`), Scaleway Generative APIs with `mistral-small-3.2-24b-instruct-2506` by default, replacing `gpt-4o-mini` (removed from OpenAI's API on 2027-01-14). `VERIDEX_OPENAI_API_KEY` is now `VERIDEX_LLM_API_KEY`
* Structured LLM output uses tool calling
* A failing or hanging skill degrades to "unavailable" instead of failing the analysis; analyses have an overall deadline (504)
* Token usage per model is logged for every analysis
* `GET /v1/health/ready` readiness probe
* Python 3.14; `uv_build` build backend; pydantic-settings replaces Dynaconf and `settings.toml`; pure ASGI middleware replaces `BaseHTTPMiddleware`; `python-multipart` dropped (unused)
* CI actions pinned by commit SHA, `pip-audit` in CI and `make audit`, Forgejo CI workflow; local Postgres bound to 127.0.0.1

* Removed the Reddit brand-reputation skill and the `praw` dependency
* Shared, configurable LLM client (`VERIDEX_LLM_MODEL`) replaces twelve hard-coded instances
* Unit and Postgres-backed integration test suites; strict mypy passes
* Non-root Docker image, docker compose with Postgres, simplified CI
* MIT license

## [0.5.0](https://github.com/kroshtan/veridex_backend/compare/0.4.0...0.5.0) (2026-03-02)

### Features

* add admin functionality ([3a42239](https://github.com/kroshtan/veridex_backend/commit/3a42239e62b8f9be4c4ac1a247bfe6e400668f06))

## [0.4.0](https://github.com/kroshtan/veridex_backend/compare/0.3.0...0.4.0) (2026-03-01)

### Features

* Add paddle for payment ([c8380f4](https://github.com/kroshtan/veridex_backend/commit/c8380f4878e07839156484f48d8f25bb95a82704))

## [0.3.0](https://github.com/kroshtan/veridex_backend/compare/0.2.5...0.3.0) (2026-03-01)

### Features

* protect signup endpoint + lowercase usernames ([44c2486](https://github.com/kroshtan/veridex_backend/commit/44c248637b827a5a2cc54547aaaa8bb23cccfad2))

## [0.2.5](https://github.com/kroshtan/veridex_backend/compare/0.2.4...0.2.5) (2026-02-28)

## [0.2.4](https://github.com/kroshtan/veridex_backend/compare/0.2.3...0.2.4) (2026-02-27)

### Bug Fixes

* imports ([eb84617](https://github.com/kroshtan/veridex_backend/commit/eb8461728d50812b5f93d6609a00c115fc19e3b0))
* imports ([8ace246](https://github.com/kroshtan/veridex_backend/commit/8ace2463eaafe916726aa9c93779e1f37b278cc8))

## [0.2.3](https://github.com/kroshtan/veridex_backend/compare/0.2.2...0.2.3) (2026-02-27)

### Bug Fixes

* Import error ([16cd4a6](https://github.com/kroshtan/veridex_backend/commit/16cd4a6ab67c780fd359e613750ae984fbc4a54e))

## [0.2.2](https://github.com/kroshtan/veridex_backend/compare/0.2.1...0.2.2) (2026-02-27)

### Bug Fixes

* Actually fix dockerfile ([f4d703c](https://github.com/kroshtan/veridex_backend/commit/f4d703cc9941f57d3f3f27da97bc84f93b3b4896))

## [0.2.1](https://github.com/kroshtan/veridex_backend/compare/0.2.0...0.2.1) (2026-02-27)

### Bug Fixes

* Dockerfile properly installs project package ([3751677](https://github.com/kroshtan/veridex_backend/commit/3751677fcebe481f00846bb0b1d4b8d6e1848de3))

## [0.2.0](https://github.com/kroshtan/veridex_backend/compare/0.1.1...0.2.0) (2026-02-27)

### Features

* add account access from web portal ([50d200e](https://github.com/kroshtan/veridex_backend/commit/50d200e800d94efa145faa43f5c5cf14487127b9))

## [0.1.1](https://github.com/kroshtan/veridex_backend/compare/0.1.0...0.1.1) (2026-02-27)

## [0.1.0](https://github.com/kroshtan/veridex_backend/compare/0.0.1...0.1.0) (2026-02-26)

### Features

* First release ([a295da4](https://github.com/kroshtan/veridex_backend/commit/a295da439eda14ccab931ddcc73f623e140e2b5c))

## 0.0.1 (2026-02-26)
