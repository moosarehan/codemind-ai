"""Run one Self-RAG turn: lock the thread, invoke the checkpointed graph, persist results.

Only the validated final answer is ever returned/streamed as the answer; intermediate drafts are
never exposed (streaming emits reflection *status* events only).
"""
from __future__ import annotations

import asyncio
import time
import uuid
from datetime import timedelta
from typing import Awaitable, Callable

from langgraph.errors import GraphRecursionError
from sqlalchemy import update

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.models import Citation, Conversation, Message, ReflectionReport, Repository, RepositorySnapshot, utcnow
from app.database.session import session_scope
from app.integrations.model_provider import ProviderAuthError, ProviderError, ProviderModelUnavailable, ProviderQuotaError, UsageTracker
from app.self_rag.graph import compile_graph
from app.self_rag.nodes.base import Services
from app.self_rag.prompts import ALL as PROMPT_VERSIONS
from app.self_rag.state import initial_turn_state

log = get_logger(__name__)
_thread_locks: dict[str, asyncio.Lock] = {}
RUN_LOCK_TTL = timedelta(minutes=15)


class ThreadBusy(RuntimeError):
    pass


def _lock_for(thread_id: str) -> asyncio.Lock:
    return _thread_locks.setdefault(thread_id, asyncio.Lock())


def _acquire_db_run(conv_id: str, run_id: str) -> bool:
    now = utcnow()
    with session_scope() as db:
        res = db.execute(update(Conversation).where(Conversation.id == conv_id).where(
            (Conversation.active_run_id.is_(None)) | (Conversation.active_run_started_at < now - RUN_LOCK_TTL))
            .values(active_run_id=run_id, active_run_started_at=now))
        return res.rowcount == 1


def _release_db_run(conv_id: str, run_id: str) -> None:
    with session_scope() as db:
        db.execute(update(Conversation).where(Conversation.id == conv_id, Conversation.active_run_id == run_id)
                   .values(active_run_id=None, active_run_started_at=None))


def build_report(state: dict, tracker: UsageTracker, latency_ms: float) -> dict:
    s = get_settings()
    decision = state.get("retrieval_decision") or {}
    stats = state.get("retrieval_stats") or {}
    grounding = state.get("grounding_result") or {}
    return {
        "run_id": state.get("run_id"),
        "question": state.get("original_question"), "standalone_question": state.get("standalone_question"),
        "retrieval_required": bool(state.get("retrieval_required")),
        "retrieval_decision": decision.get("decision"), "intent": decision.get("intent"),
        "decision_confidence": decision.get("confidence"), "decision_reason": decision.get("decision_reason"),
        "safeguard_overrides": decision.get("safeguard_overrides", []),
        "retrieval_sources": state.get("retrieval_sources") or [],
        "retrieval_query_count": len(set((state.get("query_history") or []) + (state.get("search_queries") or []))) if state.get("retrieval_required") else 0,
        "qdrant_queries": stats.get("qdrant_queries", 0), "tool_calls": stats.get("tool_calls", {}),
        "retrieved_count": stats.get("retrieved_total", 0),
        "evidence_count": len(state.get("evidence_registry") or {}),
        "relevant_count": len(state.get("relevant_documents") or []),
        "rejected_count": len(state.get("rejected_documents") or []),
        "relevance_grades": state.get("relevance_grades") or [],
        "sufficiency": state.get("sufficiency") or {},
        "sufficiency_status": (state.get("sufficiency") or {}).get("status"),
        "grounding_label": grounding.get("overall"),
        "grounding_deterministic": grounding.get("deterministic"),
        "claims": state.get("answer_claims") or [],
        "usefulness_score": state.get("usefulness_score"),
        "usefulness": state.get("usefulness_result") or {},
        "usefulness_threshold": s.usefulness_threshold,
        "retrieval_attempts": state.get("retrieval_attempts", 0),
        "generation_attempts": state.get("generation_attempts", 0),
        "max_retries": state.get("maximum_retries"),
        "route": state.get("route") or [],
        "events": state.get("reflection_events") or [],
        "final_status": state.get("final_status"),
        "limitations": state.get("limitations") or [],
        "errors": state.get("errors") or [],
        "model_usage": tracker.summary(),
        "models": {"llm": s.llm_model, "embedding": s.dense_embedding_model, "sparse": s.sparse_embedding_model,
                   "thinking_enabled": s.llm_enable_thinking},
        "prompt_versions": PROMPT_VERSIONS,
        "latency_ms": round(latency_ms, 1),
        "timing_ms": state.get("timing_information") or {},
        "note": ("Prompt-based Self-RAG-inspired workflow (LangGraph); reflection labels and scores are automated "
                 "LLM judgements, not a trained reflection-token model or calibrated probabilities."),
    }


