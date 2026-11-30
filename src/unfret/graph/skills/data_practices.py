"""
"Are you the product?": what the shop does with the shopper's details, read from the forms on the page.

The page's sign-up forms and cookie banner (:mod:`unfret.facts.signup`; the extension and the app read the same
facts) are held against a handful of plain rules. Each finding is a fact with its source, never a verdict:

- ``gift_signup``: a "free gift", prize or giveaway that needs an email address or phone number. Consent to
  marketing can't be made a condition for something unrelated (GDPR Art. 7(4)).
- ``preticked_consent``: a box to receive marketing (a newsletter, offers, partners' offers, texts) ticked in
  advance. A ticked box is not consent (CJEU, Planet49, C-673/17).
- ``signup_phone``: a discount sign-up ("10% off") that needs a phone number, or consent to marketing texts.
- ``tied_to_order``: a newsletter tied to the order: a box that accepts the terms and the newsletter together, or
  small print that says ordering signs you up.
- ``partner_signup``: small print that says signing up also signs you up for partners' marketing or for texts, not
  as a choice of its own (an unticked box for it is a choice, and fine).
- ``signup_no_privacy``: a sign-up form with no privacy or unsubscribe link, and no word of either, at the form.
- ``cookie_no_reject``: a cookie banner whose only choice is to accept (no reject, no settings).
- ``data_grab``: a form outside the checkout that asks for card details or an ID number.

The text read is the visible text the shop wrote around each form, never what a visitor typed; it is data, matched
by rules, and goes to no model. A sentence that says the opposite ("we never share your email with third parties")
doesn't count. When the caller sends the checkout page (an agent can), its forms are read too, for the boxes and the
small print only (the checkout asks for card details by design). Rules only: in both tiers, no lookups.
"""

import asyncio
import re

from bs4 import BeautifulSoup

from unfret.facts.schema import Checkbox, CookieBanner, SignupForm
from unfret.facts.signup import signup_forms
from unfret.graph.skills import STOREFRONTS, Observation, Skill, SkillOutput
from unfret.graph.state import AnalysisState

