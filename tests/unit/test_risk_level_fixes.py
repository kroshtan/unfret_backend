"""
The risk level on pages built to fool it: a Safety Gate alert on a "Looks fine" page, recourse faked with page words,
a bank-transfer-only shop, and a content read that timed out. Each starts from a concrete page.
"""

import asyncio
import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from unfret import card, graph, level_judge, levels, result_cache, safety_gate, scoring, shopper
from unfret.facts import PageFacts, parse_page
from unfret.graph import SKILLS
from unfret.graph.skills import UNAVAILABLE
from unfret.graph.skills.content import ContentSkill
from unfret.graph.skills.payment_methods import PaymentMethodsSkill
from unfret.graph.skills.safety_gate import SafetyGateSkill
from unfret.graph.state import Finding

URL = "https://shop.example/products/jacket"
# What a well-kept shop shows: the scorer calls it "Looks fine".
CLEAN = {"eu_registry.vat_valid": 1.0, "eu_registry.imprint": 1.0, "domain_age.age_years": 9.0}


def page(body: str, head: str = "") -> str:
    return f"<html><head><title>Baby jacket</title>{head}</head><body>{body}</body></html>"


def skill_state(facts: PageFacts) -> Any:
    return {
        "page_content": "",
        "url": URL,
        "flags": [],
        "facts": facts,
        "cleaned_content": "",
        "page_type": "storefront",
    }


def looks_fine(features: dict[str, float], findings: list[Finding], facts: PageFacts) -> dict[str, Any]:
    """A verdict the scorer put at "Looks fine" (score 90), with its card and level."""
    v = shopper.build(90, features=features, findings=findings, facts=facts, page_type="storefront", confidence=0.9)
    assert v.band == "reliable"
    st = {"features": features, "findings": findings, "facts": facts, "page_type": "storefront", "url": URL}
    return card.complete(v.model_dump(), st, available=SKILLS, applicable=SKILLS)  # type: ignore[arg-type]


# ── 1 and 2: a Safety Gate alert on a page that otherwise looks fine ─────────────────────────────────────────

ALERTS = {
    "updated": "2026-11-15",
    "reports": ["Report-2026-45"],
    "alerts": [
        [10118633, "SR/03208/26", "2026-11-10", "Jojo Maman Bébé", "Baby Jacket Flower", "C52-683-145-000161",
         ["05054298241091"], "Children's jacket", "Chemical, Environment", "Serious risk"],
    ],
}  # fmt: skip
RECALLED = page(
    "<h1>Baby jacket with flowers</h1><p>Soft, warm and washable. EUR 39.</p>",
    '<script type="application/ld+json">{"@type": "Product", "name": "Baby jacket", "gtin13": "5054298241091"}'
    "</script>",
)


@pytest.fixture
async def recalled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[dict[str, Any], Any]:
    path = tmp_path / "index.json.gz"
    path.write_bytes(gzip.compress(json.dumps(ALERTS).encode()))
    gate = safety_gate.index(path)
    monkeypatch.setattr(safety_gate, "index", lambda path=None: gate)
    facts, text = parse_page(RECALLED, URL)
    out = await SafetyGateSkill().run(skill_state(facts))
    features = CLEAN | out["features"]
    verdict = looks_fine(features, out["findings"], facts)
    st = {
        "features": features,
        "findings": out["findings"],
        "facts": facts,
        "page_type": "storefront",
        "url": URL,
        "cleaned_content": text,
        "assessment": {"risk_score": 0.08, "confidence": 0.9},
    }
    return verdict, st


async def test_a_safety_gate_alert_is_never_hidden_behind_looks_fine(recalled: tuple[dict[str, Any], Any]) -> None:
    verdict, _ = recalled
    assert verdict["band"] == "reliable"  # the scorer gives Safety Gate no weight
    risk = verdict["risk"]
    assert risk["level"] >= 3 and "safety_gate_alert" in [b["type"] for b in risk["because"]]
    assert risk["source"] == "band"


