import logging
import signal
import threading
from collections.abc import Callable
from uuid import UUID

from leornian.platform.config import Settings
from leornian.platform.database import Database
from leornian.platform.diagnostics import configure_logging, event

logger = logging.getLogger(__name__)


def relay_once(database: Database, publish: Callable[[UUID], None], seconds: int = 15) -> int:
    with database.transaction() as connection:
        rows = connection.execute(
            "SELECT o.event_id FROM platform.outbox o "
            "JOIN platform.jobs j ON j.id = o.job_id "
            "WHERE j.status = 'queued' AND (o.published_at IS NULL "
            "OR o.published_at < now() - make_interval(secs => %s)) "
            "ORDER BY o.created_at LIMIT 50 FOR UPDATE OF o SKIP LOCKED",
            (seconds,),
        ).fetchall()
        for row in rows:
            publish(row["event_id"])
            connection.execute(
                "UPDATE platform.outbox SET published_at = now(), "
                "delivery_count = delivery_count + 1 "
                "WHERE event_id = %s",
                (row["event_id"],),
            )
        return len(rows)


def relay_runs_once(database: Database, publish: Callable[[UUID], None], seconds: int = 15) -> int:
    with database.transaction() as connection:
        rows = connection.execute(
            "SELECT w.run_id FROM runtime.wakeups w JOIN runtime.runs r ON r.id = w.run_id "
            "WHERE (r.status = 'queued' OR (r.status = 'running' AND r.lease_until < now())) "
            "AND (w.published_at IS NULL OR w.published_at < now() - make_interval(secs => %s)) "
            "ORDER BY r.created_at LIMIT 50 FOR UPDATE OF w SKIP LOCKED",
            (seconds,),
        ).fetchall()
        for row in rows:
            # Wakeups request coordination only. Runtime rechecks leases and call facts.
            result = publish(row["run_id"])
            event("relay.teach_enqueued", run_id=row["run_id"], task_id=getattr(result, "id", None))
            connection.execute(
                "UPDATE runtime.wakeups SET published_at = now(), "
                "delivery_count = delivery_count + 1 "
                "WHERE run_id = %s",
                (row["run_id"],),
            )
        return len(rows)


def relay_model_tests_once(database, publish, seconds=15):
    with database.transaction() as connection:
        rows = connection.execute(
            "SELECT id FROM platform.model_connection_tests WHERE status='queued' "
            "AND (published_at IS NULL OR published_at<now()-make_interval(secs=>%s)) "
            "ORDER BY created_at,id LIMIT 50 FOR UPDATE SKIP LOCKED",
            (seconds,),
        ).fetchall()
        for row in rows:
            publish(row["id"])
            connection.execute(
                "UPDATE platform.model_connection_tests SET published_at=now() WHERE id=%s",
                (row["id"],),
            )
        return len(rows)


def relay_materials_once(database, publish, seconds=15, *, settings=None):
    from leornian.bootstrap.material_processing import PROCESSING_DUE, configuration_ready
    from leornian.modules.knowledge.intake import MaterialIntake
    from leornian.modules.knowledge.source_acquisition import MaterialSources

    settings = settings or Settings()
    published = 0
    with database.transaction() as connection, connection.cursor(name="material_jobs") as rows:
        # A missing optional model must not consume a slot in the next dispatch batch.
        rows.itersize = 50
        rows.execute(
            "SELECT id,state,phase,session_digest,upload_id FROM knowledge.material_jobs j "
            "WHERE (state='queued' OR (state='parsing' AND lease_until<now()) "
            f"OR ({PROCESSING_DUE})) "
            "AND next_run_at<=now() AND NOT background_deferred "
            "AND (published_at IS NULL OR published_at<now()-make_interval(secs=>%s)) "
            "ORDER BY next_run_at,updated_at,id FOR UPDATE OF j SKIP LOCKED",
            (seconds,),
        )
        for row in rows:
            if not configuration_ready(connection, settings, row):
                continue
            if not MaterialSources(connection).job_selected(row["id"]):
                MaterialIntake(connection).defer_background(row["id"])
                continue
            publish(row["id"])
            connection.execute(
                "UPDATE knowledge.material_jobs SET published_at=now() WHERE id=%s",
                (row["id"],),
            )
            published += 1
            if published == 50:
                break
        return published


