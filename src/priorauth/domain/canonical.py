"""Text canonicalization shared by the segmenter (M3) and the citation validator (M4).

Both sides must use exactly this function, so a verbatim quote from the model can be found
in the stored segment text even when the PDF used typographic quotes, dashes or line breaks.
"""

import re
import unicodedata

_QUOTES = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u2032": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u201f": '"',
        "\u2033": '"',
    }
)
_DASHES = re.compile("[\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d]")
_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
# Only a single line break: a hyphen before a blank line ends a section, and joining across it
# would make the whole-document text differ from its sections joined together.
_HYPHEN_BREAK = re.compile(r"(\w)-[ \t]*\r?\n[ \t]*(\w)")
_WHITESPACE = re.compile(r"\s+")


def canonicalize(text: str) -> str:
    """NFKC, straight quotes, '-' for dashes, joined hyphen breaks, collapsed whitespace."""
    out = unicodedata.normalize("NFKC", text)
    out = _ZERO_WIDTH.sub("", out)
    out = out.translate(_QUOTES)
    out = _DASHES.sub("-", out)
    out = _HYPHEN_BREAK.sub(r"\1\2", out)
    out = _WHITESPACE.sub(" ", out).strip()
    # NFKC can expose new compatibility forms after the substitutions above; one more pass
    # keeps the function idempotent.
    return unicodedata.normalize("NFKC", out)
