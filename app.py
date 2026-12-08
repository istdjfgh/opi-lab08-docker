"""Точка входу: магазин настільних ігор «Кубик» (Flask + SQLite + REST API + клієнт на fetch).

Локальний запуск:      python app.py                 ->  http://127.0.0.1:5000/api-demo
У контейнері (prod):   gunicorn "app:create_app()"   (див. Dockerfile, gunicorn.conf.py)

Уся конфігурація береться зі змінних середовища (див. .env.example),
тому той самий образ працює і в development, і в production.
"""
import logging
import os
import sqlite3
from datetime import datetime

from flask import Flask, jsonify, render_template, request
from flask_cors import CORS

import models
from routes import api_bp, pages_bp

API_ERROR_MESSAGES = {
    404: 'Ресурс не знайдено',
    405: 'Метод не дозволений для цієї адреси',
    500: 'Внутрішня помилка сервера. Спробуйте пізніше.',
}

LOG_FORMAT = '%(asctime)s %(levelname)s [%(name)s] %(message)s'

log = logging.getLogger('kubyk')


def default_database_path(root):
    """DATABASE_PATH (основна назва) -> DATABASE (стара назва з лаб. 05–07) -> data/database.db."""
    return (os.environ.get('DATABASE_PATH')
            or os.environ.get('DATABASE')
            or os.path.join(root, 'data', 'database.db'))


def configure_logging():
    """Логи — у stdout: Docker збирає їх сам (docker compose logs), файли в контейнері не потрібні."""
    level = os.environ.get('LOG_LEVEL', 'INFO').upper()
    logging.basicConfig(level=level, format=LOG_FORMAT, force=True)
    log.setLevel(level)


def create_app(config=None):
    """Фабрика застосунку: у тестах можна передати власний шлях до БД."""
    app = Flask(__name__)
    app.config['DATABASE'] = default_database_path(app.root_path)
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key')
    if config:
        app.config.update(config)

    # Кирилиця в JSON без \uXXXX, порядок ключів як у коді
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    # CORS лише для /api/*: потрібен, якщо клієнт відкривають не з цього сервера
    # (наприклад, через Live Server на порту 5500). Сама /api-demo працює і без нього.
    CORS(app, resources={r'/api/*': {'origins': '*'}})

    # Директорія для БД може ще не існувати (новий volume або перший локальний запуск)
    os.makedirs(os.path.dirname(os.path.abspath(app.config['DATABASE'])), exist_ok=True)
    app.teardown_appcontext(models.close_db)
    with app.app_context():
        models.init_db()
    log.info('База даних: %s', app.config['DATABASE'])

    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp)
    register_health_check(app)
    register_error_handlers(app)

    @app.context_processor
    def inject_globals():
        return {'current_year': datetime.now().year}

    return app


def register_health_check(app):
    """GET /health — для HEALTHCHECK у Dockerfile і compose: перевіряє ще й доступність бази."""

    @app.get('/health')
    def health():
        try:
            models.get_db().execute('SELECT 1').fetchone()
        except sqlite3.Error as exc:
            log.error('Health check: база даних недоступна: %s', exc)
            return jsonify({'status': 'unhealthy', 'database': 'error', 'error': str(exc)}), 500
        return jsonify({'status': 'healthy', 'database': 'connected'}), 200


def register_error_handlers(app):
    """Для /api/... помилки віддаються JSON-ом, для сайту — HTML-сторінкою."""

    @app.errorhandler(404)
    @app.errorhandler(405)
    @app.errorhandler(500)
    def handle_error(err):
        code = getattr(err, 'code', 500) or 500
        if code == 500:
            log.error('Помилка 500 на %s %s: %s', request.method, request.path, err)
        if request.path.startswith('/api/'):
            return jsonify({'error': API_ERROR_MESSAGES.get(code, 'Помилка')}), code
        return render_template('error.html', code=code), code


if __name__ == '__main__':  # pragma: no cover — вбудований сервер лише для розробки
    configure_logging()
    # 0.0.0.0 — щоб сервер у контейнері приймав з'єднання ззовні (127.0.0.1 — лише зсередини)
    create_app().run(host=os.environ.get('HOST', '0.0.0.0'),
                     port=int(os.environ.get('PORT', '5000')),
                     debug=os.environ.get('FLASK_DEBUG') == '1')
