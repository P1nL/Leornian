import logging
import os
import time
from uuid import UUID

from celery import Celery, signals

from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.bootstrap.handbook_jobs import HandbookJobs
from leornian.bootstrap.material_change_reviews import MaterialChangeReviewWorkflow
from leornian.bootstrap.material_discovery import MaterialDiscoveryWorkflow
from leornian.bootstrap.material_intake import MaterialIntakeWorkflow
from leornian.bootstrap.material_search import MaterialSearchWorkflow
from leornian.bootstrap.material_sources import MaterialSourceWorkflow
from leornian.bootstrap.material_updates import MaterialUpdateWorkflow
from leornian.bootstrap.model_tests import ModelTestWorkflow
from leornian.bootstrap.note_suggestions import NoteSuggestions
from leornian.bootstrap.services import GoalWorkflow
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.platform.config import Settings
from leornian.platform.database import Database
from leornian.platform.diagnostics import configure_logging, elapsed_ms, event, log_context

settings = Settings()
app = Celery("leornian", broker=settings.broker_url)
app.conf.update(
    task_default_queue="leornian.foreground",
    task_routes={"leornian.knowledge.*": {"queue": "leornian.materials"}},
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=5,
    broker_transport_options=(
        {"visibility_timeout": 3600, "socket_timeout": 5}
        if settings.broker_url.startswith(("redis:", "rediss:")) else {}
    ),
)


@signals.setup_logging.connect
def worker_logging(**_kwargs):
    configure_logging(os.getenv("LEORNIAN_LOG_SERVICE", "worker"))


@signals.task_prerun.connect
def task_start(task, task_id, **_kwargs):
    if task.app is app:
        context = log_context(task_id=task_id, task=task.name)
        context.__enter__()
        task.request.leornian_log = (context, time.monotonic())
        event("task.started")


@signals.task_postrun.connect
def task_finish(task, state, **_kwargs):
    if observation := getattr(task.request, "leornian_log", None):
        context, started = observation
        try:
            event("task.finished", celery_state=state, duration_ms=elapsed_ms(started),
                  level=logging.ERROR if state == "FAILURE" else logging.INFO)
        finally:
            context.__exit__(None, None, None)


@app.task(name="leornian.learning.create_goal")
def create_goal(event_id: str) -> None:
    GoalWorkflow(Database(settings.database_url)).process_goal(UUID(event_id))


@app.task(name="leornian.tutor.teach")
def teach(run_id: str) -> None:
    run_id = UUID(run_id)
    with log_context(run_id=run_id), Database(settings.database_url).batch() as database:
        event("task.teach")
        AgentLoop(
            TutorWorkflow(database, settings),
            ChatCompletionsGateway(settings),
        ).run(run_id)


@app.task(name="leornian.platform.test_model_connection")
def test_model_connection(test_id: str) -> None:
    ModelTestWorkflow(Database(settings.database_url), settings).execute(UUID(test_id))


@app.task(name="leornian.learning.suggest_note")
def suggest_note(request_id: str) -> None:
    NoteSuggestions(Database(settings.database_url), settings).execute(UUID(request_id))


@app.task(name="leornian.tutor.organize_handbook", queue="leornian.materials")
def organize_handbook(job_id: str) -> None:
    HandbookJobs(Database(settings.database_url), settings).execute(UUID(job_id))


@app.task(name="leornian.knowledge.prepare_material")
def prepare_material(job_id: str) -> None:
    MaterialIntakeWorkflow(Database(settings.database_url), settings).execute(UUID(job_id))


@app.task(name="leornian.knowledge.search_material")
def search_material(search_id: str) -> None:
    MaterialSearchWorkflow(Database(settings.database_url), settings).execute(UUID(search_id))


@app.task(name="leornian.knowledge.review_material_change")
def review_material_change(review_id: str) -> None:
    MaterialChangeReviewWorkflow(Database(settings.database_url), settings).execute(UUID(review_id))


@app.task(name="leornian.knowledge.prepare_material_update")
def prepare_material_update(preparation_id: str) -> None:
    MaterialUpdateWorkflow(Database(settings.database_url), settings).execute(UUID(preparation_id))


@app.task(name="leornian.knowledge.check_material_source")
def check_material_source(observation_id: str) -> None:
    MaterialSourceWorkflow(Database(settings.database_url), settings).execute(UUID(observation_id))


@app.task(name="leornian.knowledge.discover_material")
def discover_material(discovery_id: str) -> None:
    MaterialDiscoveryWorkflow(Database(settings.database_url), settings).execute(UUID(discovery_id))
