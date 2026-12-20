# Add-ons: Environment, Ethics, Data

The **consumer protection scan** is Unfret's base check: its level 0–4 is what Unfret answers. On top of it, a shopper
(under "Add-ons" on the link checker `/check`, or in the extension's or app's settings; kept on the device only:
`addon-switches.js`) or a developer (the API option
`addons: ["environment", "ethics", "data"]`) can turn on any of three **add-ons**. They are off by default, sent with a
check as plain on/off flags and never stored. Code: `src/unfret/addons/`.

## How the levels work

- **Each turned-on add-on gets its own level 0–4**, with its own definitions (below), or **"Not enough data"** when
  there is too little to judge. A 0 always means "looked, found nothing".
- **The overall level is the worst of the consumer protection level and every turned-on add-on's level**
  (Floris, 2026-12-19). When an add-on's level is higher, the label says why: "Level 4 · Raised for Ethics" (never the
  level's usual name), `risk.raised_by` lists the add-ons at that level, and the explanation ends with "Raised to 4
  because Ethics is on: …".
- **Always shown underneath** (`verdict.addons`): the unadjusted consumer protection level (`protection`) and each
  turned-on add-on's level, label, explanation and facts.
- **Positives never lower anything**; notes change nothing.
- **A level 4 from an add-on needs a hard, sourced fact**: an official list, a regulator's or a court's decision. Never
  a news report.
- **Facts only**: every finding says what it is and where it was found, with a date ("found in X on date"). Never
  "scam", "fraud" or "fake", and no score of a company's character.
- **Omission is a signal where it matters for the product**: what the page leaves out counts (clothing without its
  fiber composition). Absence in an outside registry is "not enough data", never evidence.
- **No add-on changes the consumer protection scan**: its prompts, features, findings and level are the same whatever
  is turned on. `risk_score` and `action` of `POST /v1/check` stay the consumer protection answer.

Every deep check collects every add-on's facts (no LLM), so the cached result is the same whoever asked; a request's
turned-on add-ons are applied to its response only. The result cache, the label token and a "Wrong result?" report
keep the verdict without them. A shopper who makes a result public shares what they were shown, add-ons included (a
share names no one). Quick checks collect none and ignore the option.

## Level definitions (draft for review, 2026-12-19)

Written like the consumer protection levels: what the level means for the buyer.

### Environment

