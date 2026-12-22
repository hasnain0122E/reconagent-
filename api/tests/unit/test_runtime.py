"""A run accepted by an API call counts as busy before it starts, so pages wait for it."""

import uuid

from fastapi import BackgroundTasks

from app.graphs import runtime


async def test_queued_run_counts_as_running_until_it_ends():
    invoice_id = uuid.uuid4()
    seen: list[bool] = []

    async def run(queued_id: uuid.UUID) -> None:
        seen.append(await runtime.is_running(queued_id))

    background = BackgroundTasks()
    runtime.schedule(background, run, invoice_id)
    assert await runtime.is_running(invoice_id)  # the response is sent before the run starts
    await background()
    assert seen == [True]
    assert not await runtime.is_running(invoice_id)


async def test_a_failed_run_does_not_stay_busy():
    invoice_id = uuid.uuid4()

    async def run(_: uuid.UUID) -> None:
        raise RuntimeError("boom")

    background = BackgroundTasks()
    runtime.schedule(background, run, invoice_id)
    try:
        await background()
    except RuntimeError:
        pass
    assert not await runtime.is_running(invoice_id)