async def run_turn(*, graph, user_id: str, thread_id: str, question: str,
                   emit: Callable[[dict], Awaitable[None]] | None = None, options: dict | None = None,
                   persist: bool = True, llm=None) -> dict:
    s = get_settings()
    with session_scope() as db:
        conv = db.query(Conversation).filter(Conversation.thread_id == thread_id).one_or_none()
        if conv is None or conv.user_id != user_id:
            raise PermissionError("Conversation not found")
        repo = db.get(Repository, conv.repository_id)
        snapshot_id = conv.snapshot_id or (repo.active_snapshot_id if repo else None)
        snap = db.get(RepositorySnapshot, snapshot_id) if snapshot_id else None
        conv_id, workspace_id = conv.id, conv.workspace_id
        repo_name = repo.name if repo else ""
        collection = snap.collection_name if snap else ""
    run_id = str(uuid.uuid4())
    lock = _lock_for(thread_id)
    if lock.locked():
        raise ThreadBusy("Another question is still being processed in this conversation")
    async with lock:
        if persist and not _acquire_db_run(conv_id, run_id):
            raise ThreadBusy("Another question is still being processed in this conversation")
        tracker = UsageTracker()
        svc = Services(llm=llm, tracker=tracker, emit=emit) if llm is not None else Services(tracker=tracker, emit=emit)
        inp = initial_turn_state(question, user_id=user_id, workspace_id=workspace_id, repository_id=conv.repository_id,
                                 repository_name=repo_name, snapshot_id=snapshot_id or "", collection=collection or "",
                                 thread_id=thread_id, max_retrieval=s.max_retrieval_retries,
                                 max_generation=s.max_generation_retries, max_seconds=s.max_execution_seconds,
                                 options=options)
        inp["run_id"] = run_id
        config = {"configurable": {"thread_id": thread_id, "services": svc}, "recursion_limit": s.max_graph_steps}
        user_msg_id = None
        if persist:
            with session_scope() as db:
                um = Message(conversation_id=conv_id, role="user", content=question, snapshot_id=snapshot_id, run_id=run_id)
                db.add(um)
                db.flush()
                user_msg_id = um.id
        t0 = time.perf_counter()
        error = None
        try:
            final_state = await graph.ainvoke(inp, config)
        except GraphRecursionError:
            error = "The reasoning workflow exceeded its maximum number of steps and was stopped."
        except ProviderAuthError as exc:
            error = f"NVIDIA authentication failed: {exc}"
        except ProviderQuotaError as exc:
            error = f"NVIDIA rate limit or quota exhausted: {exc}"
        except ProviderModelUnavailable as exc:
            error = f"Configured NVIDIA model unavailable: {exc}"
        except ProviderError as exc:
            error = f"NVIDIA request failed: {exc}"
        finally:
            if persist:
                _release_db_run(conv_id, run_id)
        latency = (time.perf_counter() - t0) * 1000
        if error:
            # Roll the failed turn out of the checkpoint so the next question starts cleanly.
            log.warning("Run %s failed: %s", run_id, error)
            final_state = {**inp, "final_answer": f"Sorry - {error}", "final_status": "error", "errors": [error],
                           "route": [], "reflection_events": []}
            try:  # keep the checkpointed conversation consistent (question followed by an error reply)
                from langchain_core.messages import AIMessage

                await graph.aupdate_state(config, {"messages": [AIMessage(content=final_state["final_answer"])]})
            except Exception:  # noqa: BLE001 - best effort
                pass
        report = build_report(final_state, tracker, latency)
        registry = final_state.get("evidence_registry") or {}
        retrieved = [registry[k] for k in sorted(registry, key=lambda x: int(x[1:]) if x[1:].isdigit() else 0)]
        result = {"run_id": run_id, "answer": final_state.get("final_answer", ""), "citations": final_state.get("citations") or [],
                  "status": final_state.get("final_status"), "limitations": final_state.get("limitations") or [],
                  "report": report, "snapshot_id": snapshot_id}
        if not persist:  # evaluation needs the ranked evidence lists (not stored in reports)
            result["retrieved_evidence"] = retrieved
            result["relevant_evidence"] = list(final_state.get("relevant_documents") or [])
        if persist:
            with session_scope() as db:
                am = Message(conversation_id=conv_id, role="assistant", content=result["answer"], snapshot_id=snapshot_id,
                             run_id=run_id, status="ERROR" if error else "COMPLETE",
                             meta={"status": result["status"], "limitations": result["limitations"]})
                db.add(am)
                db.flush()
                for c in result["citations"]:
                    db.add(Citation(message_id=am.id, number=c["number"], evidence_id=c["evidence_id"],
                                    source_type=c["source_type"], label=c["label"][:1000], file_path=c.get("file_path"),
                                    start_line=c.get("start_line"), end_line=c.get("end_line"),
                                    page_number=c.get("page_number"), commit_sha=c.get("commit_sha"), url=c.get("url"),
                                    chunk_id=c.get("chunk_id"), snapshot_id=c.get("snapshot_id")))
                db.add(ReflectionReport(message_id=am.id, conversation_id=conv_id, run_id=run_id,
                                        retrieval_required=report["retrieval_required"], grounding_label=report["grounding_label"],
                                        usefulness_score=report["usefulness_score"], sufficiency_status=report["sufficiency_status"],
                                        retrieval_attempts=report["retrieval_attempts"],
                                        generation_attempts=report["generation_attempts"],
                                        llm_calls=tracker.llm_calls, prompt_tokens=tracker.prompt_tokens,
                                        completion_tokens=tracker.completion_tokens, latency_ms=latency, report=report))
                conv_row = db.get(Conversation, conv_id)
                conv_row.updated_at = utcnow()
                if conv_row.title == "New conversation":
                    conv_row.title = question.strip().splitlines()[0][:80]
                result["message_id"] = am.id
                result["user_message_id"] = user_msg_id
        return result


_compiled = None


async def get_graph(checkpoint_manager):
    global _compiled
    if _compiled is None:
        saver = await checkpoint_manager.open()
        _compiled = compile_graph(saver)
    return _compiled


def reset_graph() -> None:
    global _compiled
    _compiled = None
