from celery import Celery
from celery.signals import worker_process_init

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
    },
    task_always_eager=s.celery_eager,
    task_eager_propagates=True,
    broker_connection_retry_on_startup=True,
)


@worker_process_init.connect
def _init(**_):
    setup_logging()