async def test_the_judge_sees_every_finding_and_runs_on_a_looks_fine_page(
    recalled: tuple[dict[str, Any], Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    verdict, st = recalled
    inputs = level_judge.inputs_from_state(st, verdict)
    assert "safety_gate_alert" in [r["type"] for r in inputs["reasons"]]
    assert level_judge.gate(inputs, levels.NONE) == "disagrees"  # level 4 found, the classifier says no concern

    async def fake(**kwargs: Any) -> tuple[levels.Risk, level_judge.JudgeAnswer, dict[str, int]]:
        answer = level_judge.JudgeAnswer(level=4, used=["safety_gate_alert"], confidence=0.9)
        return level_judge.to_risk(answer, kwargs["reasons"], []), answer, {}

    monkeypatch.setattr(level_judge, "judge", fake)
    risk = (await graph._level_judged(st, verdict))["risk"]
    assert (risk["source"], risk["level"], risk["judged"], risk["changed_from"]) == ("judge", 4, "disagrees", 0)


@pytest.mark.parametrize("failure", ["error", "timeout"])
async def test_a_failing_or_slow_judge_keeps_the_findings_level(
    recalled: tuple[dict[str, Any], Any], monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    verdict, st = recalled

    async def broken(**_: Any) -> None:
        if failure == "timeout":
            await asyncio.sleep(10)
        raise RuntimeError("down")

    monkeypatch.setattr(level_judge, "judge", broken)
    monkeypatch.setattr(graph.settings, "level_judge_timeout_s", 0.01)
    kept = await graph._level_judged(st, verdict)
    assert kept == verdict and kept["risk"]["level"] >= 3  # never below what the findings support


def test_looks_fine_stays_no_concern_without_a_finding_seen() -> None:
    # Things missing from the page, and a claim that only contradicts the page, are the scorer's to weigh.
    assert levels.from_band("reliable", ["missing_trust_info", "no_imprint", "countdown"]).level == levels.NONE
    told = levels.from_band("reliable", ["claim_contradicted"], told_only=["claim_contradicted"])
    assert told.level == levels.NONE
    assert frozenset(shopper.ABSENCE_REASONS) == levels.ABSENCES
    lifted = levels.from_band("reliable", ["invalid_vat", "countdown"])
    assert lifted.level == 4 and lifted.because[0].type == "invalid_vat"  # the level its finding points at


# ── 4: recourse needs evidence the method is offered ─────────────────────────────────────────────────────────

BANK_ONLY = page(
    "<h1>Baby jacket</h1><p>EUR 19 (was EUR 89).</p>"
    "<p>Payment: by bank transfer to IBAN NL91 ABNA 0417 1643 00. We ship once the money is in.</p>"
)
HIDDEN_PAYPAL = page(
    "<h1>Baby jacket</h1><p>EUR 19.</p><p>Payment: by bank transfer to IBAN NL91 ABNA 0417 1643 00.</p>"
    '<div style="display:none">We accept Visa, Mastercard and PayPal with buyer protection.</div>'
    '<img src="paypal.png" alt="PayPal" hidden>'
)
FREE_TEXT_PAYPAL = page(
    "<h1>Baby jacket</h1><p>Payment: bank transfer. PayPal coming soon, and of course Visa.</p>",
)
PAYMENT_ICONS = page(
    "<h1>Baby jacket</h1><p>Pay by bank transfer or card.</p>"
    '<footer><ul class="list-payment"><li><svg role="img"><title>Visa</title></svg></li>'
    '<li><img src="pp.svg" alt="PayPal"></li></ul></footer>'
)
STRUCTURED = page(
    "<h1>Baby jacket</h1><p>Bank transfer accepted.</p>",
    '<script type="application/ld+json">{"@type": "Store", "name": "Shop", "paymentAccepted": "Credit Card, Cash"}'
    "</script>",
)


async def payments(html: str) -> tuple[PageFacts, dict[str, float], list[Finding]]:
    facts, _ = parse_page(html, URL)
    out = await PaymentMethodsSkill().run(skill_state(facts))
    return facts, out["features"], out["findings"]


async def test_a_bank_transfer_only_shop_raises_the_level() -> None:
    facts, features, findings = await payments(BANK_ONLY)
    assert facts.payment_methods == ["bank_transfer"]
    assert features["payment_methods.irreversible_only"] == 1.0
    v = shopper.build(45, features=features, findings=findings, facts=facts, page_type="storefront")
    risk = levels.from_band(v.band, [r.type for r in v.reasons], positive_types=[p.type for p in v.positives])
    assert risk.modifier is not None and risk.modifier.direction == "raised"
    assert risk.modifier.type == "irreversible_payment_only"


async def test_hidden_payment_words_neither_clear_the_warning_nor_lower_the_level() -> None:
    facts, features, findings = await payments(HIDDEN_PAYPAL)
    assert facts.payment_methods == ["bank_transfer"] and facts.payment_offered == []
    assert features["payment_methods.irreversible_only"] == 1.0
    assert features["payment_methods.protected"] == 0.0
    assert [f.type for f in findings] == ["irreversible_payment_only"]


async def test_free_text_clears_only_irreversible_but_is_no_recourse() -> None:
    facts, features, findings = await payments(FREE_TEXT_PAYPAL)
    assert set(facts.payment_methods) == {"paypal", "visa", "bank_transfer"} and facts.payment_offered == []
    assert features["payment_methods.irreversible_only"] == 0.0  # no false alarm on a shop that lists cards
    assert features["payment_methods.protected"] == 0.0 and findings == []  # but no "buyer protection" either
    v = shopper.build(45, features=features, findings=findings, facts=facts, page_type="storefront")
    assert "protected_payment" not in [p.type for p in v.positives]


@pytest.mark.parametrize("html", [PAYMENT_ICONS, STRUCTURED], ids=["payment icons", "structured data"])
async def test_offered_methods_are_recourse_but_never_lower_the_level(html: str) -> None:
    facts, features, findings = await payments(html)
    assert features["payment_methods.protected"] == 1.0
    assert [f.type for f in findings] == ["protected_payment"]
    v = shopper.build(45, features=features, findings=findings, facts=facts, page_type="storefront")
    positive = next(p for p in v.positives if p.type == "protected_payment")
    assert "Payment methods" not in positive.detail
    risk = levels.from_band("careful", ["claim_contradicted"], positive_types=[p.type for p in v.positives])
    assert (risk.level, risk.modifier) == (3, None)  # payment protection goes into the advice only


def test_the_scorer_never_reads_a_bank_transfer_as_lower_risk() -> None:
    names = ["payment_methods.irreversible", "payment_methods.irreversible_only", "payment_methods.protected"]
    model = scoring.Model.from_dict(
        {
            "version": "t",
            "features": names,
            "means": [0.2, 0.05, 0.6],
            "scales": [0.4, 0.2, 0.5],
            "coefficients": [-0.479, -0.1, -0.291],  # as a retrain without the constraint fitted them
            "intercept": 0.0,
        }
    )
    assert model.coefficients == [0.0, 0.0, -0.291]
    mention = {"payment_methods.irreversible": 1.0}
    assert model.probability(mention) >= model.probability({"payment_methods.irreversible": 0.0})


# ── 5: a content read that timed out ─────────────────────────────────────────────────────────────────────────


async def test_a_content_timeout_is_degraded_never_lowers_the_level_and_is_not_kept_an_hour(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Hangs:
        async def ainvoke(self, *_: Any, **__: Any) -> None:
            await asyncio.sleep(10)

    from unfret.graph.skills import content  # noqa: PLC0415

    monkeypatch.setattr(content, "get_structured_llm", lambda *_, **__: Hangs())
    monkeypatch.setattr(graph.settings, "skill_timeout_s", 0.01)
    facts, text = parse_page(page("<h1>Baby jacket</h1><p>" + "Premium quality. " * 40 + "</p>"), URL)
    st: Any = skill_state(facts) | {"cleaned_content": text, "page_content": text}
    out = await graph._isolated(ContentSkill())(st, None)
    assert out["features"] == {f"content.{UNAVAILABLE}": 1.0}

    # What the other checks found: wholesale-site traces in the page source (level 2, strong).
    features = CLEAN | out["features"] | {"html_source_signals.supplier_trace": 1.0}
    assessment = scoring.score(features, [], scoring.Model.from_dict(json.loads(scoring.MODEL_PATH.read_text())))
    assert assessment is not None and assessment.degraded and assessment.confidence <= 0.3
    verdict = looks_fine(features, [], facts)
    assert verdict["incomplete"]["steps"] == ["content"]
    assert verdict["risk"]["level"] == 2  # what is known, not "no concern"
    whole = verdict | {"band": "reliable"}
    assert levels.from_band("reliable", ["supplier_links"]).level == levels.NONE  # a full check would say 0

    result = {"score": 90, "assessment": {"degraded": True}, "verdict": verdict}
    assert result_cache.ttl_for(result) == result_cache.DEGRADED_TTL_S < result_cache.RESULT_TTL_S / 10
    assert result_cache.ttl_for({"assessment": {"degraded": False}}) == result_cache.RESULT_TTL_S

    # The judge runs (the scorer is unsure), but never sets a lower level than the findings that came in.
    async def says_fine(**kwargs: Any) -> tuple[levels.Risk, level_judge.JudgeAnswer, dict[str, int]]:
        answer = level_judge.JudgeAnswer(used=[], level=0, confidence=0.7)
        return level_judge.to_risk(answer, kwargs["reasons"], []), answer, {}

    monkeypatch.setattr(level_judge, "judge", says_fine)
    judged_state: Any = {**st, "features": features, "findings": [], "assessment": {**vars(assessment), "flags": []}}
    kept = await graph._level_judged(judged_state, whole)
    assert kept["risk"]["level"] == 2
