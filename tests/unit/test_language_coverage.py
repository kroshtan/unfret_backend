"""A detector's "not found" on a page in a language its patterns don't know is missing, not absent."""

from unfret import scoring
from unfret.graph.skills import SkillOutput
from unfret.graph.state import Finding
from unfret.language import PATTERN_LANGUAGES, language, mark_uncovered, uncovered

CZECH = (
    "Vítejte v našem obchodě. Zboží je skladem a do 2 dnů je u vás. Na všechno se vztahuje záruka a je to "
    "jako od výrobce, po celé republice, s dopravou z našeho skladu k vám. Zboží můžete vrátit do 14 dnů, to "
    "je pro nás samozřejmost. Platba je na dobírku nebo převodem."
)
DUTCH = (
    "Welkom in onze winkel. Je bestelling wordt bij ons met zorg verpakt en naar je toe gestuurd. Dit is een "
    "product van de beste kwaliteit, voor het hele gezin, en het is niet duur. Je kunt ook bij ons ophalen."
)


def _output(features: dict[str, float], findings: list[Finding] | None = None) -> SkillOutput:
    return {"features": features, "findings": findings or [], "skill_results": []}


def test_language_reads_czech_and_dutch() -> None:
    assert language(CZECH) == "cs"
    assert language(DUTCH) == "nl"
    assert language("Koop nu") == ""


def test_not_found_on_a_czech_page_is_missing() -> None:
    out = mark_uncovered(
        "eu_registry",
        _output(
            {"eu_registry.vat_present": 1.0, "eu_registry.withdrawal_right": 0.0, "eu_registry.imprint": 0.0},
            [
                Finding(skill="eu_registry", type="imprint", evidence="No company identity (imprint) found."),
                Finding(skill="eu_registry", type="vat", evidence="VAT ID shown: CZ12345678."),
            ],
        ),
        CZECH,
    )
    assert out["features"] == {
        "eu_registry.vat_present": 1.0,
        "eu_registry.withdrawal_right.not_applicable": 1.0,
        "eu_registry.imprint.not_applicable": 1.0,
    }
    assert [f.type for f in out["findings"]] == ["vat"]
    names = ["eu_registry.imprint", "eu_registry.withdrawal_right", "eu_registry.vat_present"]
    assert scoring.neutral_features(out["features"], names) == {"eu_registry.imprint", "eu_registry.withdrawal_right"}


def test_a_hit_stays_and_covered_languages_are_unchanged() -> None:
    found = _output({"payment_methods.protected": 1.0, "payment_methods.irreversible": 0.0})
    out = mark_uncovered("payment_methods", found, CZECH)
    assert out["features"] == {
        "payment_methods.protected": 1.0,
        "payment_methods.irreversible.not_applicable": 1.0,
        "payment_methods.irreversible_only.not_applicable": 1.0,  # a feature left out is 0, so missing too
    }
    assert mark_uncovered("payment_methods", found, DUTCH) is found
    assert mark_uncovered("payment_methods", found, "Koop nu") is found  # language unknown: absent stays absent
    assert mark_uncovered("listing", _output({"listing.rating": 0.0}), CZECH)["features"] == {"listing.rating": 0.0}


def test_a_skill_that_does_not_apply_is_left_alone() -> None:
    out = _output({"eu_registry.not_applicable": 1.0})
    assert mark_uncovered("eu_registry", out, CZECH) is out


def test_coverage_table() -> None:
    assert uncovered("injection", "de") == {"injection.instruction_hidden", "injection.instruction_visible"}
    assert uncovered("injection", "") == frozenset()
    assert all(langs <= {"en", "nl", "de", "fr", "es", "it", "cs", "da"} for langs in PATTERN_LANGUAGES.values())
    assert uncovered("installments", "cs") == frozenset()  # Czech and Danish installment wording is known