# A gift, prize or giveaway (not a discount): English, Dutch, German, French.
_GIFT_RE = re.compile(
    r"free gift(?! (?:message|wrap|wrapping|box|card|note|receipt))|gratis (?:cadeau|geschenk|kado)"
    r"|free (?:sample|bottle|box)(?![a-z])|giveaway(?!s)|give-away(?!s)"
    r"|(?<![a-z])win (?:a|an|one|this|your|free)(?![a-z])|(?<![a-z])win (?:\$|€|£)\s?\d|chance to win|enter to win"
    r"|enter (?:our|the) (?:sweepstakes|giveaway|draw|contest)"
    r"|raffle|(?<![a-z])prize draw|winactie|maak kans|win een|gewinnspiel(?!e|aktion)|verlosung|jeu[- ]concours"
    r"|tirage au sort|cadeau gratuit|kostenlose[sn]? geschenk",
    re.IGNORECASE,
)
_DISCOUNT_RE = re.compile(
    r"\d+\s?%|(?<![a-z])(?:discount|coupon|promo code|off your|korting|rabatt|gutschein|réduction|remise)"
    r"|[$€£]\s?\d+ off",
    re.IGNORECASE,
)
_SMS_RE = re.compile(
    r"text messages?|(?<![a-z])sms(?![a-z])|marketing texts|(?<![a-z])texts? (?:from|about)|whatsapp"
    r"|recurring (?:automated )?(?:marketing )?messages",
    re.IGNORECASE,
)
_MARKETING_RE = re.compile(
    r"newsletter|marketing|promotion|special offers|offers|deals|(?<![a-z])news(?![a-z])|updates"
    r"|e-?mails? (?:from|about)"
    r"|(?<![a-z])sms(?![a-z])|text messages|partners|third[- ]part|nieuwsbrief|aanbieding|acties|werbung|angebote"
    r"|offres|publicit|nouveautés",
    re.IGNORECASE,
)
# Accepting the terms (what ordering or joining needs), not merely a link to the privacy policy.
_TERMS_RE = re.compile(
    r"terms|conditions|voorwaarden|(?<![a-z])agb(?![a-z])|(?<![a-z])cgv(?![a-z])|teilnahmebedingungen"
    r"|nutzungsbedingungen",
    re.IGNORECASE,
)
_ACCEPTS_RE = re.compile(r"accept|agree|akkoord|akzeptier|einverstanden|accepte|j'accepte", re.IGNORECASE)
# Small print that ties marketing to the order: "by placing your order you agree to receive our newsletter".
_TIED_RE = re.compile(
    r"(?:by|when) (?:placing|completing|submitting|confirming) (?:your|an|the|this) (?:order|purchase)"
    r"[^.]{0,100}(?:newsletter|marketing|promotional|offers)"
    r"|(?:order|purchase|checkout)[^.]{0,60}(?:automatically|also) (?:subscribe|sign(?:s|ed)? you up|receive)"
    r"[^.]{0,40}(?:newsletter|marketing|offers)"
    r"|(?:newsletter|marketing e-?mails?)[^.]{0,40}(?:required|mandatory|needed) (?:to|for)"
    r" (?:order|checkout|purchase)"
    r"|(?:bij|met) (?:het plaatsen van )?(?:je|uw) bestelling[^.]{0,80}(?:nieuwsbrief|aanbiedingen)",
    re.IGNORECASE,
)
_PARTNER_RE = re.compile(
    r"partners|third[- ]part(?:y|ies)|affiliates|sister (?:companies|brands)|selected companies|derden"
    r"|partnerunternehmen|partenaires",
    re.IGNORECASE,
)
# A sentence about receiving or agreeing to something (not a "Partners" link in a menu).
_CONSENT_SENSE_RE = re.compile(
    r"receive|agree|consent|shar|send|offers|marketing|communications|contact you|on behalf|toestemming|ontvangen"
    r"|einwillig|erhalten|zustimm|recevoir|accepte",
    re.IGNORECASE,
)
# A sentence that says the opposite: no sharing, no selling.
_NEGATED_RE = re.compile(
    r"(?<![a-z])(?:never|not|won't|don't|doesn't|no|nooit|niet|geen|nicht|niemals|keine|jamais|pas)(?![a-z])",
    re.IGNORECASE,
)
_SIGNUP_RE = re.compile(
    r"subscri|sign(?:\s|-)?up|newsletter|(?<![a-z])join|(?<![a-z])enter|claim|unlock|get (?:\d+\s?%|updates|news)"
    r"|nieuwsbrief|aanmelden|inschrijven|anmelden|abonnieren|s'inscrire|abonner",
    re.IGNORECASE,
)
_INFO_RE = re.compile(
    r"unsubscri|opt.?out|afmeld|uitschrijv|abmeld|abbestell|désabonn|desinscri|désinscri|privacy|datenschutz"
    r"|confidentialit|privacidad",
    re.IGNORECASE,
)
_ACCEPT_RE = re.compile(
    r"accept|agree|allow|(?<![a-z])ok(?:ay)?(?![a-z])|got it|understood|i understand|akkoord|accepteer|toestaan"
    r"|zustimmen|akzeptieren|einverstanden|verstanden|accepter|j'accepte|d'accord|continue",
    re.IGNORECASE,
)
_REJECT_RE = re.compile(
    r"reject|decline|deny|refuse|disagree|no,? thanks|necessary only|only necessary|essential only|only essential"
    r"|necessary cookies|essential cookies|weiger|afwijzen|alleen noodzakelijk|ablehnen|nur notwendige|refuser"
    r"|tout refuser|continuer sans|continue without|without accepting|^(?:no|não|nein|nee|non|nej)$|do not sell"
    r"|(?:accept|save) selected|selection|avvisa|rifiuta|rechazar|odmítnout",
    re.IGNORECASE,
)
_MANAGE_RE = re.compile(
    r"settings|preferences|manage|customi[sz]e|options|choose|choices|instellingen|voorkeuren|aanpassen"
    r"|einstellungen|anpassen|paramètres|personnaliser|configur|inställningar|impostazioni|nastavení",
    re.IGNORECASE,
)
_NEAR = 60
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
_CONTACT_KINDS = frozenset({"email", "phone"})


def _quote(text: str, match: re.Match[str], width: int = 70) -> str:
    """The words around a match, as a short quote."""
    start, end = max(match.start() - width, 0), min(match.end() + width, len(text))
    return ("…" if start else "") + text[start:end].strip() + ("…" if end < len(text) else "")


