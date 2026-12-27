import os
import sys
import threading

from django.apps import AppConfig
from django.conf import settings

_SKIP_COMMANDS = {
    "makemigrations",
    "migrate",
    "collectstatic",
    "check",
    "test",
    "shell",
    "createsuperuser",
    "dbshell",
    "showmigrations",
    "dumpdata",
    "loaddata",
    "sync_vectors",
}


class ProductConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'product'

    def ready(self):
        import product.signals  # noqa: F401

        if not getattr(settings, "ENABLE_ENGINE_WARMUP", True):
            return super().ready()

        argv = set(sys.argv)
        is_celery = any("celery" in arg for arg in sys.argv)
        is_skipped_cmd = bool(argv & _SKIP_COMMANDS)
        is_reloader_parent = "runserver" in argv and os.environ.get("RUN_MAIN") != "true"

        if not (is_celery or is_skipped_cmd or is_reloader_parent):
            from product.tasks import setup_engine

            threading.Thread(
                target=setup_engine,
                daemon=True,
                name="engine-warmup",
            ).start()

        return super().ready()
