"""Template filters for the genes of interest."""

import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

PUBMED_REFERENCE = re.compile(r"PubMed:(\d{1,9})")
PUBMED_ARTICLE_URL = "https://pubmed.ncbi.nlm.nih.gov/{}/"


@register.filter
def pubmed_links(text):
    """
    Escape a UniProt text, then turn each "PubMed:12345678" reference
    into a link to the PubMed article (new tab).
    """
    escaped = escape(text or "")

    def link(match):
        url = PUBMED_ARTICLE_URL.format(match.group(1))
        return f'<a href="{url}" class="link" target="_blank" rel="noopener">{match.group(0)}</a>'

    return mark_safe(PUBMED_REFERENCE.sub(link, escaped))
