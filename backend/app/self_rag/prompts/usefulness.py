"""ISUSE usefulness (and scope) evaluation prompt."""
from __future__ import annotations

VERSION = "isuse/1.2"

SCALE = ("1 = incorrect or irrelevant; 2 = major required information missing; 3 = partially useful; "
         "4 = useful and substantially complete; 5 = clear, accurate and sufficiently complete.")


def build(question: str, answer: str, retrieval_used: bool, repo_name: str, overview: bool = False) -> list[dict]:
    scope = ("" if retrieval_used else
             f"\nThis answer was produced WITHOUT looking at the repository '{repo_name}'. Set "
             "needs_repository_evidence=true if answering properly requires details of that repository, or if the "
             "answer makes claims about the repository.")
    if overview:
        scope += ("\nThis is a repository OVERVIEW question: judge whether the answer explains the main components, "
                  "their responsibilities and how they connect. Do not lower the score for missing per-function "
                  "implementation details or exhaustive field lists.")
    return [
        {"role": "system", "content": (
            "You are the ISUSE reflection step. Rate how well the answer satisfies the user's request on this scale: "
            f"{SCALE}\nCheck coverage of every part of the question, clarity, appropriate technical detail, examples, "
            "actionability, the requested format, and (for repository-specific claims) whether citations are present. "
            "An honest statement that something could not be found in the evidence is acceptable and should not be "
            "penalised as missing information if the evidence genuinely lacks it. List concrete missing_information "
            "and weaknesses; set needs_more_evidence=true only when more repository retrieval would likely fix the "
            f"gaps. feedback: specific revision instructions.{scope}")},
        {"role": "user", "content": f"Question: {question}\n\nAnswer:\n{answer}"},
    ]
