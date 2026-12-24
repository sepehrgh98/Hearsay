"""App factory. Start with: uvicorn --factory app.main:create_app

Nothing is built when this module is imported. `create_app()` reads the settings, and at
startup the LLM client, the corpus search index and the graphs are built once and shared
by all requests.
"""

import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from app.agents.assistant import EditorAssistant
from app.agents.context import ContextAssembler
from app.agents.style_guide import load_style_guide
from app.api import (
    assistant,
    audit,
    businesses,
    connectors,
    editor_accounts,
    fact_check,
    findings,
    health,
    library,
    memory,
    metrics,
    precedents,
    review,
    reviews,
    workspace,
)
from app.cache.storage import PostgresCache
from app.cache.verdicts import VerdictCache
from app.connectors.oauth import ConnectorOAuth
from app.connectors.proposals import ConnectorProposals
from app.connectors.reads import ConnectorReads
from app.connectors.store import ConnectorStore
from app.connectors.tools import ConnectorTools
from app.core.config import Settings, get_settings
from app.core.logging import setup_logging
from app.llm.base import LLMClient
from app.llm.factory import build_llm_client
from app.mcp.server import MCPHTTP, create_http_manager
from app.memory.precedents import PrecedentFinder
from app.observability.client import observe_client
from app.observability.ledger import capture_timings
from app.retrieval.base import Retriever
from app.retrieval.bm25 import BM25Retriever
from app.retrieval.corpus import Corpus, CorpusError, load_corpus
from app.retrieval.factory import (
    build_context_assembler,
    build_retriever,
    build_style_guide_agent,
    load_reranker,
)
from app.security.audit import Attribution, attribution
from app.security.injection_detector import InjectionDetector
from app.security.limits import DemoLimits, LimitHit
from app.storage.assistant import AssistantRepository
from app.storage.checkpoints import open_review_checkpointer
from app.storage.reviews import ReviewRepository
from app.storage.workspaces import WorkspaceRepository
from app.tools.catalog import build_tools
from app.tools.claims import MAX_TOOL_CLAIMS
from app.tools.registry import ToolRegistry
from app.workflows.assistant_graph import build_assistant_graph
from app.workflows.fact_check_graph import FactCheckGraph, build_fact_check_graph
from app.workflows.review_graph import ReviewGraph, build_review_graph

logger = logging.getLogger(__name__)


def _fact_check_graph(
    settings: Settings,
    llm: LLMClient,
    retriever: Retriever,
    assembler: ContextAssembler,
    *,
    max_claims: int,
    verdict_cache: VerdictCache | None = None,
) -> FactCheckGraph:
    return build_fact_check_graph(
        llm,
        retriever,
        top_k=settings.fact_check_top_k,
        context_assembler=assembler,
        max_retries=settings.max_retries,
        reranker_relevance_threshold=settings.reranker_relevance_threshold,
        confidence_threshold=settings.confidence_threshold,
        verification_mode=settings.verification_mode,
        escalation_threshold=settings.verification_escalation_threshold,
        max_claims=max_claims,
        verdict_cache=verdict_cache,
    )


@asynccontextmanager
async def build_fact_check(settings: Settings, llm: LLMClient) -> AsyncIterator[FactCheckGraph]:
    """Build the fact-check graph and keep its retriever open for the caller."""
    async with build_retriever(settings) as retriever:
        assembler = await build_context_assembler(settings, retriever)
        yield _fact_check_graph(
            settings, llm, retriever, assembler, max_claims=settings.fact_check_max_claims
        )


@dataclass(frozen=True)
class BackendServices:
    repository: ReviewRepository | None
    fact_check_graph: FactCheckGraph | None
    fact_check_error: str
    editorial_graph: ReviewGraph | None
    tools: ToolRegistry
    corpus: Corpus | None
    style_guide: Corpus
    precedents: PrecedentFinder | None