def relay_material_searches_once(database, publish, seconds=15):
    with database.transaction() as connection:
        rows = connection.execute(
            "SELECT id FROM knowledge.material_searches "
            "WHERE (status IN ('queued','waiting_config','waiting_dependency','blocked_unknown') "
            "OR (status='processing' AND lease_until<now())) "
            "AND coalesce(error_code,'') NOT IN ('node_material_review_failed','unauthorized') "
            "AND (published_at IS NULL OR published_at<now()-make_interval(secs=>%s)) "
            "ORDER BY published_at NULLS FIRST,created_at,id LIMIT 50 FOR UPDATE SKIP LOCKED",
            (seconds,),
        ).fetchall()
        for row in rows:
            publish(row["id"])
            connection.execute(
                "UPDATE knowledge.material_searches SET published_at=now() WHERE id=%s",
                (row["id"],),
            )
        return len(rows)


def relay_material_change_reviews_once(database, publish, seconds=15):
    with database.transaction() as connection:
        rows = connection.execute(
            "SELECT id FROM knowledge.material_change_reviews "
            "WHERE (status IN ('queued','waiting_config','blocked_unknown') "
            "OR (status='processing' AND lease_until<now())) AND next_run_at<=now() "
            "AND (published_at IS NULL OR published_at<now()-make_interval(secs=>%s)) "
            "ORDER BY published_at NULLS FIRST,next_run_at,id LIMIT 50 FOR UPDATE SKIP LOCKED",
            (seconds,),
        ).fetchall()
        for row in rows:
            publish(row["id"])
            connection.execute(
                "UPDATE knowledge.material_change_reviews SET published_at=now() WHERE id=%s",
                (row["id"],),
            )
        return len(rows)


def relay_material_updates_once(database, publish, seconds=15):
    with database.transaction() as connection:
        rows = connection.execute(
            "SELECT id FROM knowledge.material_update_preparations "
            "WHERE (status IN ('queued','waiting_config','blocked_unknown') "
            "OR (status='processing' AND lease_until<now())) AND next_run_at<=now() "
            "AND (published_at IS NULL OR published_at<now()-make_interval(secs=>%s)) "
            "ORDER BY published_at NULLS FIRST,next_run_at,id LIMIT 50 FOR UPDATE SKIP LOCKED",
            (seconds,),
        ).fetchall()
        for row in rows:
            publish(row["id"])
            connection.execute(
                "UPDATE knowledge.material_update_preparations SET published_at=now() WHERE id=%s",
                (row["id"],),
            )
        return len(rows)


