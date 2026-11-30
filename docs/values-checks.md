# Values checks: Environment, Human rights & ethics

Optional topics on top of the consumer-protection check (`src/unfret/values/`). Off by default; a shopper ticks them
in the extension's or app's settings (kept on the device only), a developer sends them as an API option
(`values: ["environment", "human_rights"]`). The ticks are plain on/off flags sent with a check and never stored.

## Effect on the level

Applied per request after the scorer and the level judge, like the protection modifier (`unfret.values.apply`):

- A ticked topic with a finding whose `effect` is `raises` moves the overall level up **one step at most** and
  **never above 2**. Values never make level 3 or 4. Example: pushy sales alone is level 1; with Environment ticked
  and a sourced "energy class G" finding it is level 2, and the card says "Raised to 2 because Environment is on: …".
  A raised level has its own label, "Level 2 · Raised for Environment" (Floris, 2026-11-30), never the level's usual
  name, and `risk.raised_by` lists the topics behind it.
- Positive facts (`positive`) and notes (`note`) are shown and never move the level.
- No data means no finding; a topic that isn't ticked changes nothing and isn't shown. A ticked topic without a
  finding says "no public data found for this product".
- `risk_score` and `action` of `POST /v1/check` never change: they stay the consumer-protection answer.

Every deep check collects every topic's findings, so the cached result is the same whoever asked; the result cache
and the label token keep the verdict **without** the ticked topics applied, so nothing kept says which topics anyone
ticked. A shopper who makes a result public shares what they were shown (a share names no one). Quick checks
collect none.

## Sources

| Source | Topic, sub-topic | How it is used | Licence / terms | Matching |
| --- | --- | --- | --- | --- |
| EU energy label database (EPREL), `eprel.ec.europa.eu/api/product/{id}` | Environment: energy label, EU repairability class (phones, tablets) | One GET per check, only when the page shows a registration number (the label's QR link, a link to the model's EPREL page, or "EPREL 123456"); cached per process for 7 days; only the number is sent. No bulk copy: the bulk API needs a key. | Commission reuse policy (Decision 2011/833/EU: reuse with the source acknowledged). The EPREL-specific terms page was not found; to confirm. | The model's own registry ID. Records of suppliers EPREL hasn't verified are not used. |
| EU Ecolabel catalogue (ECAT) export, data.europa.eu `eu-ecolabel-products` | Environment: EU Ecolabel | Local copy (`ecolabel_index.json.gz`), monthly. | **CC BY 4.0** (attribution: European Commission) | A valid barcode on the page equal to a catalogue barcode; or a licence number ("NL/020/001") near a mention of the label, in the catalogue. Not found: a note (the catalogue says it may be incomplete). |
| UFLPA Entity List, `dhs.gov/uflpa-entity-list` | Human rights: forced labour | Local copy (`entities_index.json.gz`), monthly; entities with their effective date. | US government work, public domain (17 U.S.C. 105) | Exact legal name (see below). |
| OFAC SDN list, `treasury.gov/ofac/downloads/sdn.csv` + `alt.csv` | Human rights: sanctions | Same copy; entities only (no people, vessels or aircraft), with aliases. The list gives no designation date: the card shows the copy's date. | US government work, public domain | Exact legal name. |
| The page itself | Environment: generic green claims (Directive 2024/825), named certifications, materials, French repairability/durability index, spare parts, "not recyclable", take-back, EPD/footprint citations, ship-from vs the shop's market | Page-stated facts about this product, quoted; source "The page", dated the day of the check. | — | Regular expressions on the page's own text (reviews removed). |

`make values-data` rewrites both local copies; the monthly "Vendored data" job fails when a copy is over 35 days old.

## Entity matching (the defamation risk)

A wrong match is defamatory, so only a page's **legal names** are matched: its Organization data's `legalName`, its
business name with a legal form, and "<name> <legal form>" phrases in its imprint and copyright lines. Every candidate
ends in a legal form (Co., Ltd., LLC, GmbH, B.V., …), is taken whole (never a shorter part of a longer name), and must
equal a listed name or alias exactly after folding case, accents and punctuation and writing legal forms one way
("Company Limited" = "Co., Ltd."). Listed names need two non-legal-form words and nine letters. Brands, display names
and seller nicknames are never matched. The text is only what the list says: "<Name> is on the US UFLPA Entity List
since 2024-11-25; the page names it as the company behind the offer (…)".

## Green claims: backed or not (Floris, 2026-11-30)

Not certification for its own sake, but a claim must be verifiable somehow (`src/unfret/values/green.py`). Only the
shop's own words about the product count: the title, the structured and meta description and 4,000 characters of the
cleaned page from the title on (buy area, description, specs); not the footer, blog, supplier links or reviews. A
generic claim is **backed**, and shown as a positive ("Backed by: 100% recycled aluminium (materials)"), when any of
these holds:

1. **Materials** the page states support it (`SUPPORTS`: recycled metals, plastics and fibres; organic cotton, linen,
   hemp; natural, plastic-free materials such as solid wood, cork, glass, stainless steel; energy class A or ENERGY
   STAR for low-energy claims). A wholly synthetic composition contradicts a claim: "The page says 'recycled' but
   lists 100% polyester".
