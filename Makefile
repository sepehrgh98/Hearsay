.PHONY: start stop restart rebuild logs ps dev worker check test-live test-integration hooks data embed eval-retrieval eval-ablation eval-memory eval-precedents eval eval-compare

start:
	$(MAKE) -C backend start

stop:
	$(MAKE) -C backend stop

restart:
	$(MAKE) -C backend restart

rebuild:
	$(MAKE) -C backend rebuild

logs:
	$(MAKE) -C backend logs

ps:
	$(MAKE) -C backend ps

dev:
	$(MAKE) -C backend dev

worker:
	$(MAKE) -C backend worker

check:
	$(MAKE) -C backend check

test-live:
	$(MAKE) -C backend test-live

test-integration:
	$(MAKE) -C backend test-integration

hooks:
	$(MAKE) -C backend hooks

data:
	$(MAKE) -C backend data

embed:
	$(MAKE) -C backend embed ARGS="$(ARGS)"

eval-retrieval:
	$(MAKE) -C backend eval-retrieval

eval-ablation:
	$(MAKE) -C backend eval-ablation

eval-memory:
	$(MAKE) -C backend eval-memory ARGS="$(ARGS)"

eval-precedents:
	$(MAKE) -C backend eval-precedents

eval:
	$(MAKE) -C backend eval

eval-compare:
	$(MAKE) -C backend eval-compare

.PHONY: eval-fact-sheet-snapshot eval-fact-sheet eval-fact-sheet-compare
MODE ?= deterministic
eval-fact-sheet-snapshot:
	cd backend && uv run python -m evals.runners.fact_sheet snapshot $(ARGS)

eval-fact-sheet:
	cd backend && uv run python -m evals.runners.fact_sheet $(MODE) $(ARGS)

eval-fact-sheet-compare:
	cd backend && uv run python -m evals.runners.fact_sheet compare $(ARGS)