| Level | Label | Means for the buyer | What sets it today |
| --- | --- | --- | --- |
| 0 | No environmental concerns found | The page states facts about the product's environmental side; none is a concern. | Any stated fact (materials, a backed claim, a verified label) and no concern |
| 1 | Green claims you can't check | A green claim with nothing behind it, or a fact an honest seller states left out: you can't tell what you're buying. | `generic_green_claim` ("eco-friendly" with no materials, specifics, evidence link or recognized scheme; Directive 2024/825), `unrecognised_badge` (an "eco certified" badge from no recognized scheme), `materials_missing` (clothing for a European shop without its fiber composition, which EU law requires: Regulation (EU) No 1007/2011), `origin_missing` (delivery of 10 days or more, and the page says neither where it ships from nor where it's made) |
| 2 | Costs the planet more than it lets on | The product itself is among the worst of its kind, or the page's claim doesn't hold for what it lists. | `energy_label_bottom` (the two worst classes on its EU energy label, from EPREL), `eu_repairability_bottom` (EU repairability class D or E), `french_repairability_index` / `french_durability_index` under 4/10, `material_contradicts_claim` ("recycled" on 100% polyester), `ships_from_other_continent` (with the straight-line distance between the two countries) |
| 3 | A public register contradicts the page | An official register says something else than the page. | `energy_class_contradicted` (the page states a better energy class than the model's EPREL record), `ecolabel_expired` (the page shows an EU Ecolabel license the catalogue lists as expired) |
| 4 | Found by an authority to break environmental law | A regulator or court decided against this product or its maker on an environmental matter. | Nothing yet: no source with such decisions by name (see "Left out") |

Not enough data: the page states nothing environmental that could be checked.

### Ethics

| Level | Label | Means for the buyer | What sets it today |
| --- | --- | --- | --- |
| 0 | Not on the official lists checked | The company the page names by its legal name is on neither list. | A legal name on the page, not listed |
| 1 | Reported concerns about the company | (draft) Sourced reports of harm to workers or communities. | Nothing yet: the sources aren't decided |
| 2 | Fined or ordered by an authority | (draft) A regulator fined or ordered the company over workers, consumers or the environment. | Nothing yet |
| 3 | Ruled against by a court on workers or human rights | (draft) A final court ruling against the company. | Nothing yet |
| 4 | On an official forced-labor or sanctions list | The company behind the offer is on the US UFLPA Entity List (forced labor) or the US OFAC sanctions list. | `uflpa_entity`, `ofac_sdn_entity` (exact legal name only) |

Not enough data: the page names no company by its legal name, so there is nothing to look up. Only the UFLPA and OFAC
lists are in the first version; the other ethics sources (ownership chains, lobbying, fines, reports) are not decided
and not built.

### Data

| Level | Label | Means for the buyer | What sets it today |
| --- | --- | --- | --- |
| 0 | No data concerns found | The page's forms, cookie banner and the code it loads show nothing of concern. | The page's code seen, no concern |
| 1 | Asks for more of your data than it needs | A sign-up or banner pushes you to give more than the purchase needs. | `gift_signup` (a gift that needs your email or phone; GDPR Art. 7(4)), `preticked_consent` (a marketing box ticked for you; CJEU Planet49), `signup_phone`, `tied_to_order`, `partner_signup`, `cookie_no_reject`, `privacy_no_company` (the privacy policy names no company responsible) |
| 2 | Your details go to other companies | Your details or behavior go to companies whose business is other people's data. | `data_broker_code` (the page loads code from a company on the California Data Broker Registry), `policy_shares_data` (the privacy policy's own sentence: it sells data or shares it for others' marketing) |
| 3 | Your details may be at risk | What you type may end up where it shouldn't. | `data_grab` (a form outside the checkout that asks for card or ID details), `form_not_https` (a form asking for your details on a page without HTTPS) |
| 4 | Found by an authority to break data protection law | A data protection authority or court decided against this shop or company. | Nothing yet: no source with such decisions by name |

Not enough data: Unfret didn't see the page's code (its scripts, forms and cookie banner), e.g. a page sent as text
only. Notes, never a level: `signup_no_privacy` (as common on honest shops as on others) and `trackers_loaded` (the
advertising, analytics and session-recording companies whose code the page loads).

## What each add-on checks

**Environment** (`addons/page.py`, `green.py`, `eprel.py`, `ecolabel.py`): what the page itself states about this
product, as facts with the page as the source and the check's date: green claims and what backs them, named
certifications ("claimed, not verified"), materials, the French repairability or durability index, spare parts,
"not recyclable", take-back programs, EPD or footprint citations, packaging claims ("claimed, not verified"), where it
ships from against the shop's market (with the straight-line distance between the countries, never a route and never
the shopper's location); and the registers: the EU energy label and repairability class (EPREL, by the registration
number on the page) and the EU Ecolabel catalogue (barcode or license number).

