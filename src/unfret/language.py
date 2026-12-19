"""
The language a page is written in, and the languages each text detector's word patterns cover.

Several skills look for wording on the page ("Impressum", "14 dagen bedenktijd", "only 3 left", "bank transfer"). On a
page in a language their patterns don't cover (Czech, Danish, Polish, ...), finding nothing says nothing: the words
would not have matched even if the shop wrote them. Such a "not found" is reported as missing
(``<skill>.<feature>.not_applicable``), which the scorer scores at the training mean, instead of as "absent", which
read every Czech shop as having no imprint, no withdrawal right and no protected payment method. A hit still counts:
it is wording the patterns did match.

The language comes from counting each language's commonest words (:func:`language`); a page whose language doesn't
clearly lead keeps the old reading (absent is absent).
"""

import re
from collections import Counter
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # the skills import this module, so no runtime import back into them
    from unfret.graph.skills import SkillOutput

NOT_APPLICABLE = "not_applicable"  # = unfret.graph.skills.NOT_APPLICABLE

_WORD_RE = re.compile(r"[^\W\d_]{2,}", re.UNICODE)
_TEXT_CHARS = 60_000  # of a text read for its words
_MIN_LANGUAGE_HITS = 8


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


# The commonest words of the languages Unfret sees most, to tell which one a page is in.
STOPWORDS: dict[str, frozenset[str]] = {
    "en": _set("the and for with you your our this that are from all have will not can more about"),
    "nl": _set("de het een van en voor met je jouw onze niet bij ook zijn wordt naar meer dit"),
    "de": _set("der die das und mit für sie ihr unsere nicht auf ist ein eine den dem zu auch"),
    "fr": _set("le la les et des pour avec vous votre nos est une du sur pas en au plus"),
    "es": _set("el la los las y para con su sus nuestro es una del por más en que"),
    "it": _set("il lo la gli le e per con tuo tuoi nostro è una del della che più"),
    "pt": _set("o os as e para com seu sua nosso é uma do da que mais em não"),
    "pl": _set("i w na z do jest się nie że dla oraz jak po od to"),
    "cs": _set("a v na se je do pro že jako od po s z k to"),
    "sv": _set("och att det är för med som på en av till inte om din"),
    "da": _set("og at det er for med som på en af til ikke om din"),
}

_EN_NL_DE_FR = frozenset({"en", "nl", "de", "fr"})
_WESTERN = _EN_NL_DE_FR | {"es", "it"}
_INSTALLMENTS = frozenset({"en", "nl", "de", "cs", "da"})
# The languages whose wording each feature's patterns know (unfret.facts.extract, unfret.facts.business and the
# skills' own patterns). Keep in step with them when a pattern learns a language.
PATTERN_LANGUAGES: dict[str, frozenset[str]] = {
    # _WITHDRAWAL_RE, _LEGAL_RE, the refund policy link
    "eu_registry.withdrawal_right": _WESTERN,
    # _IMPRINT_RE, _LEGAL_RE, the imprint policy link
    "eu_registry.imprint": _EN_NL_DE_FR,
    # bank transfer, credit card, cash on delivery in words (card and wallet brands are the same in every language)
    "payment_methods.irreversible": _EN_NL_DE_FR,
    "payment_methods.irreversible_only": _EN_NL_DE_FR,
    "payment_methods.protected": _EN_NL_DE_FR,
    # installment offers and interest rates (unfret.graph.skills.installments)
    "installments.costs_more": _INSTALLMENTS,
    "installments.interest_stated": _INSTALLMENTS,
    # _STOCK_LEFT_RE
    "scarcity.claim": _EN_NL_DE_FR,
    # _FEE_RE
    "dark_patterns.fee_mentions": _WESTERN,
    # delivery ranges next to shipping words; the rest of the return wording is English only
    "shop_policies.long_delivery": _EN_NL_DE_FR,
    "shop_policies.returns_abroad": frozenset({"en"}),
    "shop_policies.return_address_withheld": frozenset({"en"}),
    "shop_policies.restocking_fee_high": frozenset({"en"}),
    # instructions aimed at an AI tool
    "injection.instruction_hidden": frozenset({"en", "nl"}),
    "injection.instruction_visible": frozenset({"en", "nl"}),
}
_SKILLS = frozenset(name.split(".", 1)[0] for name in PATTERN_LANGUAGES)


def language(text: str) -> str:
    """
    The language a text is in, by counting the commonest words of each language.

    :param text: Plain text.
    :return: An ISO 639-1 code, or ``""`` when no language clearly leads.
    """
    words = Counter(w.lower() for w in _WORD_RE.findall(text[:_TEXT_CHARS]))
    hits = sorted(((sum(words[w] for w in stop), code) for code, stop in STOPWORDS.items()), reverse=True)
    (best, code), (second, _) = hits[0], hits[1]
    return code if best >= _MIN_LANGUAGE_HITS and best >= 1.5 * second else ""


def uncovered(skill: str, lang: str) -> frozenset[str]:
    """
    The features of a skill whose patterns don't know a language.

    :param skill: The skill's name.
    :param lang: The page's language (:func:`language`); ``""`` (unknown) is never uncovered.
    :return: Their full names (``<skill>.<feature>``).
    """
    if not lang:
        return frozenset()
    return frozenset(
        name for name, langs in PATTERN_LANGUAGES.items() if name.split(".", 1)[0] == skill and lang not in langs
    )


def mark_uncovered(skill: str, output: SkillOutput, text: str) -> SkillOutput:
    """
    Report a skill's "not found" as missing where its patterns don't know the page's language.

    A feature the skill found (a true or non-zero value) stays. One it didn't find becomes
    ``<skill>.<feature>.not_applicable``, and a finding of the same type (an absence, such as "No company identity
    found") is dropped: the shopper isn't told something is missing that the patterns couldn't have seen.

    :param skill: The skill's name.
    :param output: What the skill returned.
    :param text: The page text.
    :return: The output, changed only on a page in a language some of the skill's patterns don't know.
    """
    if skill not in _SKILLS or f"{skill}.{NOT_APPLICABLE}" in output["features"]:
        return output
    names = uncovered(skill, language(text))
    missing = {n for n in names if not output["features"].get(n)}
    if not missing:
        return output
    features = {k: v for k, v in output["features"].items() if k not in missing}
    features.update({f"{n}.{NOT_APPLICABLE}": 1.0 for n in missing})
    types = {n.split(".", 1)[1] for n in missing}
    findings = [f for f in output["findings"] if f.type not in types]
    return {**output, "features": features, "findings": findings}
