from __future__ import annotations

import logging
import time

from patchpilot_core import RunService, get_config
from patchpilot_core.task_source import PromptTaskSource
from patchpilot_integrations import GitHubProvider, LocalValidationRunner, OpenAICompatibleCoderProvider, PostgresRunStore, RedisQueueDispatcher
from patchpilot_reviewer import GalileoStructuredReviewer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def build_service() -> RunService:
    config = get_config()
    return RunService(
        config=config,
        store=PostgresRunStore(config.DATABASE_URL),
        queue=RedisQueueDispatcher(config.REDIS_URL),
        task_source=PromptTaskSource(),
        scm=GitHubProvider(),
        executor=OpenAICompatibleCoderProvider(),
        validator=LocalValidationRunner(),
        reviewer=GalileoStructuredReviewer(),
    )


def main() -> None:
    config = get_config()
    service = build_service()
    queue = service.queue
    logger.info("PatchPilot worker started.")
    while True:
        run_id = queue.pop(timeout_seconds=config.WORKER_POLL_SECONDS)
        if not run_id:
            continue
        logger.info("Processing run %s", run_id)
        try:
            service.process_run(run_id)
        except Exception as exc:
            logger.exception("Run %s failed", run_id)
            try:
                service.store.update_run(run_id, state="failed", error=str(exc))
                service.store.add_event(run_id, "failed", str(exc))
            except Exception:
                logger.exception("Failed to persist worker error for run %s", run_id)
        time.sleep(0.1)


if __name__ == "__main__":
    main()
