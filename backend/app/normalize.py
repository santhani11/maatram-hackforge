"""Company-name normalisation: clear, predictable rules (no fuzzy matching).

1. Remove accents, lower-case.
2. '&' becomes 'and'.
3. Every run of punctuation/space becomes a single space.
4. A leading 'the' is dropped.
5. Legal suffix words at the END are dropped (pvt, private, ltd, limited, inc, llp, llc, corp,
   corporation, co, company, plc, gmbh).
So 'Acme Pvt. Ltd.', 'ACME Private Limited' and 'acme' all become 'acme'.
Names that are really the same company but spelled differently ('TCS' / 'Tata Consultancy
Services') are merged explicitly with an alias.
"""
import re
import unicodedata

LEGAL_SUFFIXES = {
    "pvt", "private", "ltd", "limited", "inc", "incorporated", "llp", "llc",
    "corp", "corporation", "co", "company", "plc", "gmbh",
}


def normalize_company(name):
    text = unicodedata.normalize("NFKD", name or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    tokens = text.split()
    if tokens and tokens[0] == "the" and len(tokens) > 1:
        tokens = tokens[1:]
    stripped = list(tokens)
    while len(stripped) > 1 and stripped[-1] in LEGAL_SUFFIXES:
        stripped.pop()
    return " ".join(stripped)
