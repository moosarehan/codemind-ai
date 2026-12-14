"""LangGraph SQLite checkpointer lifecycle (data/checkpoints.db, separate from codemind.db).

The async saver (AsyncSqliteSaver over aiosqlite) is opened once for the API process lifetime and
closed on shutdown. Concurrent runs on the same thread are prevented by the chat service (per-thread
lock + active_run_id in SQLite) so two runs never overwrite each other's checkpoints.
"""
from __future__ import annotations

from contextlib import AsyncExitStack

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.core.config import get_settings


class CheckpointManager:
    def __init__(self, path: str | None = None):
        self.path = path or str(get_settings().checkpoint_path)
        self._stack: AsyncExitStack | None = None
        self.saver: AsyncSqliteSaver | None = None

    async def open(self) -> AsyncSqliteSaver:
        if self.saver is None:
            get_settings().ensure_directories()
            self._stack = AsyncExitStack()
            self.saver = await self._stack.enter_async_context(AsyncSqliteSaver.from_conn_string(self.path))
            await self.saver.setup()
            await self.saver.conn.execute("PRAGMA journal_mode=WAL")
            await self.saver.conn.execute(f"PRAGMA busy_timeout={get_settings().sqlite_busy_timeout_ms}")
        return self.saver

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack, self.saver = None, None

    async def delete_thread(self, thread_id: str) -> None:
        saver = await self.open()
        await saver.adelete_thread(thread_id)

    async def has_thread(self, thread_id: str) -> bool:
        saver = await self.open()
        return (await saver.aget_tuple({"configurable": {"thread_id": thread_id}})) is not None
