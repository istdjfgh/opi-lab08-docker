"""Налаштування gunicorn (production-сервер у контейнері). Значення можна змінити змінними середовища."""
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '5000')}"

# SQLite дозволяє лише одного записувача одночасно, тому небагато процесів і кілька потоків у кожному.
workers = int(os.environ.get('GUNICORN_WORKERS', '2'))
threads = int(os.environ.get('GUNICORN_THREADS', '4'))
timeout = int(os.environ.get('GUNICORN_TIMEOUT', '30'))

# Файли «серцебиття» воркерів — у пам'яті: файлова система контейнера доступна лише для читання
worker_tmp_dir = '/dev/shm'

# Логи у stdout/stderr — їх збирає Docker (docker compose logs web)
accesslog = '-'
errorlog = '-'
loglevel = os.environ.get('LOG_LEVEL', 'info').lower()
access_log_format = '%(h)s "%(r)s" %(s)s %(b)s %(M)sms "%(a)s"'
# справжня адреса клієнта приходить від Nginx у X-Forwarded-For
forwarded_allow_ips = '*'


def on_starting(server):  # pragma: no cover — викликається лише gunicorn
    from app import configure_logging
    configure_logging()