**Ethics** (`addons/entities.py`): the legal names the page gives for the company behind the offer (its Organization
data's legal name, its business name with a legal form, "<name> <legal form>" in its imprint and copyright lines),
matched exactly against the UFLPA Entity List and the OFAC SDN list. A wrong match is defamatory, so: legal names
only, the whole name (never a part of a longer one), exact after folding case, accents, punctuation and legal-form
spellings; listed names need two non-legal-form words and nine letters; brands, display names and seller nicknames are
never matched.

**Data** (`addons/data.py`, `trackers.py`, `policy.py`, and `facts/signup.py` for the page facts): the page's sign-up
forms outside checkout, account and login areas (what each asks for, by kind, never a value; its checkboxes as the
page ticks them; the visible text the shop wrote around it), its cookie banner, the scripts and resources it loads from
other companies, and whether it is served over HTTPS. For a request that turns Data on, the shop's own privacy policy
is read once (see "Cost"). The extension needs to send `signup_forms` and `cookie_banner` (its reader ports
`facts/signup.py`); until it does, its checks have the scripts only. A tag a script injects later (a tag manager) is
only seen in a page the extension read after it ran.

## Sources and licenses

| Source | Add-on | How it is used | License / terms |
| --- | --- | --- | --- |
| The page itself | all | Its text, markup, forms, scripts | — |
| EU energy label database (EPREL), `eprel.ec.europa.eu/api/product/{id}` | Environment | One GET per check, only with a registration number on the page; cached 7 days per process; only the number is sent | Commission reuse policy (Decision 2011/833/EU, reuse with the source acknowledged); EPREL's own terms page not found |
| EU Ecolabel catalogue (ECAT) export, data.europa.eu `eu-ecolabel-products` | Environment | Local copy (`ecolabel_index.json.gz`) | CC BY 4.0 (attribution: European Commission) |
| UFLPA Entity List, `dhs.gov/uflpa-entity-list` | Ethics | Local copy (`entities_index.json.gz`), with effective dates | US government work, public domain (17 U.S.C. 105) |
| OFAC SDN list, `treasury.gov/ofac/downloads/sdn.csv` + `alt.csv` | Ethics | Same copy; entities only, with aliases | US government work, public domain |
| California Data Broker Registry, `cppa.ca.gov/data_broker_registry/` | Data | Local copy (`brokers_index.json.gz`): each broker's name and website domain | Public domain under the State of California's conditions of use (`ca.gov/legal/conditions-of-use`) |
| Unfret's list of tracking hosts (`addons/trackers.py`) | Data | Which company serves a script or pixel host and what for | Written by hand from each company's tag documentation; MIT with the code |
| The shop's privacy policy | Data | Read on request (Data on), see below | The shop's own page, read like the claim audit reads shop pages |

Not used, because their licenses don't allow commercial use or require share-alike: EasyPrivacy (GPL / CC BY-SA),
DuckDuckGo Tracker Radar (non-commercial), Disconnect's tracking protection list (CC BY-NC-SA) and Ghostery's
TrackerDB (CC BY-NC-SA). `make addons-data` rewrites the three local copies; the monthly "Vendored data" job fails when
a copy is over 35 days old.

## Cost

- **Environment and Ethics: no LLM call**, EUR 0.000 per check. CPU: 1–10 ms per page on the test shop's pages
  (earlier, 4.2–4.7 ms on average over 4,103 corpus pages for the Environment and Ethics rules). One network call at
  most: EPREL, only with a registration number on the page (0.05–0.12 s, bounded by `UNFRET_ADDONS_EPREL_TIMEOUT_S`,
  in parallel with the level judge); and a link next to a green claim, one cached request
  (`UNFRET_ADDONS_EVIDENCE_LOOKUP`). The local copies take about 0.55 MB on disk and about 40 MB of memory once
  loaded (on the first deep check of a process).
- **Data: no LLM call for the page rules and trackers.** The privacy policy is read only for a request that turns
  Data on: one call to `UNFRET_LLM_MODEL` (`UNFRET_ADDONS_PRIVACY_POLICY_MODEL=llm`, about EUR 0.0002 a read; `claims`
  uses the claim audit's model, about EUR 0.003, with fewer processors mistaken for marketing partners), at most
  `UNFRET_ADDONS_PRIVACY_POLICY_CHARS` (6,000) characters, **once per policy address a week** (the store-level fact
  cache keeps only the answer, the quoted sentence and the company). Off with `UNFRET_ADDONS_PRIVACY_POLICY`.

## Settings

`UNFRET_ADDONS` (on: every deep check collects the facts), `UNFRET_ADDONS_EPREL_LOOKUP`,
`UNFRET_ADDONS_EPREL_TIMEOUT_S`, `UNFRET_ADDONS_EVIDENCE_LOOKUP`, `UNFRET_ADDONS_PRIVACY_POLICY`,
`UNFRET_ADDONS_PRIVACY_POLICY_MODEL` (`llm` or `claims`), `UNFRET_ADDONS_PRIVACY_POLICY_CHARS`.

## Left out, and why

- **Decisions by name** (environmental, data protection, labor): no machine-readable dataset that names companies and
  allows reuse was chosen yet; levels 4 of Environment and Data, and levels 1–3 of Ethics, have no source in this
  version.
- **Other ethics sources** (ownership chains, lobbying, fines, reports from Wikipedia or a curated crawl): not decided.
- **EU consolidated sanctions list**: its files need an EU Login account. **UN Security Council list**: its terms of
  use aren't confirmed for commercial reuse.
- **Certifier databases** (FSC, GOTS, OEKO-TEX, Textile Exchange): no documented terms or APIs; shown as "claimed, not
  verified".
- **Production energy**: rarely published; only cited EPDs or footprints are noted, never estimated.
- **The shopper's location**: never used for shipping distance.
- **Many advertising trackers as a concern**: shown as a note only; the number at which it would count is a decision
  for later.
