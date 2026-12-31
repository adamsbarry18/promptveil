"""
Generic SSE streaming utilities.

These helpers run a callable that accepts a progress emitter and stream its
Server-Sent Events to the client. They are transport-only and have no
dependency on any pipeline engine, so live FastAPI routes can stream progress
regardless of how the underlying work is orchestrated.
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import suppress

from fastapi import Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from core.cancellation import cancellation_scope
from core.logger import get_logger
from core.sse import ProgressEvent, create_keepalive_comment, create_sse_event

logger = get_logger("core.sse_stream")


async def stream_events(
    event_queue: asyncio.Queue[str | None],
    cancel_check: Callable[[], bool] | None,
) -> AsyncGenerator[str, None]:
    event_count = 0
    idle_ticks = 0
    while True:
        if cancel_check and cancel_check():
            break
        try:
            event = await asyncio.wait_for(event_queue.get(), timeout=0.5)
            if event is None:
                break
            event_count += 1
            yield event
        except TimeoutError:
            idle_ticks += 1
            if idle_ticks % 10 == 0:
                yield create_keepalive_comment()


async def run_pipeline_and_stream(
    *,
    run_callable: Callable[[Callable[[ProgressEvent], None]], BaseModel | Awaitable[BaseModel]],
    cancel_check: Callable[[], bool] | None = None,
) -> AsyncGenerator[str, None]:
    """
    Execute a callable that accepts a progress emitter and stream SSE.
    The callable should return a Pydantic BaseModel that will be serialized to JSON.
    """
    event_queue: asyncio.Queue[str | None] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def emit_progress(evt: ProgressEvent) -> None:
        if cancel_check and cancel_check():
            return
        sse = evt.to_sse()
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        if running_loop is loop:
            with suppress(asyncio.QueueFull):
                event_queue.put_nowait(sse)
            return

        asyncio.run_coroutine_threadsafe(event_queue.put(sse), loop)

    task: asyncio.Task[BaseModel] | None = None
    try:

        async def _runner() -> BaseModel:
            try:
                async with cancellation_scope(cancel_check):
                    if inspect.iscoroutinefunction(run_callable):
                        return await run_callable(emit_progress)

                    result = await asyncio.to_thread(run_callable, emit_progress)
                    if inspect.isawaitable(result):
                        return await result
                    return result
            finally:
                try:
                    await event_queue.put(None)
                except asyncio.CancelledError:
                    with suppress(asyncio.QueueFull):
                        event_queue.put_nowait(None)
                    raise
                except RuntimeError:
                    # Event loop already shutting down; nothing we can do.
                    pass

        task = asyncio.create_task(_runner())
        async for event in stream_events(event_queue, cancel_check):
            yield event

        # Get the result and convert to dict for serialization
        result_model = await task
        result_dict = result_model.model_dump()

        # If the model has a 'data' field, send that; otherwise send the entire model
        data_payload = result_dict.get("data", result_dict)
        yield create_sse_event("result", data_payload)
        yield create_sse_event("done", {"message": "Processing complete"})
    except asyncio.CancelledError:
        logger.info("SSE stream cancelled")
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        yield create_sse_event("cancelled", {"message": "Processing cancelled"})
    except Exception as e:
        logger.error(f"SSE stream error: {e}", exc_info=True)
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        yield create_sse_event("error", {"error": str(e)})


def pipeline_streaming_response(
    *,
    request: Request,
    run_callable: Callable[[Callable[[ProgressEvent], None]], BaseModel | Awaitable[BaseModel]],
    media_type: str = "text/event-stream",
    headers: Mapping[str, str] | None = None,
    disconnect_poll_interval: float = 0.5,
) -> StreamingResponse:
    """
    Build a StreamingResponse that runs a callable with cooperative cancellation.

    The run_callable should accept a progress emitter and return a Pydantic model.
    Cancellation propagation to the work task is handled inside `run_pipeline_and_stream`.
    """

    async def generator() -> AsyncGenerator[str, None]:
        cancel_event = asyncio.Event()

        def cancel_check() -> bool:
            return cancel_event.is_set()

        async def monitor_disconnect() -> None:
            try:
                while not cancel_event.is_set():
                    if await request.is_disconnected():
                        cancel_event.set()
                        break
                    await asyncio.sleep(disconnect_poll_interval)
            except asyncio.CancelledError:
                pass

        monitor_task = asyncio.create_task(monitor_disconnect())
        try:
            async for event in run_pipeline_and_stream(run_callable=run_callable, cancel_check=cancel_check):
                yield event
        finally:
            cancel_event.set()
            monitor_task.cancel()
            with suppress(asyncio.CancelledError):
                await monitor_task

    response_headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    if headers:
        response_headers.update(headers)

    return StreamingResponse(generator(), media_type=media_type, headers=response_headers)
