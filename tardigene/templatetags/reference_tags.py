import re

from django import template
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

register = template.Library()

PMID = re.compile(r"^(?:(?:PMID|PubMed)\s*:?\s*)?(\d{5,9})$", re.I)
DOI = re.compile(r"^(?:doi\s*:?\s*|https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/\S+)$", re.I)


@register.filter
def reference_links(value):
    """Turn 'PMID: 27649274; 10.1038/ncomms12808' into PubMed / doi.org links."""
    if not value:
        return ""
    links = []
    for item in re.split(r"[,;\n]+", str(value)):
        item = item.strip()
        if not item:
            continue
        pmid, doi = PMID.match(item), DOI.match(item)
        if pmid:
            links.append(format_html(
                '<a href="https://pubmed.ncbi.nlm.nih.gov/{0}/" target="_blank" rel="noopener">PubMed:{0} ↗</a>',
                pmid.group(1)))
        elif doi:
            links.append(format_html(
                '<a href="https://doi.org/{0}" target="_blank" rel="noopener">DOI:{0} ↗</a>',
                doi.group(1)))
        else:
            links.append(escape(item))
    return mark_safe(", ".join(links))


from ..web.wikipedia import split_source


@register.filter
def description_text(value):
    return split_source(value)[0]


@register.filter
def description_source(value):
    return split_source(value)[1]


TAXONOMY_LABELS = ("Embranchement", "Classe", "Ordre", "Famille", "Genre")


@register.filter
def taxonomy_ranks(value):
    """'Tardigrada · Eutardigrada · …' -> [("Embranchement", "Tardigrada"), …]; [] if not 5 ranks."""
    parts = [part.strip() for part in re.split(r"[·›>;]", value or "") if part.strip()]
    if len(parts) != len(TAXONOMY_LABELS):
        return []
    return list(zip(TAXONOMY_LABELS, parts))


@register.filter
def source_label(url):
    from ..web.wikipedia import source_label as label
    return label(url)