@asynccontextmanager
async def open_services(settings: Settings, client: LLMClient) -> AsyncIterator[BackendServices]:
    """Keep the data sources open for the HTTP app or a stdio connection."""
    async with AsyncExitStack() as resources:
        corpus: Corpus | None = None
        retriever: Retriever | None = None
        fact_check_graph: FactCheckGraph | None = None
        tool_fact_check_graph: FactCheckGraph | None = None
        fact_check_error = ""
        cache = None
        verdict_cache = None
        if settings.database_url and settings.fact_check_cache_enabled:
            cache = PostgresCache(settings.database_url.get_secret_value())
            await cache.initialize()
            verdict_cache = VerdictCache(cache, settings)
        try:
            corpus = load_corpus(settings.corpus_path)
            retriever = await resources.enter_async_context(
                build_retriever(settings, corpus, cache=cache)
            )
            assembler = await build_context_assembler(settings, retriever)
            fact_check_graph = _fact_check_graph(
                settings,
                client,
                retriever,
                assembler,
                max_claims=settings.fact_check_max_claims,
                verdict_cache=verdict_cache,
            )
            tool_max_claims = min(settings.fact_check_max_claims, MAX_TOOL_CLAIMS)
            tool_fact_check_graph = (
                fact_check_graph
                if tool_max_claims == settings.fact_check_max_claims
                else _fact_check_graph(
                    settings,
                    client,
                    retriever,
                    assembler,
                    max_claims=tool_max_claims,
                    verdict_cache=verdict_cache,
                )
            )
            logger.info("Fact-check ready: retriever=%s", settings.retriever)
        except CorpusError as exc:
            if settings.review_include_fact_check:
                raise RuntimeError(f"REVIEW_INCLUDE_FACT_CHECK is true, but: {exc}") from exc
            fact_check_error = str(exc)
            logger.warning("Fact-checking unavailable: %s", exc)

        repository = None
        editorial_graph = None
        finder = None
        if settings.database_url:
            reranker = await load_reranker(settings)
            finder = PrecedentFinder(reranker)
            database_url = settings.database_url.get_secret_value()
            repository = ReviewRepository(database_url, demo_mode=settings.demo_mode)
            await repository.initialize()
            checkpointer = await resources.enter_async_context(
                open_review_checkpointer(database_url)
            )
            editorial_graph = build_review_graph(
                client,
                fact_check=fact_check_graph,
                fact_check_max_concurrency=settings.fact_check_max_concurrency,
                checkpointer=checkpointer,
                editorial=True,
                revision_store=repository,
                audit=repository.audit,
                style_guide=await build_style_guide_agent(settings, client, reranker),
            )

        guide = load_style_guide()
        tools = build_tools(
            corpus=corpus,
            retriever=retriever,
            fact_check_graph=tool_fact_check_graph,
            fact_check_max_concurrency=settings.fact_check_max_concurrency,
            repository=repository,
            review_graph=editorial_graph,
            style_guide=guide,
            style_retriever=BM25Retriever(guide),
        )
        yield BackendServices(
            repository,
            fact_check_graph,
            fact_check_error,
            editorial_graph,
            tools,
            corpus,
            guide,
            finder,
        )


