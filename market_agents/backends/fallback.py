"""Backend dự phòng đa nhà cung cấp: nếu nhà cung cấp chính lỗi hẳn, tự chuyển sang nhà cung cấp kế tiếp."""
from __future__ import annotations

import logging
from typing import Callable

from ..llm import Agent, AgentError, AgentResult, Backend

log = logging.getLogger(__name__)


class FallbackBackend:
    """Thử lần lượt danh sách nhà cung cấp (khởi tạo lười cho nhà cung cấp dự phòng)."""

    def __init__(self, primary: Backend, fallbacks: list[tuple[str, Callable[[], Backend]]]):
        self._primary = primary
        self._fallbacks = fallbacks
        self._active: Backend = primary

    @property
    def model(self) -> str:
        return self._active.model

    def run(self, agent: Agent, prompt: str) -> AgentResult:
        try:
            return self._active.run(agent, prompt)
        except AgentError as first_err:
            if not self._fallbacks:
                raise
            last_err: Exception = first_err
            while self._fallbacks:
                name, factory = self._fallbacks.pop(0)
                log.warning("[%s] Nhà cung cấp hiện tại lỗi (%s) -> chuyển sang dự phòng %s",
                            agent.name, str(last_err)[:200], name)
                try:
                    candidate = factory()
                    result = candidate.run(agent, prompt)
                    self._active = candidate
                    return result
                except Exception as exc:  # noqa: BLE001
                    last_err = exc
            raise AgentError(str(last_err)) from last_err
