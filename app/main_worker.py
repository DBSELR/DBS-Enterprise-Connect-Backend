"""Background worker entrypoint: `taskiq worker app.main_worker:broker`.

Tasks (outbox relay, push, email, file scan, reminders, retention) are registered
by their modules as they are implemented. No tasks are registered at this stage.
"""

from taskiq_redis import ListQueueBroker

from app.core.config import get_settings

broker = ListQueueBroker(url=str(get_settings().redis_url), queue_name="ec:tasks")
