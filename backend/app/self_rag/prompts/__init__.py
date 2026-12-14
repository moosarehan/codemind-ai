"""Versioned prompts - one module per Self-RAG operation (no single mega-prompt)."""
from . import (claim_extraction, contextualize, direct_answer, grounded_answer, grounding, planning, regeneration,
               relevance, retrieval_decision, rewrite, sufficiency, summarize, usefulness)

ALL = {m.VERSION.split("/")[0]: m.VERSION for m in (
    contextualize, retrieval_decision, planning, relevance, sufficiency, rewrite, direct_answer, grounded_answer,
    claim_extraction, grounding, usefulness, regeneration, summarize)}
