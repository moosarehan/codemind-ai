"""Pydantic schemas for every structured (decision/grading) LLM output in the Self-RAG graph.

Scores and confidences are model-generated estimates, not calibrated probabilities.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

RetrieveDecisionLabel = Literal[
    "NO_RETRIEVAL", "RETRIEVE_CODE", "RETRIEVE_DOCUMENTATION", "RETRIEVE_GIT_HISTORY", "RETRIEVE_ISSUES",
    "RETRIEVE_TESTS", "RETRIEVE_DEPENDENCIES", "MULTI_SOURCE_RETRIEVAL",
]
Intent = Literal["GENERAL_PROGRAMMING", "CODEBASE_ANALYSIS", "ARCHITECTURE", "GIT_HISTORY", "DEPENDENCY_ANALYSIS",
                 "TESTING", "ISSUE_TRACKING", "DOCUMENTATION", "MULTI_SOURCE", "OUT_OF_SCOPE"]
SourceName = Literal["SOURCE_CODE", "DOCUMENTATION", "CONFIGURATION", "TEST", "API_SPECIFICATION", "DATABASE_SCHEMA",
                     "MIGRATION", "GIT_HISTORY", "ISSUE", "PULL_REQUEST", "DEPENDENCIES"]


def _trim_list(v, n):
    return [x for x in (v or []) if x][:n]


class ContextualizedQuestion(BaseModel):
    standalone_question: str = Field(description="Self-contained rewrite of the latest user question")
    is_follow_up: bool = False


class RetrievalDecision(BaseModel):
    retrieval_required: bool
    decision: RetrieveDecisionLabel
    intent: Intent
    required_sources: list[SourceName] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    decision_reason: str = Field(description="One concise sentence")

    @field_validator("search_queries")
    @classmethod
    def _q(cls, v):
        return _trim_list(v, 4)


class HybridQuery(BaseModel):
    query: str
    source_types: list[SourceName] = Field(default_factory=list)
    path_prefix: str | None = None


class FileRange(BaseModel):
    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class RetrievalPlan(BaseModel):
    hybrid_queries: list[HybridQuery] = Field(default_factory=list)
    symbols: list[str] = Field(default_factory=list, description="Exact identifiers to look up")
    dependency_analysis: list[Literal["callers", "callees", "impact", "tests"]] = Field(default_factory=list)
    git_history: bool = False
    git_queries: list[str] = Field(default_factory=list)
    commit_shas: list[str] = Field(default_factory=list)
    latest_commits: bool = False
    issues: bool = False
    issue_queries: list[str] = Field(default_factory=list)
    file_paths: list[str] = Field(default_factory=list, description="Repository paths the question explicitly names")
    file_ranges: list[FileRange] = Field(default_factory=list)
    rationale: str = ""

    @field_validator("hybrid_queries")
    @classmethod
    def _hq(cls, v):
        return v[:5]

    @field_validator("symbols", "git_queries", "commit_shas", "issue_queries", "file_paths")
    @classmethod
    def _l(cls, v):
        return _trim_list(v, 5)


class EvidenceGrade(BaseModel):
    evidence_id: str
    label: Literal["RELEVANT", "PARTIALLY_RELEVANT", "IRRELEVANT"]
    score: float = Field(ge=0, le=1)
    explanation: str = Field(description="One concise sentence")
    relevant_sections: list[str] = Field(default_factory=list)


class RelevanceGrades(BaseModel):
    grades: list[EvidenceGrade]


class SufficiencyResult(BaseModel):
    status: Literal["SUFFICIENT", "PARTIAL", "INSUFFICIENT"]
    sufficient: bool
    covered_aspects: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    missing_sources: list[SourceName] = Field(default_factory=list)
    missing_symbols: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    reason: str = ""


class RewrittenQueries(BaseModel):
    hybrid_queries: list[HybridQuery] = Field(default_factory=list)
    symbols: list[str] = Field(default_factory=list)
    file_paths: list[str] = Field(default_factory=list)
    use_git_history: bool = False
    git_queries: list[str] = Field(default_factory=list)
    use_issues: bool = False
    dependency_analysis: list[Literal["callers", "callees", "impact", "tests"]] = Field(default_factory=list)
    rationale: str = ""

    @field_validator("hybrid_queries")
    @classmethod
    def _hq(cls, v):
        return v[:4]


class Claim(BaseModel):
    claim_id: str
    text: str
    cited_evidence: list[str] = Field(default_factory=list)
    repository_specific: bool = True


class ClaimList(BaseModel):
    claims: list[Claim]


class ClaimVerdict(BaseModel):
    claim_id: str
    status: Literal["SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED", "CONTRADICTED"]
    supporting_evidence: list[str] = Field(default_factory=list)
    contradicting_evidence: list[str] = Field(default_factory=list)
    explanation: str = ""
    missing_evidence: str | None = None


class GroundingEvaluation(BaseModel):
    verdicts: list[ClaimVerdict]
    overall: Literal["FULLY_SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED"]
    needs_more_evidence: bool = False
    feedback: str = ""


class GroundedClaim(BaseModel):
    """One claim extracted from the answer together with its ISSUP verdict (single-call grounding)."""
    claim_id: str
    text: str
    cited_evidence: list[str] = Field(default_factory=list)
    repository_specific: bool = True
    status: Literal["SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED", "CONTRADICTED"]
    supporting_evidence: list[str] = Field(default_factory=list)
    contradicting_evidence: list[str] = Field(default_factory=list)
    explanation: str = ""
    missing_evidence: str | None = None


class CombinedGrounding(BaseModel):
    claims: list[GroundedClaim]
    overall: Literal["FULLY_SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED"]
    needs_more_evidence: bool = False
    feedback: str = ""

    @field_validator("claims")
    @classmethod
    def _cap(cls, v):
        return v[:15]


class UsefulnessGrade(BaseModel):
    score: int = Field(ge=1, le=5)
    covers_question: bool
    missing_information: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    format_ok: bool = True
    needs_more_evidence: bool = False
    needs_repository_evidence: bool = False
    feedback: str = ""


class ConversationSummary(BaseModel):
    summary: str