def create_app(settings: Settings | None = None, llm: LLMClient | None = None) -> FastAPI:
    """Build the FastAPI app. Tests pass their own settings and a FakeLLM."""
    settings = settings or get_settings()
    setup_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with (
            observe_client(llm or build_llm_client(settings), settings) as (client, ledger),
            open_services(settings, client) as services,
            AsyncExitStack() as resources,
        ):
            app.state.ledger = ledger
            app.state.demo_limits = DemoLimits(settings) if settings.demo_mode else None
            app.state.settings = settings
            app.state.review_repository = services.repository
            app.state.audit_repository = services.repository.audit if services.repository else None
            app.state.fact_check_graph = services.fact_check_graph
            app.state.fact_check_error = services.fact_check_error
            app.state.graph = build_review_graph(
                client,
                fact_check=services.fact_check_graph
                if settings.review_include_fact_check
                else None,
                fact_check_max_concurrency=settings.fact_check_max_concurrency,
            )
            app.state.editorial_graph = services.editorial_graph
            app.state.tools = services.tools
            app.state.style_guide = services.style_guide
            app.state.precedents = services.precedents
            if settings.demo_mode and settings.database_url:
                app.state.workspaces = WorkspaceRepository(
                    settings.database_url.get_secret_value(), settings.workspace_ttl_days
                )
                await resources.enter_async_context(
                    workspace.cleanup_workspaces(app.state.workspaces)
                )
            app.state.connector_store = (
                ConnectorStore(settings.database_url, settings.connector_token_key)
                if settings.database_url is not None and settings.connector_token_key is not None
                else None
            )
            app.state.connector_oauth = None
            app.state.connector_tools = None
            app.state.connector_reads = None
            proposals = None
            if (
                app.state.connector_store is not None
                and settings.connector_oauth_callback_url
                and settings.database_url is not None
                and settings.connector_token_key is not None
            ):
                oauth = ConnectorOAuth(
                    app.state.connector_store,
                    settings.connector_oauth_callback_url,
                    limits=app.state.demo_limits,
                    github_client_id=settings.connector_github_client_id,
                    github_client_secret=settings.connector_github_client_secret,
                )
                app.state.connector_oauth = oauth
                detector = InjectionDetector(client)
                catalog = ConnectorTools(settings.database_url, oauth, detector)
                app.state.connector_tools = catalog
                proposals = ConnectorProposals(
                    settings.database_url, settings.connector_token_key, catalog
                )
                app.state.connector_reads = ConnectorReads(
                    app.state.connector_store, catalog, detector
                )
                resources.push_async_callback(oauth.close)
            app.state.connector_proposals = proposals
            app.state.assistant_repository = None
            app.state.assistant_graph = None
            if settings.database_url is not None and services.repository is not None:
                app.state.assistant_repository = AssistantRepository(
                    settings.database_url.get_secret_value(), proposals
                )
                app.state.assistant_graph = build_assistant_graph(
                    EditorAssistant(client), services.tools, services.corpus
                )
            mcp_http = create_http_manager(
                services.tools,
                allow_write=settings.mcp_allow_write,
                audit=app.state.audit_repository,
                limits=app.state.demo_limits,
            )
            await resources.enter_async_context(mcp_http.run())
            app.state.mcp_http = mcp_http
            logger.info("EditoralFlow ready, LLM provider=%s", settings.llm_provider)
            yield

    app = FastAPI(title="EditoralFlow", lifespan=lifespan)

    @app.exception_handler(LimitHit)
    async def handle_limit(request: Request, exc: LimitHit) -> Response:
        return await workspace.limit_response(request, exc)

    if settings.database_url:

        @app.middleware("http")
        async def record_step_timings(
            request: Request, call_next: RequestResponseEndpoint
        ) -> Response:
            ip_hash = None
            if settings.audit_ip_hash_key and request.client:
                ip_hash = hmac.digest(
                    settings.audit_ip_hash_key.get_secret_value().encode(),
                    request.client.host.encode(),
                    "sha256",
                ).hex()

            async def dispatch(req: Request) -> Response:
                with capture_timings(req.app.state.ledger):
                    response = await call_next(req)
                if req.method == "POST" and req.url.path in {"/review", "/fact-check"}:
                    await req.app.state.audit_repository.record(
                        "quick_check",
                        details={"route": req.url.path, "status": response.status_code},
                    )
                return response

            token = attribution.set(Attribution(ip_hash=ip_hash))
            try:
                if settings.demo_mode:
                    return await workspace.demo_request(request, dispatch)
                return await dispatch(request)
            finally:
                attribution.reset(token)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(assistant.router)
    app.include_router(audit.router)
    app.include_router(businesses.router)
    app.include_router(editor_accounts.router)
    app.include_router(connectors.router)
    app.include_router(workspace.router)
    app.include_router(library.router)
    app.include_router(metrics.router)
    app.include_router(review.router)
    app.include_router(reviews.router)
    app.include_router(findings.router)
    app.include_router(memory.router)
    app.include_router(precedents.router)
    app.include_router(fact_check.router)
    app.include_router(health.router)
    app.router.routes.append(Route("/mcp", endpoint=MCPHTTP()))
    return app