2. **An explanation with specifics** near the claim: a number with a comparison or a measured quantity ("40% less
   water than conventional dyeing", "2.1 kg CO2e").
3. **A link to evidence** within 1,500 characters of the claim in the page's HTML (a report, LCA, EPD, impact or
   certificate page, a PDF) that resolves and names the product's brand, a title word or a stated material: one cached
   request through `fetch_public` (`UNFRET_VALUES_EVIDENCE_LOOKUP`). Only on pages whose HTML Unfret has (the link
   checker, the API); the extension and the app send the page's text, so their checks don't use this path.
4. **A recognised certification** (`SCHEMES`: EU Ecolabel, FSC, PEFC, GOTS, OEKO-TEX, Fairtrade, Blue Angel, Nordic
   Swan, Cradle to Cradle, GRS, RCS, B Corp, EU organic, ENERGY STAR, bluesign), with its licence number when it
   shows one in the scheme's format, or an EU Ecolabel catalogue match. A badge from no recognised scheme ("Eco
   Certified ✓") backs nothing: "The page shows an 'eco certified' badge that isn't from a recognised scheme".

With none of the four: "The page calls the product 'eco-friendly' without saying why".

## What raises (when the topic is ticked)

| Finding | Raises when |
| --- | --- |
| EU energy label | the class is one of the two worst on its scale (F, G on A–G); the best two are positive |
| EU repairability class | D or E; A or B positive |
| French repairability/durability index | under 4/10; 8/10 or more positive |
| Generic green claim | "eco-friendly", "climate neutral", … in the shop's own words about the product, with none of the four backings below |
| Material contradicts a claim | "recycled", "organic", "biodegradable", "plastic-free" or a generic claim on a wholly synthetic composition ("100% polyester") with nothing recycled or organic stated |
| Badge without a scheme | "Eco Certified", "Green approved", … that isn't one of the recognised schemes |
| Ships from another continent | the page's ship-from is in Asia and the shop's market (currency, domain) is Europe or the Americas; EU stock for a European shop is positive |
| UFLPA or OFAC SDN | an exact legal-name match |

Everything else is a note: certifications named on the page ("claimed, not verified": FSC, GOTS, OEKO-TEX, GRS, RCS,
Fairtrade and others have no open bulk registry), an Ecolabel licence the catalogue doesn't list, materials, "not
recyclable", take-back programmes, EPD or footprint citations.

## Left out, and why

- **EU consolidated sanctions list**: its files now require an EU Login account (the public token link redirects to
  the login page). Can be added once an account's download link is configured.
- **UN Security Council consolidated list**: freely downloadable, but its terms of use were not confirmed for
  commercial reuse (the paid API).
- **Court and regulator rulings, greenwashing decisions**: no machine-readable dataset that names companies; a
  hand-kept list would need legal review per entry.
- **Certifier databases** (FSC, GOTS, OEKO-TEX Label Check, Textile Exchange): per-check lookups on websites without
  documented terms or APIs; shown as "claimed, not verified".
- **Production energy**: rarely published; only cited EPDs or footprints are noted, never estimated.
- **Shipping by the shopper's location**: never used (Unfret doesn't store it, and no location input is added).

## Cost

No LLM call: €0.000 of the public €0.03 per deep check. CPU: 4.2–4.7 ms per page on average over the 4,103 corpus pages
(the EPREL lookups included). The one network call (EPREL, only with a registration number on the page) took
0.05–0.12 s, runs alongside the level judge and is bounded by `UNFRET_VALUES_EPREL_TIMEOUT_S` (5 s). The local copies
take 0.5 MB on disk and about 40 MB of memory once loaded (1.4 s, on the first deep check of a process).

## On the corpus (2026-11-30, 4,103 pages, 3,048 product pages)

| Sub-topic | Pages with a finding | Raising |
| --- | --- | --- |
| Materials stated | 451 | never (note) |
| Green claim, unbacked (rule of 2026-11-30) | 61 | 61 (18 of a 20-page sample are the shop's claim about the product on sale; 2 were about another product in a list or about packaging) |
| Green claim, backed (materials, specifics, link or scheme) | 25 | never (positive) |
| Badge from no recognised scheme | 2 | 2 (1 a badge, 1 an "Eco-Certified" ingredient) |
| Material contradicts a claim | 0 | — (3 candidates said "recycled" next to the material in Dutch or German; now read as backing) |
| Certification named, not verified | 34 | never |
| EU energy label (EPREL) | 3 | 0 (all class A or B) |
| EU repairability class (EPREL) | 3 | 0 (all C) |
| EU Ecolabel verified | 0 | — |
| Ship-from on another continent | 0 | — (few pages state a ship-from) |
| UFLPA / OFAC SDN | 0 | — (76 of 800 sampled pages give a legal name; none listed) |

One Environment finding or more on 543 pages (13%); a raising one on 93 (2%) under the first green-claim rule, 63
under the backed-or-not rule (61 unbacked claims, 2 badges; 13 of the unbacked pages have an evidence-like link near
the claim that a live check would follow). Human rights: none. Entity matching on
200 sampled list names written into a copyright line: 198 found, none matched another entity; the same names with
one letter changed, or with a word in front, matched nothing.
