"""The three execution architectures being compared.

Each takes a list of questions and returns finished requests in the same order.
All questions count as arriving at the same moment.
"""

import asyncio

from src.workflow import STAGES, Request, run_request, run_stage


async def run_sequential(questions, context):
    """V1: finish each request completely before starting the next."""
    requests = [Request(question) for question in questions]
    for request in requests:
        await run_request(request, context)
    return requests


async def run_concurrent(questions, context, limit):
    """V2: run up to `limit` whole requests at the same time."""
    requests = [Request(question) for question in questions]
    # A semaphore is a counter of free slots. "async with" takes a slot, waiting
    # if there are none, and gives it back at the end.
    slots = asyncio.Semaphore(limit)

    async def run_in_slot(request):
        async with slots:
            await run_request(request, context)

    await asyncio.gather(*(run_in_slot(request) for request in requests))
    return requests


async def run_staged(questions, context, workers, queue_size):
    """V3: give each stage its own queue and its own workers.

    `workers` maps each stage name to a number, such as {"plan": 2, ...}. A
    worker handles one request at a time, so this is also the stage's
    concurrency limit.
    """
    requests = [Request(question) for question in questions]
    names = list(STAGES)
    queues = {name: asyncio.Queue(maxsize=queue_size) for name in names}
    next_stage = dict(zip(names, names[1:]))  # {"plan": "query", "query": "answer"}

    async def work(name):
        while True:
            request = await queues[name].get()
            await run_stage(name, request, context)
            if name in next_stage and not request.error:
                # put() waits while the next queue is full. This slows down the
                # earlier stage instead of letting work pile up (backpressure).
                await queues[next_stage[name]].put(request)
            queues[name].task_done()

    tasks = [
        asyncio.create_task(work(name)) for name in names for _ in range(workers[name])
    ]
    try:
        for request in requests:
            await queues[names[0]].put(request)
        # join() waits until every item in a queue is done. Going in stage order
        # works because an item enters the next queue before it leaves this one.
        for name in names:
            await queues[name].join()
    finally:
        # Workers loop forever, so stop them once the queues are empty.
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    return requests
