"""Versioned extraction prompts (plan §5.5) and the rendering of a packet into a user message.

The system prompt lives in `<version>.md` next to this module and never contains policy rules.
Documents are rendered with their segment markers, one segment per line:

    <document id="D2" name="followup_note.pdf">
    [S-7f3a91bc] Patient reports continued left knee pain ...
    </document>

Segment text is canonical (whitespace collapsed), so a segment never spans two lines and a
document only ends at a line that is exactly `</document>`.
"""

from collections.abc import Sequence
from functools import cache
from html import escape
from pathlib import Path
from typing import Final

from priorauth.llm.base import DocumentInput, FeedbackItem

DEFAULT_PROMPT_VERSION: Final = "extract_facts_v1"
_PROMPTS_DIR: Final = Path(__file__).parent

_INSTRUCTION: Final = "Extract the facts stated in the documents above."
_FEEDBACK_INTRO: Final = (
    "These facts from your previous answer failed the citation check. Return corrected "
    "versions of only these facts, each citing the segment it comes from with a quote copied "
    "exactly from that segment. Leave out any fact you cannot cite exactly. Do not repeat "
    "facts that are not listed here."
)


@cache
def load_system_prompt(version: str = DEFAULT_PROMPT_VERSION) -> str:
    """The system prompt text of a prompt version (`extract_facts_v1` -> `extract_facts_v1.md`)."""
    if not version.replace("_", "").isalnum():
        raise ValueError(f"Invalid prompt version {version!r}.")
    path = _PROMPTS_DIR / f"{version}.md"
    if not path.is_file():
        raise ValueError(f"Unknown prompt version {version!r}.")
    return path.read_text(encoding="utf-8").strip()


def render_document(document: DocumentInput, doc_id: str) -> str:
    """One document with its segment markers, one segment per line."""
    lines = [f'<document id="{escape(doc_id)}" name="{escape(document.filename)}">']
    lines.extend(
        f"[{segment.marker}] {' '.join(segment.text.split())}" for segment in document.segments
    )
    lines.append("</document>")
    return "\n".join(lines)


def render_feedback(feedback: Sequence[FeedbackItem]) -> str:
    lines = ["<feedback>", _FEEDBACK_INTRO]
    for item in feedback:
        quote = " ".join(item.quote.split()).replace('"', "'")
        lines.append(f'- segment {item.segment_ref}, problem {item.problem}: "{quote}"')
    lines.append("</feedback>")
    return "\n".join(lines)


def render_user_message(
    documents: Sequence[tuple[str, DocumentInput]], feedback: Sequence[FeedbackItem] = ()
) -> str:
    """The user message for one call: (doc_id, document) pairs, then feedback if any."""
    parts = [render_document(document, doc_id) for doc_id, document in documents]
    if feedback:
        parts.append(render_feedback(feedback))
    parts.append(_INSTRUCTION)
    return "\n\n".join(parts)
