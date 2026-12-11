"""Pencatat memori di latar belakang dan perintah lupakan. Tidak pernah menghambat jawaban."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from ..brain.providers.base import ChatMessage
from . import extractor
from .extractor import DONT_REMEMBER, FORGET_LAST
from .store import MemoryError_, MemoryStore

log = logging.getLogger("xena.memory")

Ask = Callable[[list[ChatMessage]], Awaitable[str | None]]
Changed = Callable[[], Awaitable[None]]


class MemoryManager:
    def __init__(self, store: MemoryStore, ask: Ask, on_change: Changed | None = None) -> None:
        self.store = store
        self._ask = ask
        self._on_change = on_change
        self._task: asyncio.Task | None = None
        self.last_batch: list[int] = []  # ingatan dari pencatatan terakhir yang menambah sesuatu

    @property
    def pending(self) -> bool:
        return self._task is not None and not self._task.done()

    def schedule(self, user_text: str, assistant_text: str) -> asyncio.Task | None:
        """Catat dari satu giliran obrolan di latar belakang. Satu pencatatan pada satu waktu."""
        if not extractor.worth_extracting(user_text) or self.pending:
            return None
        self._task = asyncio.create_task(self._extract(user_text, assistant_text))
        return self._task

    async def _extract(self, user_text: str, assistant_text: str) -> None:
        try:
            raw = await self._ask(extractor.build_messages(user_text, assistant_text))
            if not raw:
                return
            added = []
            for category, text in extractor.parse_candidates(raw):
                try:
                    memory = await asyncio.to_thread(self.store.add, category, text)
                except MemoryError_:
                    continue
                if memory is not None:
                    added.append(memory.id)
            if added:
                self.last_batch = added
                await self._changed()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - pencatatan gagal tidak boleh mengganggu obrolan
            log.exception("Pencatatan memori gagal")

    async def _changed(self) -> None:
        if self._on_change is not None:
            await self._on_change()

    async def forget_last(self) -> str:
        """"Lupakan itu": batalkan pencatatan yang sedang berjalan, atau hapus yang terakhir dicatat."""
        if self.pending:
            assert self._task is not None
            self._task.cancel()
            await asyncio.wait({self._task})
            return "Oke, obrolan tadi tidak kucatat."
        texts = []
        for memory_id in self.last_batch:
            memory = await asyncio.to_thread(self.store.get, memory_id)
            if memory is not None:
                texts.append(memory.text)
        ids, self.last_batch = self.last_batch, []
        if not texts:
            return "Belum ada yang baru kucatat, jadi tidak ada yang perlu dilupakan."
        await asyncio.to_thread(self.store.delete_ids, ids)
        await self._changed()
        return "Oke, kulupakan: " + "; ".join(texts)

    async def run_command(self, command: str) -> str:
        if command == FORGET_LAST:
            return await self.forget_last()
        if command == DONT_REMEMBER:
            result = await self.forget_last()
            return "Baik, soal itu tidak akan kuingat. " + result
        return "Perintah memori tidak dikenal."
