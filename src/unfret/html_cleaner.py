import re

from bs4 import BeautifulSoup

from unfret.config import settings
from unfret.hidden_html import NOISE_TAGS, hidden_elements

_WHITESPACE_RE = re.compile(r"[ \t]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


def strip_to_text(soup: BeautifulSoup, *, drop_hidden: bool | None = None) -> str:
    """
    Strip noise from a parsed page **in place** and return its visible text, suitable for LLM input.

    :param soup: The parsed page; scripts, styles, navigation and other non-content elements are removed from it.
    :param drop_hidden: Also remove the text the page hides from people (:func:`unfret.hidden_html.hidden_elements`);
        ``None``: ``settings.strip_hidden_text``.
    :return: Cleaned plain-text content; empty if the page has no visible text.
    """
    if settings.strip_hidden_text if drop_hidden is None else drop_hidden:
        for tag, _ in hidden_elements(soup):
            tag.decompose()
    for tag in soup(list(NOISE_TAGS)):
        tag.decompose()

    text = soup.get_text(separator="\n")
    text = _WHITESPACE_RE.sub(" ", text)
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()


def clean_html(raw_html: str, *, drop_hidden: bool | None = None) -> str:
    """
    Strip noise from raw HTML and return plain text suitable for LLM input.

    Removes scripts, styles, navigation, and other non-content elements,
    then extracts visible text with collapsed whitespace.

    :param raw_html: The full HTML source of a web page.
    :param drop_hidden: Also remove the text the page hides from people; ``None``: ``settings.strip_hidden_text``.
    :return: Cleaned plain-text content; empty if the page has no visible text.
    """
    return strip_to_text(BeautifulSoup(raw_html, "html.parser"), drop_hidden=drop_hidden)
