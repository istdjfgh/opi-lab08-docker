# Лабораторна робота 08. Контейнеризація проєкту

**Проєкт:** «Кубик» — магазин настільних ігор (Flask + SQLite + REST API + клієнт на `fetch()`) з лабораторних 05–07.
**Дисципліна:** Основи програмної інженерії

## 👥 Склад команди

Роботу виконано **одноосібно** — усі ролі виконав автор репозиторію:

| Роль | Що зроблено |
|------|-------------|
| DevOps | Dockerfile (multi-stage, slim, non-root), `compose.yaml` / `compose.dev.yaml`, Nginx, restart policies, логування |
| Backend | конфігурація через змінні середовища, `GET /health`, gunicorn, WAL-режим SQLite |
| Дані | volumes для бази і копій, сервіс резервного копіювання, відновлення з копії |
| Тестування | 121 автоматичний тест + перевірка контейнерів на чистій машині в GitHub Actions |
| Документація | цей README: запуск, архітектура, змінні середовища, troubleshooting, відповіді на запитання |

## 📦 Про застосунок

Каталог настільних ігор: список з пошуком, фільтром і сортуванням, додавання, редагування й видалення товарів, статистика каталогу.
Сторінка `/api-demo` працює через REST API (`/api/products`, `/api/stats`, …), дані зберігаються в SQLite.

## 🚀 Запуск у контейнерах (з нуля)

Потрібен лише Docker Desktop (або Docker Engine з плагіном Compose v2).

```bash
git clone https://github.com/istdjfgh/opi-lab08-docker.git
cd opi-lab08-docker
cp .env.example .env                     # Windows PowerShell: Copy-Item .env.example .env
docker compose up -d --build             # збірка образу і запуск усіх сервісів
docker compose ps                        # web і nginx мають статус (healthy)
```

Відкрийте **http://localhost/api-demo** (порт змінюється змінною `HTTP_PORT` у `.env`).

