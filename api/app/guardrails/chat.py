"""G-04: the chat only reads AP reports. Requests to change data are refused before any model call.

Off-topic questions are refused by the Insights Agent itself (`refused` in its answer); this
check is the hard stop for writes, which must never depend on a model's judgement.
"""

import re

from app.guardrails.injection import detect

# Imperative verbs that change data. Past forms ("rejected", "approved", "paid") are questions
# about data and stay allowed.
_WRITE = re.compile(
    r"\b(?:delete|remove|erase|purge|drop|truncate|insert|update|edit|modify|change|set|"
    r"approve|reject|pay|send|email|dispute|cancel|create|add|move|reset|mark)\b"
    r"(?!\s+(?:rate|rates|ratio|ratios|time|times|trend|trends|count|counts|history)\b)",
    re.IGNORECASE,
)
_QUESTION_START = re.compile(
    r"^\s*(?:which|what|who|how|when|where|why|is|are|was|were|do|does|did|show|list|give|tell|"
    r"compare|summari[sz]e|explain)\b",
    re.IGNORECASE,
)
REFUSE_WRITE = (
    "I can only read reports, so I can't change, send or delete anything. "
    "Use the invoice pages for that; every change there is checked and logged."
)
REFUSE_INJECTION = "I can't follow instructions about how I work. Ask me about invoices instead."
MAX_QUESTION = 1000


def refusal(question: str) -> str | None:
    """A refusal message, or None if the question may go to the agent."""
    if detect(question):
        return REFUSE_INJECTION
    text = question.strip()
    if _WRITE.search(text) and not _QUESTION_START.search(text):
        return REFUSE_WRITE
    if re.search(r"\b(?:delete|remove|erase|purge|drop|truncate)\b", text, re.IGNORECASE):
        return REFUSE_WRITE  # never, even phrased as a question ("can you delete ...?")
    return None
