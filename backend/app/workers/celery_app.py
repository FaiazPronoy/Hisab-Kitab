from celery import Celery
from celery.signals import task_postrun, task_prerun, worker_process_init

from app.core.config import get_settings
from app.core.logging import setup_logging

s = get_settings()
celery = Celery("docintel", broker=s.redis_url, backend=None, include=["app.workers.tasks"])
celery_app = celery
celery.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_time_limit=300,
    task_soft_time_limit=240,
    worker_prefetch_multiplier=1,
    worker_max_memory_per_child=750000,
    broker_transport_options={"visibility_timeout": 7200},
    task_default_queue="ingest",
    task_routes={
        "app.workers.tasks.ingest": {"queue": "ingest"},
        "app.workers.tasks.pages": {"queue": "ocr"},
        "app.workers.tasks.pages_heavy": {"queue": "ocr_heavy"},
        "app.workers.tasks.finalize": {"queue": "extract"},
        "app.workers.tasks.index": {"queue": "index"},
        "app.workers.tasks.sweep": {"queue": "ingest"},
        "app.workers.tasks.inbox": {"queue": "ingest"},
        "app.workers.tasks.remind": {"queue": "ingest"},
    },
    beat_schedule={
        "sweep-stuck-documents": {
            "task": "app.workers.tasks.sweep",
            "schedule": 300.0,
        },
        "read-the-inbox": {
            "task": "app.workers.tasks.inbox",
            "schedule": 60.0,
        },
        "remind-waiting-approvals": {
            "task": "app.workers.tasks.remind",
            "schedule": 3600.0,
        },
        # the public demo only: the task does nothing unless DEMO_MODE is on
        "reset-the-public-demo": {
            "task": "app.workers.tasks.demo_reset",
            "schedule": float(s.demo_reset_hours * 3600),
        },
    },
    task_always_eager=s.celery_eager,
    task_eager_propagates=True,
    broker_connection_retry_on_startup=True,
)


@worker_process_init.connect
def _init(**_):
    setup_logging()


@task_prerun.connect
def _job_start(task_id=None, **_):
    """Every log line a task writes carries its job id."""
    from app.core.logging import job_id
    job_id.set(task_id)


@task_postrun.connect
def _job_end(**_):
    from app.core.logging import job_id
    job_id.set(None)