def _asks(form: SignupForm) -> str:
    kinds = [k for k in ("email", "phone") if k in form.fields]
    words = {"email": "your email address", "phone": "your phone number"}
    return " and ".join(words[k] for k in kinds) or "your details"


def _without_choices(form: SignupForm) -> str:
    """The form's text without the labels of unticked boxes: what is said, not what is offered as a choice."""
    text = form.text
    for box in form.checkboxes:
        if not box.checked and box.label:
            text = text.replace(box.label, " ")
    return text


def _stated(pattern: re.Pattern[str], text: str, *, sense: re.Pattern[str] | None = None) -> re.Match[str] | None:
    """
    The first match in a sentence that doesn't say the opposite ("we never share …").

    With ``sense``, only a match with such a word within :data:`_NEAR` characters (a "Partners" link in a menu has
    none: "agree to receive offers from our partners" has).

    :param pattern: What to find.
    :param text: The text.
    :param sense: Words one of which must be near the match.
    :return: The match (in ``text``), or ``None``.
    """
    offset = 0
    for sentence in _SENTENCE_RE.split(text):
        start = text.find(sentence, offset)
        offset = start + len(sentence)
        if _NEGATED_RE.search(sentence):
            continue
        for m in pattern.finditer(sentence):
            near = sentence[max(m.start() - _NEAR, 0) : m.end() + _NEAR]
            if sense is None or sense.search(near):
                return pattern.search(text, start + m.start())
    return None


def _signup(form: SignupForm) -> bool:
    """A sign-up: it asks for an email address or a phone number, and isn't a contact or account form."""
    return (
        bool(_CONTACT_KINDS & set(form.fields))
        and "message" not in form.fields
        and "password" not in form.fields
        and bool(_SIGNUP_RE.search(form.text))
    )


def gift_signup(form: SignupForm) -> str | None:
    """
    A gift, prize or giveaway that needs contact details.

    :param form: A sign-up form.
    :return: The evidence, or ``None``.
    """
    if not _signup(form) or not (m := _GIFT_RE.search(form.text)):
        return None
    marketing = "; signing up also subscribes you to marketing" if _MARKETING_RE.search(_without_choices(form)) else ""
    return f'To get it ("{_quote(form.text, m, 50)}"), the form asks for {_asks(form)}{marketing}.'


def preticked_consent(boxes: list[Checkbox]) -> str | None:
    """
    A box to receive marketing that is ticked in advance.

    :param boxes: Checkboxes in sign-up forms (and the checkout's, when sent).
    :return: The evidence, or ``None``.
    """
    box = next((b for b in boxes if b.checked and _MARKETING_RE.search(b.label)), None)
    return f'A box to receive marketing was ticked for you: "{box.label[:150]}".' if box else None


def signup_phone(form: SignupForm) -> str | None:
    """
    A discount sign-up that needs a phone number, or consent to marketing texts.

    :param form: A sign-up form.
    :return: The evidence, or ``None``.
    """
    if not _signup(form) or not (offer := _DISCOUNT_RE.search(form.text)):
        return None
    phone_needed = "phone" in form.required or ("phone" in form.fields and "email" not in form.fields)
    texts = _stated(_SMS_RE, _without_choices(form))
    if not (phone_needed or texts):
        return None
    what = "your phone number" if phone_needed else "consent to marketing text messages"
    if phone_needed and texts:
        what += " and consent to marketing text messages"
    return f'The discount sign-up ("{_quote(form.text, offer, 40)}") asks for {what}.'


def tied_to_order(forms: list[SignupForm], boxes: list[Checkbox]) -> str | None:
    """
    A newsletter tied to the order: one box for the terms and the newsletter, or small print saying so.

    :param forms: Forms on the page (and on the checkout, when sent).
    :param boxes: Their checkboxes.
    :return: The evidence, or ``None``.
    """
    for box in boxes:
        label = box.label
        if _TERMS_RE.search(label) and _ACCEPTS_RE.search(label) and _MARKETING_RE.search(label):
            return f'One box accepts the terms and the marketing together: "{label[:150]}".'
    for form in forms:
        if m := _stated(_TIED_RE, form.text):
            return f'The small print ties marketing to the order: "{_quote(form.text, m, 40)}".'
    return None


