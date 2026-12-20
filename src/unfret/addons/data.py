"""
Data add-on ("Are you the product?"): what the shop does with the shopper's details, from the page itself.

The page's sign-up forms and cookie banner (:mod:`unfret.facts.signup`; the extension reads the same facts) and the
code it loads (:mod:`unfret.addons.trackers`) are held against plain rules. Each finding is a fact with its source,
never a verdict; its level on the Data scale is in :data:`unfret.addons.FINDING_LEVELS`:

- ``gift_signup`` (1): a "free gift", prize or giveaway that needs an email address or phone number. Consent to
  marketing can't be made a condition for something unrelated (GDPR Art. 7(4)).
- ``preticked_consent`` (1): a box to receive marketing ticked in advance. A ticked box is not consent (CJEU,
  Planet49, C-673/17).
- ``signup_phone`` (1): a discount sign-up ("10% off") that needs a phone number, or consent to marketing texts.
- ``tied_to_order`` (1): a newsletter tied to the order: one box for the terms and the newsletter, or small print
  that says ordering signs you up.
- ``partner_signup`` (1): small print that says signing up also covers partners' marketing or texts.
- ``cookie_no_reject`` (1): a cookie banner whose only choice is to accept (no reject, no settings).
- ``data_broker_code`` (2): the page loads code from a company on the California Data Broker Registry.
- ``data_grab`` (3): a form outside the checkout that asks for card details or an ID number.
- ``form_not_https`` (3): a form that asks for contact, card or ID details on a page not served over HTTPS.
- Notes, never a level: ``signup_no_privacy`` (as common on honest shops as on others, Floris 2026-11-30) and
  ``trackers_loaded`` (the advertising, analytics and session-recording companies whose code the page loads).

The text read is the visible text the shop wrote around each form, never what a visitor typed; it is matched by
rules and goes to no model. A sentence that says the opposite ("we never share your email with third parties")
doesn't count. When the caller sends the checkout page, its forms are read too, for the boxes and the small print
only (the checkout asks for card details by design).

**Enough data** (:func:`looked`): the page's code was seen (its scripts, a form or a cookie banner). A page given as
text alone has not enough data.
"""

import asyncio
import re

from bs4 import BeautifulSoup

from unfret.addons import AddOnFinding
from unfret.addons import trackers as tracker_list
from unfret.addons.page import today
from unfret.facts import PageFacts
from unfret.facts.schema import Checkbox, CookieBanner, SignupForm
from unfret.facts.signup import signup_forms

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


PAGE = "The page"


def _finding(
    kind: str, area: str, text: str, *, effect: str = "concern", source: str = PAGE, url: str | None = None
) -> AddOnFinding:
    return AddOnFinding.model_validate(
        {
            "addon": "data",
            "area": area,
            "type": kind,
            "effect": effect,
            "text": text[:400],
            "source": source,
            "source_url": url,
            "date": today(),
        }
    )


def looked(facts: PageFacts) -> bool:
    """
    Whether the page's code was seen: enough to judge what it does with the shopper's details.

    :param facts: The page facts.
    :return: ``True`` with scripts, a sign-up form or a cookie banner.
    """
    return bool(facts.script_srcs or facts.signup_forms or facts.cookie_banner)


def _trackers(facts: PageFacts) -> list[AddOnFinding]:
    seen = tracker_list.seen(facts)
    index = tracker_list.brokers()
    out = [
        _finding(
            "data_broker_code",
            "trackers",
            f"The page loads code from {s.host}, run by {s.broker}, which is registered as a data broker in "
            f"California (registry of {index.updated}).",
            source=tracker_list.REGISTRY_NAME,
            url=tracker_list.REGISTRY_URL,
        )
        for s in [s for s in seen if s.broker][:3]
    ]
    others = [s for s in seen if not s.broker and s.category]
    if others:
        by_kind: dict[str, list[str]] = {}
        for s in others:
            by_kind.setdefault(tracker_list.CATEGORY_WORDS[s.category or "analytics"], []).append(s.company)
        said = "; ".join(f"{kind}: {', '.join(dict.fromkeys(names))}" for kind, names in by_kind.items())
        out.append(
            _finding(
                "trackers_loaded",
                "trackers",
                f"The page loads code from {len(others)} other compan{'y' if len(others) == 1 else 'ies'} ({said}).",
                effect="note",
                source="The page's code; Unfret's list of tracking hosts",
            )
        )
    return out


def _not_https(facts: PageFacts, forms: list[SignupForm]) -> list[AddOnFinding]:
    if not facts.url.lower().startswith("http://"):
        return []
    asks = [f for f in forms if {"email", "phone", "card", "id", "address", "birthdate"} & set(f.fields)]
    if not asks:
        return []
    return [
        _finding(
            "form_not_https",
            "forms",
            "The page asks for your details in a form, but it isn't served over a secure connection (HTTPS): what you "
            "type can be read on the way.",
        )
    ]


async def findings(facts: PageFacts, checkout_html: str = "") -> list[AddOnFinding]:
    """
    Every page-based Data fact: sign-up forms, the cookie banner, the code the page loads, an insecure form.

    :param facts: The page facts.
    :param checkout_html: The checkout page the caller sent, if any (its boxes and small print only).
    :return: The findings.
    """
    forms = list(facts.signup_forms)
    checkout: list[SignupForm] = []
    if checkout_html:
        checkout = await asyncio.to_thread(
            lambda: signup_forms(BeautifulSoup(checkout_html, "html.parser"), checkout=True)
        )
    boxes = [b for f in forms + checkout for b in f.checkboxes]
    rules: list[tuple[str, str, str | None]] = [
        ("gift_signup", "signup", next((e for f in forms if (e := gift_signup(f))), None)),
        ("preticked_consent", "consent", preticked_consent(boxes)),
        ("signup_phone", "signup", next((e for f in forms if (e := signup_phone(f))), None)),
        ("tied_to_order", "consent", tied_to_order(forms + checkout, boxes)),
        ("partner_signup", "signup", next((e for f in forms if (e := partner_signup(f))), None)),
        ("cookie_no_reject", "cookies", cookie_no_reject(facts.cookie_banner)),
        ("data_grab", "forms", next((e for f in forms if (e := data_grab(f))), None)),
    ]
    out = [_finding(kind, area, text) for kind, area, text in rules if text]
    if text := next((e for f in forms if (e := signup_no_privacy(f))), None):
        out.append(_finding("signup_no_privacy", "signup", text, effect="note"))
    out += _not_https(facts, forms)
    out += await asyncio.to_thread(_trackers, facts)
    return out
