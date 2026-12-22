.PHONY: shop-templates levels help install lint audit android-release retire-passes free-pool nicknames test test-unit test-integration test-expansion e2e db-up db-down run docker-up clean corpus eu-shops url-list thuiswinkel-list remove-source balance new-classes markets opinions split label reports eval accuracy golden golden-set train model-release bump vat-rates-check safety-gate safety-gate-check addons-data addons-data-check deep-review deep-label-test deep-label-gold llm-label
.DEFAULT_GOAL := help

TEST_DB_CONTAINER = unfret-test-postgres
TEST_DB_URI = postgresql://unfret:unfret@localhost:55432/unfret

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-18s\033[0m %s\n", $$1, $$2}'

install:  ## Install the package with dev dependencies and pre-commit hooks
	uv sync --all-groups
	uv run pre-commit install

lint:  ## Run all pre-commit hooks (ruff, mypy, pydoclint, ...) on every file
	uv run pre-commit run --all-files

# orjson's advisories PYSEC-2026-4403..4406 (seen 2026-12-11) name every release up to 3.13.0, the newest, and no
# fixed one. Only langgraph-sdk's remote client and langsmith's tracing import it; the app uses neither (tracing is
# forced off in unfret.llm), so nothing calls orjson on a page's or a request's data. Ignored with the owner's OK:
# drop these four once a fixed orjson exists, and bump it.
# Pillow's CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9, seen 2026-12-22) is in ImageMath's integer divide and modulo, and
# names 13.0.0, the newest, with no fixed release. Unfret never calls ImageMath (only Image, ImageOps, ImageDraw and
# ImageFont), so it isn't reachable from Unfret. Ignored with the owner's OK (2026-12-22): drop it once a fixed Pillow
# exists, and bump it.
AUDIT_IGNORE = --ignore-vuln PYSEC-2026-4403 --ignore-vuln PYSEC-2026-4404 --ignore-vuln PYSEC-2026-4405 \
	--ignore-vuln PYSEC-2026-4406 --ignore-vuln CVE-2026-137940

audit:  ## Check the locked dependencies for known vulnerabilities (pip-audit)
	uv export --frozen --all-groups --no-hashes --no-emit-project > .audit-requirements.txt
	uv export --project mcp --frozen --all-groups --no-hashes --no-emit-project > .audit-requirements-mcp.txt
	uv export --project clients/python --frozen --all-groups --no-hashes --no-emit-project > .audit-requirements-client.txt
	@# One run per environment: both lock the MCP SDK and its dependencies, and pip-audit refuses a package twice.
	@# Its own cache directory: platformdirs 4.14.8 refuses a ~/.cache that another user can write (the CI runner's).
	status=0; \
		uvx pip-audit -r .audit-requirements.txt --no-deps --disable-pip --cache-dir .audit-cache $(AUDIT_IGNORE) || status=1; \
		uvx pip-audit -r .audit-requirements-mcp.txt --no-deps --disable-pip --cache-dir .audit-cache $(AUDIT_IGNORE) || status=1; \
		uvx pip-audit -r .audit-requirements-client.txt --no-deps --disable-pip --cache-dir .audit-cache $(AUDIT_IGNORE) || status=1; \
		rm -f .audit-requirements.txt .audit-requirements-mcp.txt .audit-requirements-client.txt; exit $$status

vat-rates-check:  ## Compare the vendored Cloudflare ranges with their source (monthly; exit 1 on change)
	uv run scripts/update_cloudflare_ips.py --check

safety-gate:  ## Add the EU Safety Gate's new weekly reports to the vendored index (review the diff, then commit)
	uv run scripts/update_safety_gate.py

shop-templates:  ## Rebuild the shop-template index from the corpus's train split into its private model store (<corpus>/models/; commit it there, deploys mount it); ARGS=evaluate for held-out numbers
	uv run python -m evals.shop_templates $(or $(ARGS),build)

safety-gate-check:  ## Exit 1 when the Commission published Safety Gate reports the vendored index lacks (monthly)
	uv run scripts/update_safety_gate.py --check

addons-data:  ## Refresh the add-ons' local copies: EU Ecolabel, UFLPA, OFAC SDN, CA data brokers (review the diff, then commit)
	uv run scripts/update_addons_data.py

addons-data-check:  ## Exit 1 when an add-ons' local copy is more than 35 days old (monthly)
	uv run scripts/update_addons_data.py --check

test-unit:  ## Run unit tests (no external services needed)
	uv run pytest tests/unit

test-integration: db-up  ## Run integration tests against a throwaway Postgres container
	UNFRET_TEST_POSTGRES_URI=$(TEST_DB_URI) uv run pytest tests/integration

test: db-up  ## Run the full test suite, then the unit tests again with the expansion classes on
	UNFRET_TEST_POSTGRES_URI=$(TEST_DB_URI) uv run pytest
	$(MAKE) test-expansion

test-expansion:  ## Unit tests with UNFRET_EXPANSION_CLASSES on (product results must not change)
	UNFRET_EXPANSION_CLASSES=true uv run pytest tests/unit --no-cov -q

e2e:  ## The engine's end-to-end sweep against dev (free checks, no money): UNFRET_E2E_* (README)
	uv run pytest -m e2e tests/e2e -x --no-cov -p no:cacheprovider -v

corpus:  ## Build the eval corpus from public datasets (into UNFRET_CORPUS_DIR)
	uv run python -m evals.sources.beyondphish
	uv run python -m evals.sources.amazon2023
	uv run python -m evals.sources.mendeley

eu-shops:  ## Add legitimate EU shops to the corpus, fetched live (robots.txt respected; no LLM calls)
	uv run python -m evals.sources.eu_shops

url-list:  ## A dated URL list with one label: ARGS="snapshot --name N --from FILE" (new entries go to test), then ARGS="collect --name N --prefix P --dataset D --level-bound 0-3 --hold-out 50" (live, else archived; robots.txt respected)
	uv run python -m evals.sources.url_list $(ARGS)

remove-source:  ## Remove a source from the corpus completely (pages, labels, per-page rows, URL lists): ARGS="--dataset D [--list N] [--dry-run]"; retrain after
	uv run python -m evals.remove_source $(ARGS)

thuiswinkel-list:  ## Read the Thuiswinkel Waarborg member list into the corpus as a dated URL list (raw/url_lists/; robots.txt respected)
	uv run python -m evals.sources.thuiswinkel

balance:  ## Add archived product pages of established US shops (legit) and ČOI-warned shops (scam), strict second opinion, split
	uv run python -m evals.sources.us_shops
	uv run python -m evals.sources.coi_shops
	for d in us-established-shops coi-risky-eshops; do uv run python -m evals.second_opinion --dataset $$d; done
	uv run python -m evals.split

new-classes:  ## Collect labelled p2p and service pages (pattern sources, synthetic, ACM, OSM), then second opinion and split
	uv run python -m evals.sources.patterns
	uv run python -m evals.sources.p2p_ads
	uv run python -m evals.sources.service_pages
	uv run python -m evals.sources.acm_traders
	uv run python -m evals.sources.osm_trades
	for c in p2p_listing service_site service_listing; do uv run python -m evals.second_opinion --class $$c; done
	uv run python -m evals.split

deep-candidates:  ## Collect unlabelled candidate pages for the deep check's new findings (live, robots.txt respected; DEEP_ARGS="--pool coi-recent --target coi-recent=130")
	uv run python -m evals.sources.deep_candidates $(DEEP_ARGS)

new-findings:  ## The claim audit and photo check on every corpus product page, recorded (features for evals.train --extra-features; NEW_ARGS="--budget-eur 55 --limit 200")
	uv run python -m evals.new_findings $(NEW_ARGS)

deep-check:  ## Deep-check the candidates, recording LLM answers in the corpus, within a budget (DEEP_ARGS="--budget-eur 25 --limit 100")
	uv run python -m evals.candidates check $(DEEP_ARGS)

deep-queue:  ## Order the checked candidates for labelling: new finding + unsure scorer, then disagreements, then a random slice
	uv run python -m evals.candidates queue $(DEEP_ARGS)

deep-label:  ## Label the next batch: the page's overall risk level (0-4, higher is worse) and each new finding, one keypress each, Enter accepts the LLM labeller's proposal; 1 in 5 blind (BATCH=50)
	uv run python -m evals.candidates label --batch $(or $(BATCH),50)

deep-review:  ## Check the LLM labeller's labels: its unsure pages, then a random audit sample (blind) (BATCH=50)
	uv run python -m evals.candidates label --review --batch $(or $(BATCH),50)

deep-label-test:  ## Label the human-only test set the LLM labeller never labels (BATCH=50)
	uv run python -m evals.candidates label --test-set --batch $(or $(BATCH),50)

deep-label-gold:  ## Label the human gold set blind: the page and its findings only, overall level 0-4 and each finding (BATCH=50)
	uv run python -m evals.candidates label --gold --batch $(or $(BATCH),50)

llm-label:  ## LLM-label the deep-label queue with overall levels after validating on the human labels (LLM_LABEL_ARGS="label --model glm-5.3 --pages 600 --relevel", or "second-opinion --model glm-5.3 --reasoning medium --budget-eur 52", or "agreed --ids F --name N --model M1 --model M2")
	uv run python -m evals.llm_label $(or $(LLM_LABEL_ARGS),validate --model glm-5.3)

levels:  ## Risk levels: the ordinal level classifier (LEVELS_ARGS="train --dry-run", "train --labels claude_labels.jsonl --features F", "evaluate --model M --features F --split gold-cal") or the level judge vs the labels ("compare --budget-eur 5")
	uv run python -m evals.levels $(or $(LEVELS_ARGS),train --dry-run)

markets:  ## Per-market metrics (EU, US, other) of the shipped scorers; no LLM calls (MARKETS_ARGS="--train")
	uv run python -m evals.markets $(MARKETS_ARGS)

opinions:  ## Get the LLM second opinion on every corpus page and rebuild the review queue
	uv run python -m evals.second_opinion

split:  ## Assign the fixed train/test split (rule-only labels never go to test)
	uv run python -m evals.split

label:  ## Work through the review queue, one keypress per page
	uv run python -m evals.label

reports:  ## Label reported results into the corpus: confident proposals in bulk, then one by one (UNFRET_URL, UNFRET_ADMIN_TOKEN[_FILE]; REPORTS_ARGS="--min-confidence 0.9 --no-bulk --order confidence --agreement reporter")
	uv run python -m evals.reports $(REPORTS_ARGS)

free-pool:  ## The free pool, or add donations by hand, one ledger entry each: ARGS="add 25 10 --note 'Revolut, 25 Nov'" (UNFRET_URL, UNFRET_ADMIN_TOKEN[_FILE])
	uv run python -m unfret.admin_cli free-pool $(ARGS)

retire-passes:  ## Retire every pass made before a moment (dry run unless --confirm): ARGS="--before ISO [--keep ID | --keep-from FILE]... [--confirm]"
	uv run python -m unfret.admin_cli retire-passes $(ARGS)

nicknames:  ## Review leaderboard nicknames for /live (UNFRET_URL, UNFRET_ADMIN_TOKEN[_FILE]): ARGS="list" | "approve NAME" | "reject NAME"
	uv run python -m unfret.nicknames_cli $(ARGS)

eval:  ## Score the pipeline on the corpus (EVAL_ARGS="--limit 200 --replay")
	uv run python -m evals.run $(EVAL_ARGS)

train:  ## Retrain the scorer into the private model store <corpus>/models/<version>/, never src/ (TRAIN_ARGS="--ship C [--quick]")
	uv run python -m evals.train $(TRAIN_ARGS)

model-release:  ## Point the model store's current.json at retrained scorers (RELEASE_ARGS="--model V [--quick V]"; none: baseline)
	uv run python -m evals.release current $(RELEASE_ARGS)

golden-set:  ## Collect the golden set: product pages of well-known sellers from the corpus's private seed list (live, else archived)
	uv run python -m evals.sources.golden $(GOLDEN_SET_ARGS)

golden:  ## False alarms on the golden set, both tiers: no Serious concerns, under 5% Worth a look or worse (GOLDEN_ARGS="--replay --split test")
	uv run python -m evals.golden $(GOLDEN_ARGS)

android-release:  ## Put a signed Android release on /android (TAG=v0.1.0, or a beta: TAG=v0.1.0-beta.1): checks the APK against its release.json, writes static/android-release.json
	uv run python -m unfret.android_release $(TAG)

accuracy:  ## Replay the corpus (recorded LLM answers only): the /accuracy page's numbers, or a retrained scorer's with UNFRET_MODEL_PATH (ACCURACY_ARGS="--reuse STAMP" | "--publish VERSION")
	uv run python -m evals.accuracy $(ACCURACY_ARGS)

db-up:  ## Start the test Postgres container (port 55432)
	@docker inspect $(TEST_DB_CONTAINER) >/dev/null 2>&1 || docker run -d --rm --name $(TEST_DB_CONTAINER) \
		-e POSTGRES_USER=unfret -e POSTGRES_PASSWORD=unfret -e POSTGRES_DB=unfret -p 55432:5432 postgres:17-alpine >/dev/null
	@until docker exec $(TEST_DB_CONTAINER) pg_isready -U unfret -q; do sleep 1; done

db-down:  ## Stop the test Postgres container
	-docker stop $(TEST_DB_CONTAINER)

run:  ## Run the API locally with auto-reload (needs Postgres, see docker-up)
	uv run uvicorn unfret.main:app --reload --port 8080

docker-up:  ## Build and start the API + Postgres with docker compose
	docker compose up --build

bump:  ## Cut a release: VERSION=x.y.z sets the version and dates the CHANGELOG (no commit, tag or deploy)
	@test -n "$(VERSION)" || (echo "usage: make bump VERSION=x.y.z" && exit 1)
	uv run scripts/bump_version.py $(VERSION)
	uv lock

clean:  ## Remove build, test and cache artifacts
	rm -rf build/ dist/ *.egg-info .coverage coverage.xml htmlcov/ .pytest_cache/ .mypy_cache/ .ruff_cache/
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