def main(stopped=None) -> None:
    # Composition belongs to entrypoints, not the shared relay implementation.
    from leornian.bootstrap.automatic_supply import AutomaticSupply
    from leornian.bootstrap.execution_environments import ExecutionEnvironmentWorkflow
    from leornian.bootstrap.handbook_jobs import HandbookJobs
    from leornian.bootstrap.journey import JourneyWorkflow
    from leornian.bootstrap.material_discovery import scan_material_discovery_once
    from leornian.bootstrap.material_intake import MaterialIntakeWorkflow
    from leornian.bootstrap.material_repreparations import MaterialRepreparationWorkflow
    from leornian.bootstrap.material_sources import scan_material_sources_once
    from leornian.bootstrap.model_tests import ModelTestWorkflow
    from leornian.bootstrap.note_suggestions import NoteSuggestions
    from leornian.bootstrap.proactive_teaching import ProactiveTeachingWorkflow
    from leornian.bootstrap.teaching_continuations import TeachingContinuationWorkflow
    from leornian.bootstrap.tutor import TutorWorkflow
    from leornian.entrypoints.worker import (
        check_material_source,
        create_goal,
        discover_material,
        organize_handbook,
        prepare_material,
        prepare_material_update,
        review_material_change,
        search_material,
        suggest_note,
        teach,
        test_model_connection,
    )

    settings = Settings()
    storage = Database(settings.database_url)
    stopped = stopped if stopped is not None else threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    configure_logging("relay")

    def publish(event_id: UUID) -> None:
        create_goal.apply_async(args=[str(event_id)], retry=False, delivery_mode=2)

    def cycle():
        with storage.batch() as database:
            sent = relay_once(database, publish, settings.redispatch_seconds)
            if sent:
                logger.info("Published %s deterministic goal wakeups", sent)
            teaching = relay_runs_once(
                database,
                lambda run_id: teach.apply_async(
                    args=[str(run_id)],
                    retry=False,
                    delivery_mode=2,
                ),
                settings.redispatch_seconds,
            )
            if teaching:
                logger.info("Published %s teaching coordination wakeups", teaching)
            ModelTestWorkflow(database, settings).expire_unknowns()
            MaterialIntakeWorkflow(database, settings).expire_retained_inputs()
            for observation_id in scan_material_sources_once(database, settings):
                check_material_source.apply_async(
                    args=[str(observation_id)], retry=False, delivery_mode=2,
                )
            for discovery_id in scan_material_discovery_once(database):
                discover_material.apply_async(
                    args=[str(discovery_id)], retry=False, delivery_mode=2,
                )
            relay_materials_once(
                database,
                lambda job_id: prepare_material.apply_async(
                    args=[str(job_id)],
                    retry=False,
                    delivery_mode=2,
                ),
                settings.redispatch_seconds,
                settings=settings,
            )
            relay_model_tests_once(
                database,
                lambda test_id: test_model_connection.apply_async(
                    args=[str(test_id)],
                    retry=False,
                    delivery_mode=2,
                ),
                settings.redispatch_seconds,
            )
            NoteSuggestions(database, settings).relay(
                lambda request_id: suggest_note.apply_async(
                    args=[str(request_id)], retry=False, delivery_mode=2,
                ),
                settings.redispatch_seconds,
            )
            HandbookJobs(database, settings).relay(
                lambda job_id: organize_handbook.apply_async(
                    args=[str(job_id)], retry=False, delivery_mode=2,
                ),
                settings.redispatch_seconds,
            )
            relay_material_searches_once(
                database,
                lambda search_id: search_material.apply_async(
                    args=[str(search_id)], retry=False, delivery_mode=2,
                ),
                settings.redispatch_seconds,
            )
            relay_material_change_reviews_once(
                database,
                lambda review_id: review_material_change.apply_async(
                    args=[str(review_id)], retry=False, delivery_mode=2,
                ),
                settings.redispatch_seconds,
            )
            relay_material_updates_once(
                database,
                lambda preparation_id: prepare_material_update.apply_async(
                    args=[str(preparation_id)], retry=False, delivery_mode=2,
                ),
                settings.redispatch_seconds,
            )
            JourneyWorkflow(database).expire_executions()
            ExecutionEnvironmentWorkflow(database).expire()
            advanced = AutomaticSupply(database, settings).reconcile_once()
            TutorWorkflow(database, settings).reconcile_deliveries()
            MaterialRepreparationWorkflow(database, settings).reconcile_once()
            ProactiveTeachingWorkflow(database).scan_due_once()
            TeachingContinuationWorkflow(database, settings).reconcile_once()
            if advanced:
                logger.info("Advanced %s automatic item supply transitions", advanced)

    while not stopped.is_set():
        try:
            cycle()
        except Exception:
            logger.exception("Outbox delivery failed; rows remain eligible for another scan")
        stopped.wait(1)


if __name__ == "__main__":
    main()
