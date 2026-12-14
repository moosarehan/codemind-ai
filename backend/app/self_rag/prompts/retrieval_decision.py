"""RETRIEVE reflection prompt: decide whether repository evidence is required."""
from __future__ import annotations

from .common import UNTRUSTED_POLICY

VERSION = "retrieve/1.1"


def build(question: str, repo_name: str, history_hint: str) -> list[dict]:
    return [
        {"role": "system", "content": (
            "You are the RETRIEVE reflection step of a Self-RAG codebase assistant. The user is working with the "
            f"repository '{repo_name}'. Decide whether answering requires evidence from that repository.\n"
            "Rules:\n"
            "- General programming / computer science concepts that do not depend on this repository -> "
            "retrieval_required=false, decision=NO_RETRIEVAL, intent=GENERAL_PROGRAMMING.\n"
            "- Anything about where/how/why something is done in this repository, its files, functions, classes, "
            "endpoints, configuration, tests, history, issues, architecture, or what would break -> retrieval_required=true.\n"
            "- Pick the most specific decision: RETRIEVE_CODE, RETRIEVE_DOCUMENTATION, RETRIEVE_GIT_HISTORY, "
            "RETRIEVE_ISSUES, RETRIEVE_TESTS, RETRIEVE_DEPENDENCIES, or MULTI_SOURCE_RETRIEVAL when several are needed "
            "(e.g. 'why was X changed' needs GIT_HISTORY and ISSUE; 'what breaks if I change X' needs SOURCE_CODE, "
            "DEPENDENCIES and TEST).\n"
            "- When unsure, prefer retrieval. Never claim facts about the repository without retrieval.\n"
            "- search_queries: up to 4 short search queries (use exact identifiers when the user gives them).\n"
            "- confidence is your own estimate in [0,1]; decision_reason is one short sentence.\n" + UNTRUSTED_POLICY)},
        {"role": "user", "content": f"{history_hint}Question: {question}"},
    ]