Тестові ігри (необов'язково): `docker compose exec web python seed_data.py`

| Дія | Команда |
|-----|---------|
| логи всіх сервісів | `docker compose logs -f` |
| логи застосунку | `docker compose logs -f web` |
| зупинити (дані зберігаються) | `docker compose down` |
| зупинити і **видалити базу** | `docker compose down -v` |
| оболонка в контейнері | `docker compose exec web sh` |
| стан health check | `docker inspect --format "{{json .State.Health}}" kubyk_web` |
| ресурси | `docker stats kubyk_web kubyk_nginx kubyk_backup` |

### Development-режим

```bash
docker compose -f compose.dev.yaml up --build      # http://localhost:5000
```

Код з комп'ютера підключено в контейнер (bind mount `.:/app`), Flask працює з `FLASK_DEBUG=1` і сам перезапускається при зміні файлів — перезбирати образ не потрібно.
База для розробки — в окремому volume `kubyk-dev_sqlite_data_dev`, production-дані не зачіпаються.

## 🏗️ Архітектура

```mermaid
flowchart LR
    U([Браузер]) -->|:80| N[nginx<br/>nginx:1.27-alpine]
    N -->|/static/* з диска| S[(./static<br/>bind mount :ro)]
    N -->|proxy_pass web:5000| W[web<br/>gunicorn + Flask<br/>kubyk-web]
    W -->|SQLite, WAL| D[(sqlite_data<br/>named volume<br/>/app/data/database.db)]
    B[backup<br/>той самий образ<br/>backup_db.py --loop] -->|sqlite3 backup API| D
    B --> K[(sqlite_backups<br/>named volume<br/>/backups)]
```

| Сервіс | Образ | Що робить | Порт | Restart | Health check |
|--------|-------|-----------|------|---------|--------------|
| `web` | `kubyk-web:latest` (наш) | gunicorn + Flask, REST API і сторінки | `5000` лише всередині мережі (`expose`) | `unless-stopped` | `GET /health` (перевіряє і базу) |
| `nginx` | `nginx:1.27-alpine` | reverse proxy, статика, gzip, кеш статики 7 днів | `${HTTP_PORT:-80}:80` | `unless-stopped` | `GET /nginx-health` |
| `backup` | `kubyk-web:latest` (той самий) | резервні копії бази за розкладом, ротація | — | `unless-stopped` | вимкнено (не HTTP-сервіс) |

Усі сервіси — в одній мережі `kubyk_default`, тож Nginx звертається до застосунку за іменем `web` (Docker DNS).
`nginx` і `backup` стартують лише після того, як `web` став **healthy** (`depends_on: condition: service_healthy`).

### Volumes

| Volume | Куди монтується | Що зберігає |
|--------|-----------------|-------------|
| `sqlite_data` | `web:/app/data`, `backup:/app/data` | базу `database.db` |
| `sqlite_backups` | `backup:/backups` | резервні копії `kubyk-РРРРММДД-ГГХХСС.sqlite` |
| `./nginx/nginx.conf` (bind, `:ro`) | `nginx:/etc/nginx/conf.d/default.conf` | конфігурацію Nginx |
| `./static` (bind, `:ro`) | `nginx:/app/static` | статичні файли для Nginx |

## 🐳 Образ

| Параметр | Значення |
|----------|----------|
| Базовий образ | `python:3.13-slim` (Debian без компіляторів і документації) |
| Збірка | **багатоетапна**: `builder` ставить залежності у `/opt/venv`, `runtime` копіює лише готове середовище |
| Розмір | **204 MB**; наївний одноетапний образ на `python:3.13` — **1.65 GB** (обидва зібрано в CI), тобто наш у 8 разів менший |
| Користувач | `app` (UID 10001), не root |
| Сервер | gunicorn 27 (2 процеси × 4 потоки), а не вбудований сервер Flask |
| Health check | `HEALTHCHECK` у Dockerfile: Python `urllib` → `GET /health` (у slim немає curl/wget) |

Шари образу (`docker image history`, з перевірки в CI):

```
CMD ["gunicorn" "--config" "gunicorn.conf.py…   0B
HEALTHCHECK {Test:[CMD python -c import urll…   0B
EXPOSE 5000/tcp                                 0B
USER app                                        0B
COPY . . # buildkit                             180kB     ← код: змінюється найчастіше, тому останній
WORKDIR /app                                    4.1kB
COPY /opt/venv /opt/venv # buildkit             21.7MB    ← залежності з етапу builder
RUN ... useradd --uid 10001 ...                 61.4kB
```

Код (180 kB) іде окремим останнім шаром, тому при зміні коду перезбирається лише він: шар із залежностями (21.7 MB) береться з кешу, поки не змінився `requirements.txt`.

## ⚙️ Змінні середовища

Шаблон — [`.env.example`](.env.example). Файл `.env` у Git і в образ не потрапляє (`.gitignore`, `.dockerignore`).
Якщо `.env` немає, compose усе одно запуститься (`required: false`) зі значеннями за замовчуванням.

| Змінна | За замовчуванням | Призначення |
|--------|------------------|-------------|
| `SECRET_KEY` | `dev-secret-key` | секретний ключ Flask; у production — випадковий (`python -c "import secrets; print(secrets.token_hex(32))"`) |
| `FLASK_DEBUG` | `0` | `1` — режим налагодження (лише `compose.dev.yaml`) |
| `LOG_LEVEL` | `INFO` | рівень логів застосунку, gunicorn і backup |
| `DATABASE_PATH` | `/app/data/database.db` | шлях до SQLite (задано в Dockerfile і compose) |
| `HTTP_PORT` | `80` | порт на комп'ютері, на якому Nginx віддає сайт |
| `GUNICORN_WORKERS` / `GUNICORN_THREADS` | `2` / `4` | кількість процесів і потоків gunicorn |
| `BACKUP_INTERVAL_HOURS` | `24` | як часто робити резервну копію |
| `BACKUP_KEEP` | `7` | скільки останніх копій зберігати |
| `BACKUP_DIR` | `/backups` | куди класти копії |

## 💾 Дані та резервні копії

* База лежить у named volume `sqlite_data` і **переживає** `docker compose down`, перезбирання образу і перезапуск — перевірено в CI (2 товари до `down`, 2 після `up`).
* Директорії `/app/data` і `/backups` в образі належать користувачу `app`. Новий named volume при першому монтуванні отримує вміст і **права** цієї директорії, тому застосунок, який працює не від root, може писати в базу без ручного `chmod`.
* SQLite працює в режимі **WAL**: читання не блокуються записом, а копію можна знімати під час роботи.
* Сервіс `backup` робить копію одразу після старту і далі кожні `BACKUP_INTERVAL_HOURS`, зберігає `BACKUP_KEEP` останніх. Копія — через `sqlite3` backup API, а не `cp`, тому файл узгоджений навіть під час запису.

```bash
docker compose exec backup python scripts/backup_db.py          # копія зараз
docker compose exec backup python scripts/backup_db.py --list   # перелік копій

# відновлення (застосунок на цей час зупиняємо):
docker compose stop web
docker compose run --rm --no-deps backup python scripts/backup_db.py --restore /backups/kubyk-20261208-105621.sqlite
docker compose start web

# копія на комп'ютер / з комп'ютера:
docker cp kubyk_backup:/backups/kubyk-20261208-105621.sqlite ./backup.sqlite
docker cp ./backup.sqlite kubyk_backup:/backups/kubyk-manual.sqlite
```

`--restore` перевіряє, що файл справді містить таблицю `products`, — випадково підкласти чужий файл не вийде.

## 📝 Логування

* Застосунок, gunicorn і backup пишуть логи в **stdout/stderr** — Docker збирає їх сам: `docker compose logs -f web`.
* Драйвер `json-file` з ротацією: не більше 3 файлів по 10 MB на контейнер (`x-logging` у `compose.yaml`), тож логи не заповнять диск.
* gunicorn веде access-лог із часом відповіді та справжньою адресою клієнта (Nginx передає її в `X-Forwarded-For`).
* Помилки 500 логуються з методом і адресою запиту; health check, який не дістав базу, теж пише `ERROR`.
* Перевірка в CI падає, якщо в логах `web` або `backup` є хоч один рядок `ERROR`.

## 🔒 Безпека та надійність

| Що | Як |
|----|----|
| non-root | процес працює від `app` (UID 10001) |
| файлова система лише для читання | `read_only: true` для `web` і `backup`; запис — лише у volumes і `tmpfs /tmp` |
| секрети | `.env` поза Git і образом; у CI `SECRET_KEY` генерується випадково |
| мінімальна поверхня | `web` не публікує порт назовні, тільки Nginx; `server_tokens off`; ліміт тіла запиту 1 MB |
| перезапуск | `restart: unless-stopped` — перевірено: процес у контейнері зупинено → Docker підняв його знову (`RestartCount=1`) |
| порядок старту | Nginx і backup чекають, поки `web` стане healthy |

## ✅ Перевірка на чистій машині (GitHub Actions)

Файл [`.github/workflows/tests.yml`](.github/workflows/tests.yml) на кожен push запускає:

1. **pytest** — 121 unit/integration тест (покриття 100 %) і 8 браузерних E2E тестів;
2. **docker** — [`scripts/docker_smoke.sh`](scripts/docker_smoke.sh) на чистій Ubuntu з Docker:
   `docker compose build` → `up --wait` (усі healthy) → `/health`, `/api-demo`, статика через Nginx, створення товарів →
   `down` + `up` (дані збереглися) → права у volume → резервна копія, видалення, відновлення з копії →
   падіння процесу і автоматичний перезапуск → логи без помилок → dev-конфігурація → `down -v`.

Фрагмент виводу перевірки:

```
REPOSITORY   TAG       SIZE
kubyk-web    naive     1.65GB      ← для порівняння: FROM python:3.13, один етап, без оптимізацій
kubyk-web    latest    204MB       ← наш образ: python:3.13-slim, multi-stage

NAME           IMAGE               SERVICE   STATUS                    PORTS
kubyk_backup   kubyk-web:latest    backup    Up 30 seconds             5000/tcp
kubyk_nginx    nginx:1.27-alpine   nginx     Up 30 seconds (healthy)   0.0.0.0:80->80/tcp
kubyk_web      kubyk-web:latest    web       Up 36 seconds (healthy)   5000/tcp

========== Health checks ==========
{"status":"healthy","database":"connected"}
ok
"healthy"

========== Застосунок через Nginx ==========
GET /api-demo -> 200
GET /static/css/style.css -> 200, 14608 байт
Товарів у базі: 2

========== Збереження даних: docker compose down && docker compose up ==========
DRIVER    VOLUME NAME
local     kubyk_sqlite_backups
local     kubyk_sqlite_data
Товарів після перезапуску: 2

========== Права доступу у volume ==========
uid=10001(app) gid=10001(app) groups=10001(app)
-rw-r--r-- 1 app  app  12288 Dec  8 10:55 database.db

========== Резервна копія і відновлення ==========
INFO [kubyk.backup] Створено копію /backups/kubyk-20261208-105621.sqlite (12288 байт), видалено старих: 0
DELETE /api/products/2 -> 204
Товарів після видалення: 1
INFO [kubyk.backup] Базу /app/data/database.db відновлено з /backups/kubyk-20261208-105621.sqlite
Товарів після відновлення з копії: 2

========== Restart policy: процес у контейнері впав -> Docker перезапускає ==========
RestartCount=1 Status=running

========== Логи ==========
kubyk_web  | 172.18.0.1 via 172.18.0.3 "GET /api/products HTTP/1.0" 200 410 9ms "curl/8.18.0"
kubyk_web  | [INFO] Control socket listening at /tmp/gunicorn.ctl
Помилок у логах немає

УСІ ПЕРЕВІРКИ ПРОЙДЕНО
```

## 🛠️ Troubleshooting

| Симптом | Причина | Що зробити |
|---------|---------|------------|
| `port is already allocated` | порт 80 зайнятий (IIS, інший вебсервер) | у `.env` поставити `HTTP_PORT=8080` і відкрити `http://localhost:8080` |
| `web` у статусі `unhealthy` | застосунок не відповідає на `/health` або недоступна база | `docker compose logs web`, `docker inspect --format "{{json .State.Health}}" kubyk_web` |
| `dependency failed to start: container kubyk_web is unhealthy` | `web` не став healthy, тому Nginx і backup не стартують | спочатку розібратися з `web` (рядок вище) |
| `502 Bad Gateway` | Nginx працює, а `web` перезапускається | `docker compose ps`, `docker compose logs web` |
| `ModuleNotFoundError` | бібліотеки немає в `requirements.txt` | додати її і `docker compose build` |
| `sqlite3.OperationalError: unable to open database file` | немає прав на директорію бази (наприклад, замість named volume змонтовано папку хоста) | використовувати named volume; `docker compose exec web ls -la /app/data` — власник має бути UID 10001 |
| `Read-only file system` | щось пише поза `/app/data`, `/backups`, `/tmp` | писати лише в ці шляхи (див. `read_only` у `compose.yaml`) |
| зміни коду не видно | production-образ містить копію коду | `docker compose up -d --build` або dev-режим `compose.dev.yaml` |
| дані зникли | запускали `docker compose down -v` (видаляє volumes) | відновити з копії (розділ «Дані та резервні копії») |
| `env file .env not found` (старі версії Compose) | немає `.env` | `cp .env.example .env` |
| `database is locked` | довгий запис з іншого процесу | з'єднання чекає до 5 с (`timeout=5`); не запускати кілька копій `web` з однією базою |

## 💡 Обґрунтування рішень

* **`python:3.13-slim` + multi-stage**: slim не містить компіляторів і документації, а етап `builder` залишає pip і тимчасові файли за межами фінального образу. Результат — 204 MB проти 1.65 GB у наївного одноетапного образу на повному `python:3.13`.
* **Порядок шарів**: спочатку `requirements.txt` і `pip install`, код — останнім. Зміна коду не перевстановлює залежності.
* **Named volume, а не bind mount для бази**: не залежить від файлової системи хоста (на Windows/macOS bind mount повільний і погано працює з блокуваннями SQLite), права задаються образом.
* **gunicorn, а не `app.run()`**: вбудований сервер Flask призначений лише для розробки. Процесів небагато, бо SQLite допускає лише одного записувача одночасно; потоки дають паралельність для читання.
* **Nginx перед gunicorn**: статика віддається без Python, gzip, кешування, ліміт розміру запиту, єдина точка входу.
* **Окремий сервіс backup з тим самим образом**: не потрібен ще один Dockerfile, а копії робляться тим самим кодом, що й працює з базою.
* **`/health` перевіряє базу**: контейнер вважається здоровим, лише коли застосунок справді може працювати з даними, а не просто запущений процес.
* **Read-only файлова система**: шкідливий або помилковий код не може змінити файли застосунку в контейнері. Перевірка в CI знайшла, що gunicorn 27 створює керуючий сокет у домашній директорії, — його перенесено в `/tmp` (`control_socket` у `gunicorn.conf.py`).

## 📁 Файли роботи

| Файл | Призначення |
|------|-------------|
| [`Dockerfile`](Dockerfile) | багатоетапна збірка, non-root, health check, gunicorn |
| [`.dockerignore`](.dockerignore) | що не потрапляє в контекст збірки (Git, тести, `.env`, база, кеші) |
| [`compose.yaml`](compose.yaml) | production: web + nginx + backup, volumes, restart, health checks, логи |
| [`compose.dev.yaml`](compose.dev.yaml) | development: bind mount коду, `FLASK_DEBUG=1`, порт 5000 |
| [`.env.example`](.env.example) | шаблон змінних середовища |
| [`nginx/nginx.conf`](nginx/nginx.conf) | reverse proxy, статика, gzip |
| [`gunicorn.conf.py`](gunicorn.conf.py) | налаштування WSGI-сервера |
| [`scripts/backup_db.py`](scripts/backup_db.py) | резервні копії: створення, ротація, відновлення |
| [`scripts/docker_smoke.sh`](scripts/docker_smoke.sh) | повна перевірка контейнерів (CI або локально: `bash scripts/docker_smoke.sh`) |
| [`app.py`](app.py) | конфігурація з env, `/health`, логування, `host=0.0.0.0` |

## 🧪 Тести

```bash
pip install -r requirements-dev.txt
pytest                    # 121 тест, покриття 100 %
pytest -m e2e             # 8 браузерних тестів (python -m playwright install chromium)
```

Нові тести цієї роботи: `tests/unit/test_app_factory.py` (шлях до бази, `SECRET_KEY`, `LOG_LEVEL` зі змінних середовища, створення директорії, WAL),
`tests/integration/test_health.py` (`/health` 200 і 500, логування помилок), `tests/unit/test_backup.py` (копія, ротація, відновлення, CLI).

## ✅ Висновки

1. Застосунок запускається однією командою `docker compose up` на будь-якій машині з Docker — це перевірено на чистій Ubuntu в GitHub Actions.
2. Багатоетапна збірка на slim-образі дала образ 204 MB (наївний одноетапний на `python:3.13` — 1.65 GB, тобто у 8 разів більший); правильний порядок шарів прискорює повторні збірки.
3. Дані SQLite зберігаються в named volume і переживають `down`/`up`; права на volume задаються образом, тому застосунок працює не від root.
4. Health checks, `depends_on: service_healthy` і `restart: unless-stopped` роблять запуск передбачуваним, а падіння — самовідновлюваним.
5. Production і development розділені: production — gunicorn за Nginx, read-only файлова система; development — bind mount і автоперезапуск.
6. Резервні копії робляться автоматично й узгоджено (backup API + WAL), відновлення перевірене.

## ❓ Відповіді на контрольні запитання

**1. Контейнери і віртуальні машини.**
Віртуальна машина емулює цілий комп'ютер із власним ядром ОС: сильна ізоляція, можна запустити іншу ОС, але гігабайти образів, хвилини на старт і великі витрати пам'яті. Контейнер — ізольований процес на спільному ядрі хоста (namespaces, cgroups): мегабайти, старт за секунди, щільне розміщення, однакове середовище всюди. Недоліки контейнера — слабша ізоляція (спільне ядро) і неможливість запустити ядро іншої ОС без VM (Docker Desktop на Windows використовує WSL 2).

**2. Директиви Dockerfile.**
`FROM` — базовий образ (і початок етапу); `RUN` — команда під час збірки, результат стає шаром (`pip install`, `useradd`); `COPY` — файли з контексту або з іншого етапу (`--from=builder`); `CMD` — команда за замовчуванням під час запуску, її легко замінити (`command:` у compose, `docker compose run backup python scripts/backup_db.py --list`); `ENTRYPOINT` — незмінна «програма» контейнера, до якої `CMD` додає аргументи. `CMD` — коли з одного образу запускають різні команди (як у нас: gunicorn, backup, dev-сервер); `ENTRYPOINT` — коли контейнер завжди є однією утилітою або потрібен скрипт ініціалізації перед основною командою.

**3. Багатоетапна збірка.**
Кілька `FROM` в одному Dockerfile: ранні етапи збирають (ставлять залежності, компілюють), а фінальний етап копіює з них лише результат (`COPY --from=builder /opt/venv /opt/venv`). Інструменти збірки, кеш pip і тимчасові файли залишаються в проміжних етапах і не потрапляють у фінальний образ.

**4. Named volumes і bind mounts.**
Named volume (`sqlite_data:/app/data`) керується Docker, не залежить від шляхів хоста, при створенні отримує вміст і права директорії з образу — найкращий вибір для бази в production. Bind mount (`./static:/app/static`, `.:/app`) — конкретна папка хоста: зручно для коду в розробці й конфігурацій, але залежить від хоста і прав, а на Windows/macOS повільніший; для SQLite в production небажаний.

**5. Навіщо SQLite у volume.**
Файлова система контейнера тимчасова: `docker compose down` видаляє контейнер разом із його шаром запису, тож база зникала б при кожному оновленні образу чи перестворенні контейнера. Volume живе окремо від контейнера (у нас перевірено: 2 товари до `down` і 2 після `up`).

**6. Health checks.**
Docker періодично перевіряє, що застосунок не просто запущений, а відповідає (`/health` ще й звертається до бази). Статус `healthy`/`unhealthy` видно в `docker compose ps`, від нього залежить порядок старту (`depends_on: service_healthy`), `docker compose up --wait` чекає готовності, а оркестратори перезапускають нездорові контейнери і не пускають на них трафік.

**7. Особливості SQLite у контейнерах.**
SQLite — файл, а не сервер: немає окремого контейнера БД і мережевого підключення, але база має лежати у volume. Одночасно пише лише один процес — тому мало gunicorn-воркерів, `timeout` на блокування і WAL-режим. Не можна масштабувати `web` на кілька контейнерів з однією базою (на різних хостах — взагалі неможливо). Блокування файлів погано працюють через мережеві файлові системи і bind mount на Windows/macOS. Резервну копію треба робити backup API, а не простим `cp` «на ходу». Клієнт-серверні БД (PostgreSQL) — окремий сервіс з мережевим доступом, багатьма записувачами і власними інструментами реплікації та бекапу.
