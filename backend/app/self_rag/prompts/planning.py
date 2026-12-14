"""Retrieval planning prompt."""
from __future__ import annotations

VERSION = "plan/1.1"


def build(question: str, decision: dict, repo_name: str, tools_note: str, file_hints: str) -> list[dict]:
    return [
        {"role": "system", "content": (
            f"You plan read-only retrieval over the repository '{repo_name}' to answer a question. Available tools:\n"
            "- hybrid_queries: semantic+keyword search; optionally restrict source_types (SOURCE_CODE, DOCUMENTATION, "
            "CONFIGURATION, TEST, API_SPECIFICATION, DATABASE_SCHEMA, MIGRATION, GIT_HISTORY, ISSUE, PULL_REQUEST) "
            "and a path_prefix.\n"
            "- symbols: exact identifier lookup (functions, classes, methods) in the symbol index.\n"
            "- dependency_analysis: for the listed symbols: callers, callees, impact (transitive dependents), tests.\n"
            "- git_history / git_queries / commit_shas / latest_commits: commit and diff search.\n"
            "- issues / issue_queries: issue and pull request search.\n"
            "- file_paths / file_ranges: read specific files the user names.\n"
            f"{tools_note}"
            "Plan only what the question needs (usually 1-3 hybrid queries plus any exact symbols). Use exact "
            "identifiers from the question. Keep rationale to one sentence.")},
        {"role": "user", "content": (
            f"Question: {question}\nRetrieval decision: {decision}\n{file_hints}")},
    ]
