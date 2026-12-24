"""Run saved editorial jobs independently from the HTTP API."""

import asyncio
import logging
import signal
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.core.config import Settings, get_settings
from app.core.logging import setup_logging
from app.llm.base import LLMClient
from app.llm.factory import build_llm_client
from app.main import open_services
from app.observability.client import ObservedClient, observe_client
from app.workflows.business_collection import business_worker
from app.workflows.review_worker import ReviewWorker

logger = logging.getLogger(__name__)


@asynccontextmanager
async def run_worker(settings: Settings, llm: LLMClient | None = None) -> AsyncIterator[None]:
    if not settings.database_url:
        raise ValueError("DATABASE_URL is required to run the review worker.")
    async with (
        observe_client(llm or build_llm_client(settings), settings) as (client, ledger),
        open_services(settings, client) as services,
    ):
        assert services.repository is not None and services.editorial_graph is not None
        worker = ReviewWorker(
            services.repository,
            services.editorial_graph,
            concurrency=settings.review_worker_concurrency,
        )
        assert ledger is not None
        local = settings.model_copy(update={"llm_provider": "ollama"})
        collection_client = ObservedClient(llm or build_llm_client(local), ledger, local)
        async with (
            worker.run(),
            business_worker(settings.database_url.get_secret_value(), collection_client),
        ):
            logger.info("Review worker ready")
            yield


async def serve(settings: Settings) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    signals = (signal.SIGINT, signal.SIGTERM)
    for signum in signals:
        loop.add_signal_handler(signum, stop.set)
    try:
        async with run_worker(settings):
            await stop.wait()
    finally:
        for signum in signals:
            loop.remove_signal_handler(signum)


def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    asyncio.run(serve(settings))


if __name__ == "__main__":
    main()