def partner_signup(form: SignupForm) -> str | None:
    """
    Small print that says signing up also opts into partners' marketing or texts, not as a choice of its own.

    :param form: A sign-up form.
    :return: The evidence, or ``None``.
    """
    if not _signup(form):
        return None
    said = _without_choices(form)
    if m := _stated(_PARTNER_RE, said, sense=_CONSENT_SENSE_RE):
        return f'Signing up also covers marketing from others: "{_quote(said, m, 60)}".'
    if "phone" not in form.fields and (m := _stated(_SMS_RE, said)) and not _DISCOUNT_RE.search(said):
        return f'Signing up also covers marketing text messages: "{_quote(said, m, 60)}".'
    return None


def signup_no_privacy(form: SignupForm) -> str | None:
    """
    A sign-up with no privacy or unsubscribe link, and no word of either, at the form.

    :param form: A sign-up form.
    :return: The evidence, or ``None``.
    """
    if not _signup(form) or form.links or _INFO_RE.search(form.text):
        return None
    return f"The sign-up form asks for {_asks(form)} with no link to a privacy policy and no word on unsubscribing."


def data_grab(form: SignupForm) -> str | None:
    """
    A form outside the checkout that asks for card details or an ID number.

    :param form: A form on the page (never the checkout's).
    :return: The evidence, or ``None``.
    """
    asked = [w for k, w in (("card", "your card details"), ("id", "an ID or passport number")) if k in form.fields]
    return f"A form outside the checkout asks for {' and '.join(asked)}." if asked else None


def cookie_no_reject(banner: CookieBanner | None) -> str | None:
    """
    A cookie banner whose only choice is to accept: no reject button and no settings.

    :param banner: The page's cookie banner.
    :return: The evidence, or ``None``.
    """
    if banner is None or not any(_ACCEPT_RE.search(b) for b in banner.buttons):
        return None
    if any(_REJECT_RE.search(b) or _MANAGE_RE.search(b) for b in banner.buttons):
        return None
    shown = ", ".join(f'"{b}"' for b in banner.buttons[:3])
    return f"The cookie banner offers no way to refuse: its only choices are {shown}."


class DataPracticesSkill(Skill):
    """Free gifts that are sign-ups, pre-ticked marketing boxes, pushy sign-ups, cookie banners without a refuse."""

    name = "data_practices"
    description = "Checks what the page's sign-up forms and cookie banner ask of the shopper and what they sign up to."
    page_types = STOREFRONTS
    features = (
        "signup_forms",
        "gift_signup",
        "preticked_consent",
        "signup_phone",
        "tied_to_order",
        "partner_signup",
        "data_grab",
        "cookie_no_reject",
    )

    async def run(self, state: AnalysisState) -> SkillOutput:
        """
        Read the page's sign-up forms and cookie banner (and the checkout's forms, when sent).

        :param state: Current graph state; uses ``facts`` and the optional ``checkout_content``.
        :return: The skill's features and findings.
        """
        facts = state["facts"]
        forms = list(facts.signup_forms)
        checkout: list[SignupForm] = []
        if html := state.get("checkout_content"):
            # The checkout the caller sent: its boxes and small print (never its fields' values, never a data grab).
            checkout = await asyncio.to_thread(lambda: signup_forms(BeautifulSoup(html, "html.parser"), checkout=True))
        boxes = [b for f in forms + checkout for b in f.checkboxes]
        found: dict[str, str | None] = {
            "gift_signup": next((e for f in forms if (e := gift_signup(f))), None),
            "preticked_consent": preticked_consent(boxes),
            "signup_phone": next((e for f in forms if (e := signup_phone(f))), None),
            "tied_to_order": tied_to_order(forms + checkout, boxes),
            "partner_signup": next((e for f in forms if (e := partner_signup(f))), None),
            "signup_no_privacy": next((e for f in forms if (e := signup_no_privacy(f))), None),
            "data_grab": next((e for f in forms if (e := data_grab(f))), None),
            "cookie_no_reject": cookie_no_reject(facts.cookie_banner),
        }
        observations = [Observation(type=k, evidence=v[:500]) for k, v in found.items() if v]
        return self.output(
            {
                "signup_forms": sum(1 for f in forms if _signup(f)),
                # signup_no_privacy is info only, with no scorer feature: it fires as often on honest shops.
                **{k: v is not None for k, v in found.items() if k != "signup_no_privacy"},
            },
            observations,
            note="" if forms or facts.cookie_banner else "No sign-up form or cookie banner on the page.",
        )
