"""Suggest tags for a post by finding known keywords and names in its text.

Matching ignores case, accents (Niño = Nino) and styled Unicode letters, joins
words across spaces or hyphens, and accepts plural forms (earthquake/earthquakes).
Works on a harvested post or an approved post.
"""

import re
import unicodedata

from category.models import Category
from country.models import Country
from hazard.models import HazardKeyword
from impact.models import ImpactKeyword


def fold(text):
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _pattern(phrase):
    words = [re.escape(w) for w in fold(phrase).split()]
    return re.compile(r"(?<![a-z0-9])" + r"[\s\-]+".join(words) + r"(?:s|es)?(?![a-z0-9])")


def _found(phrase, folded_text):
    return bool(phrase.strip()) and _pattern(phrase).search(folded_text) is not None


def auto_tag(post):
    """Add tags found in the post's text and author. Never removes existing tags.

    Also suggests the classification when it is empty: Impact if any impact keyword
    is found, otherwise Hazard if any hazard keyword is found.
    """
    text = fold(post.text)
    text_and_author = fold(f"{post.author}\n{post.text}")

    hazard_kw = [k for k in HazardKeyword.objects.select_related("hazard_category") if _found(k.keyword, text)]
    impact_kw = [k for k in ImpactKeyword.objects.select_related("impact_category") if _found(k.keyword, text)]
    categories = [c for c in Category.objects.all() if _found(c.name, text)]
    countries = [c for c in Country.objects.all() if _found(c.long_name, text_and_author)]

    post.hazard_keywords.add(*hazard_kw)
    post.impact_keywords.add(*impact_kw)
    post.hazard_categories.add(*{k.hazard_category for k in hazard_kw})
    post.impact_categories.add(*{k.impact_category for k in impact_kw})
    post.categories.add(*categories)
    post.countries.add(*countries)
    if not post.classification and (impact_kw or hazard_kw):
        post.classification = post.Classification.IMPACT if impact_kw else post.Classification.HAZARD
        post.save(update_fields=["classification"])
    return {
        "hazard_keywords": len(hazard_kw),
        "impact_keywords": len(impact_kw),
        "categories": len(categories),
        "countries": len(countries),
    }
