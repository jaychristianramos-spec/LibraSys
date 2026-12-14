# LibraSys - Smart Library Management System

LibraSys is a web-based library management system that we built for the IT 120 (Integrative Programming and Technologies 2) final project at Caraga State University, 1st Semester 2026-2027.

Library staff can use it to manage books, members (students), borrowing, returns, overdue books, reports and staff accounts. The application is written in Django, stores its data in PostgreSQL, uses the **Repository Pattern**, and runs in two Docker containers managed by Docker Compose.

Repository: https://github.com/jaychristianramos-spec/LibraSys

---

## Contents

1. [Features](#features)
2. [Technologies](#technologies)
3. [Prerequisites](#prerequisites)
4. [Installation (step by step)](#installation-step-by-step)
5. [Environment variables (.env)](#environment-variables-env)
6. [Building the Docker image](#building-the-docker-image)
7. [Running with Docker Compose](#running-with-docker-compose)
8. [Database migrations](#database-migrations)
9. [Accessing the application](#accessing-the-application)
10. [Creating the administrator account](#creating-the-administrator-account)
11. [Sample data](#sample-data)
12. [Running the tests](#running-the-tests)
13. [Software design pattern: Repository Pattern](#software-design-pattern-repository-pattern)
14. [Docker architecture](#docker-architecture)
15. [Docker command reference](#docker-command-reference)
16. [Project structure](#project-structure)
17. [Troubleshooting](#troubleshooting)
18. [Group members](#group-members)

---

## Features

| Module | What it does |
|---|---|
| Dashboard | Live statistics from the database: total books, available books, borrowed books, registered members, overdue books, books returned today. Charts for monthly borrowing and returning, most borrowed books and book categories. Overdue alerts, recent transactions and quick actions. |
| Books Management | Add, view, edit and delete books (delete is blocked when a book has borrowing history). Search, filter by category and availability, sort. |
| Members / Students | Register, edit, search, activate or deactivate members. Each member has a profile with borrowing history. |
| Borrowing | Issue a book to an active member. The due date is set automatically (14 days). Prevents borrowing unavailable books, borrowing by inactive members and duplicate active loans. |
| Returns | Process returns with a confirmation dialog. A loan cannot be returned twice. Available copies go back up automatically. |
| Overdue Books | Lists every unreturned loan past its due date with the number of days overdue. Search and filter by severity. |
| Reports and Analytics | Inventory, members, borrowing history, returning history, overdue books, most borrowed books and monthly statistics. Date and category filters, charts, printable page and CSV export. |
| User Management | Administrators create staff accounts (Administrator or Librarian), edit roles, reset passwords and deactivate accounts. Librarians get "Access denied" (HTTP 403) on these pages. |
| Settings | Each user can update their profile and change their own password. Shows library settings and database connection status. |
| Global search and notifications | One search box finds books, members and transactions. The bell icon shows the number of overdue books. |
| System Status | Shows that the web container is connected to the PostgreSQL container. |

Business rules are enforced in two places: in the service layer (Python) and in the database itself (check constraints, a unique constraint and protected foreign keys), so they cannot be bypassed.

## Technologies

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, Bootstrap 5.3, JavaScript, Chart.js |
| Backend | Python 3.12, Django 5.2 |
| Database | PostgreSQL 16 (official `postgres:16-alpine` image) |
| Web server | Gunicorn (3 workers), WhiteNoise for static files |
| Containers | Docker, Docker Compose |
| Version control | Git, GitHub |

## Prerequisites

- **Docker Desktop** (Windows/macOS) or Docker Engine with the Compose plugin (Linux). On Windows, Docker Desktop must use the WSL 2 backend.
- **Git**
- A web browser
- An internet connection the first time (to download the Python and PostgreSQL images, and for the Bootstrap/Chart.js files loaded by the pages)

Check that both work:

```powershell
docker --version
docker compose version
```

You do **not** need to install Python or PostgreSQL on your computer. Both run inside containers.

## Installation (step by step)

The commands below are for Windows PowerShell (for example the VS Code terminal). On macOS/Linux use `cp` instead of `copy`.

```powershell
# 1. Download the source code
git clone https://github.com/jaychristianramos-spec/LibraSys.git
cd LibraSys

# 2. Create your own .env file from the template, then edit it (see the next section)
copy .env.example .env

# 3. Build the image and start both containers
docker compose up --build -d

# 4. Create the first administrator account
docker compose exec web python manage.py createsuperuser

# 5. (Optional) load sample books, members and borrowings
docker compose exec web python manage.py seed_demo
```

Then open http://localhost:8000 and sign in.

## Environment variables (.env)

All configuration and every secret comes from environment variables. The real `.env` file is listed in `.gitignore` and `.dockerignore`, so it is never committed to GitHub and never copied into the image. Only `.env.example` (with placeholder values) is in the repository.

| Variable | Used by | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | web | Django's secret key. Use a long random string. |
| `DJANGO_DEBUG` | web | `True` while developing, `False` in production. |
| `DJANGO_ALLOWED_HOSTS` | web | Host names Django will answer, e.g. `localhost,127.0.0.1`. |
| `POSTGRES_DB` | db and web | Database name (`librasys`). |
| `POSTGRES_USER` | db and web | Database user (`librasys_user`). |
| `POSTGRES_PASSWORD` | db and web | Database password. Choose your own. |
| `WEB_PORT` | compose | Host port mapped to the web container's port 8000 (default `8000`). |

`POSTGRES_HOST=db` and `POSTGRES_PORT=5432` are set in `compose.yaml`. `db` is the name of the database service, which Docker's internal DNS resolves on the Compose network.

A quick way to generate a secret key:

```powershell
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_urlsafe(50))"
```

## Building the Docker image

Docker Compose builds the image automatically (`docker compose up --build`). To build it on its own:

```powershell
docker build -t librasys .
docker images
```

The `Dockerfile` starts from `python:3.12-slim`, installs `requirements.txt` first (so Docker can cache that layer), copies the code, creates a non-root user `appuser`, exposes port 8000 and starts the app with this command:

```
python manage.py migrate --noinput && python manage.py collectstatic --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3
```

`exec` makes Gunicorn the main process (PID 1) of the container, so it receives Docker's stop signal and shuts down cleanly (exit code 0).

## Running with Docker Compose

```powershell
docker compose up --build -d     # build (if needed) and start db + web in the background
docker compose ps                # both services should be "running"; db should be "healthy"
docker compose logs              # see the output of both containers
```

`compose.yaml` defines two services:

- **db**: `postgres:16-alpine`, container `librasys_db`, named volume `librasys_pgdata` for the data, a health check with `pg_isready`, restart policy `unless-stopped`.
- **web**: built from the `Dockerfile`, container `librasys_web`, port mapping `8000:8000`, settings from `.env`, starts only after the database is healthy (`depends_on: condition: service_healthy`), restart policy `unless-stopped`.

Both services are on the same user-defined network `librasys_net`.

## Database migrations

Migrations run **automatically** every time the web container starts (`python manage.py migrate --noinput` in the Dockerfile `CMD`). To run them or check them by hand:

```powershell
docker compose exec web python manage.py migrate
docker compose exec web python manage.py showmigrations library
```

`[X] 0001_initial` means the LibraSys tables exist in PostgreSQL.

## Accessing the application

| Page | URL |
|---|---|
| LibraSys (dashboard after login) | http://localhost:8000 |
| Login | http://localhost:8000/login/ |
| System status (database connection) | http://localhost:8000/status/ |
| Django admin (read-only view of library data) | http://localhost:8000/admin/ |

If you changed `WEB_PORT` in `.env`, use that port instead of 8000.

## Creating the administrator account

```powershell
docker compose exec web python manage.py createsuperuser
```

Enter a username, an optional email and a password. This account is an **Administrator** in LibraSys. Inside the app, an administrator can create more accounts under **User Management** (role Administrator or Librarian). Passwords are hashed by Django's authentication system and are never stored in plain text.

## Sample data

```powershell
docker compose exec web python manage.py seed_demo
```

This creates 15 books, 10 members (one deactivated) and borrowing history spread over the last five months, including active, overdue and returned-today loans. Every record is created through the same services and repositories as the real application, so the sample data follows the same business rules. The command does nothing if the library already has books or members. All names and ISBNs are fictional.

## Running the tests

```powershell
docker compose exec web python manage.py test library --noinput
```

Expected result: `Ran 103 tests ... OK`. The tests run against a temporary PostgreSQL test database and cover:

| Test file | What it checks |
|---|---|
| `test_services.py` | Business rules: borrowing, returning, availability, inactive members, duplicate loans, deleting books |
| `test_repositories.py` | Database operations, atomic copy counts, database constraints |
| `test_views.py` | Login, pages, forms and messages for books, members, borrowing and returns |
| `test_dashboard_reports.py` | Dashboard numbers match the database, report filters, monthly charts, CSV export and formula protection, global search, notification count, sample data |
| `test_users.py` | Roles and 403 for librarians, creating users, password rules, cannot demote or deactivate yourself, last administrator rule, settings and password change |
| `test_architecture.py` | The Repository Pattern itself: `views.py` and `services.py` contain no ORM queries, views never import models or repositories, the required repository methods exist |

## Software design pattern: Repository Pattern

**Purpose.** The Repository Pattern separates *data access* (how records are read and written) from *business logic* (what is allowed) and from *presentation* (HTTP requests and HTML).

```
 Views (views.py)            HTTP only: read the request, call a service, render or redirect
        |
 Services (services.py)      Business rules + transaction.atomic()
        |
 Repositories (repositories.py)   The ONLY code that queries the database
        |
 Django Models / ORM (models.py)  Tables, constraints, relationships
        |
 PostgreSQL (librasys_db container)
```

| Repository | Main methods |
|---|---|
| `BookRepository` | `get_all_books`, `get_book_by_id`, `create_book`, `update_book`, `delete_book`, `search_books`, `decrement_available_copies`, `increment_available_copies` |
| `MemberRepository` | `get_all_members`, `get_member_by_id`, `create_member`, `update_member`, `search_members` |
| `BorrowRepository` | `get_all_borrowings`, `get_active_borrowings`, `create_borrowing`, `get_borrowing_by_id`, `update_borrowing_status`, `search_borrowings` |
| `ReportRepository` | Totals, counts, monthly statistics, most borrowed books, category distribution, filtered report queries |
| `UserRepository` | Staff accounts: list, create, update, set password, count active administrators |
| `DatabaseHealthRepository` | Database version and connection status for the System Status page |

**Example: borrowing a book.**

1. `borrow_create` in `views.py` validates the form and calls `BorrowingService.borrow_book(member_id, book_id, ...)`.
2. Inside `transaction.atomic()`, the service asks `MemberRepository` for the member (must exist and be active), asks `BookRepository` for the book, and asks `BorrowRepository` whether this member already has this book.
3. The service calls `BookRepository.decrement_available_copies()`, which subtracts one copy in a single atomic SQL `UPDATE ... WHERE available_copies > 0`. If no copy is left, the service raises `BookNotAvailableError`.
4. The service calls `BorrowRepository.create_borrowing()` with a due date 14 days later.
5. If any step fails, the whole transaction is rolled back, so copies and loans always stay consistent. The view shows the result as a message.

Services receive their repositories through the constructor (`BorrowingService(book_repository=..., ...)`), so a repository can be replaced, for example in tests.

**Benefits:** clear separation of responsibilities, database code in one place, business rules are easy to find and test, and changing a query does not touch views or templates.
**Limitations:** more files and classes than plain Django views, some methods are thin wrappers around the ORM, and developers must follow the rule (which is why `test_architecture.py` checks it automatically).

## Docker architecture

```
 Web browser
     |  http://localhost:8000
 Host port 8000  --(port mapping 8000:8000)-->  librasys_web container
                                                Django + Gunicorn, image "librasys"
                                                settings from .env
                                                     |
                                       Docker network librasys_net  (host name "db", port 5432)
                                                     |
                                                librasys_db container
                                                postgres:16-alpine, health check
                                                     |
                                       Named volume librasys_pgdata
                                       (/var/lib/postgresql/data, survives container removal)
```

Only the web container publishes a port to the host. The database is reachable only from inside the Compose network. Because the data lives in the named volume, `docker compose down` followed by `docker compose up -d` keeps every book, member and loan.

## Docker command reference

| Purpose | Command |
|---|---|
| Check Docker version | `docker --version` |
| Check Compose version | `docker compose version` |
| Build the image | `docker build -t librasys .` |
| List images | `docker images` |
| Build and start all services | `docker compose up --build -d` |
| List Compose services | `docker compose ps` |
| List running containers | `docker ps` |
| List all containers (also stopped) | `docker ps -a` |
| Logs of all services | `docker compose logs` |
| Logs of the web container | `docker logs librasys_web` |
| Inspect a container (ports, network, mounts) | `docker inspect librasys_web` |
| List volumes | `docker volume ls` |
| Inspect the data volume | `docker volume inspect librasys_librasys_pgdata` |
| Stop the services (containers are kept) | `docker compose stop` |
| Start them again | `docker compose start` |
| Stop / start one container | `docker stop librasys_web` / `docker start librasys_web` |
| Remove a stopped container | `docker rm librasys_web` |
| Stop and remove containers and network (data volume is kept) | `docker compose down` |
| Open a shell in the web container | `docker compose exec web sh` |
| Open the PostgreSQL console | `docker compose exec db psql -U librasys_user -d librasys` |

> **Careful:** `docker compose down -v` also deletes the `librasys_pgdata` volume, which means **all library data is lost**. Only use it if you really want to start from an empty database.

## Project structure

```
LibraSys/
├── config/                  Django project settings, root URLs, WSGI entry point
├── library/                 The LibraSys application
│   ├── models.py            Book, Member, Loan (+ database constraints)
│   ├── repositories.py      Repository Pattern: all database access
│   ├── services.py          Business rules and transactions
│   ├── views.py             Thin HTTP views (no database code)
│   ├── forms.py             Input validation
│   ├── exceptions.py        Business-rule errors shown to the user
│   ├── context_processors.py  Overdue count for the notification bell
│   ├── urls.py, admin.py
│   ├── management/commands/seed_demo.py   Sample data
│   ├── migrations/
│   └── tests/               103 automated tests
├── templates/               HTML pages (Bootstrap 5)
├── static/                  CSS and JavaScript (sidebar, charts)
├── Dockerfile               How the web image is built
├── compose.yaml             The db and web services, network and volume
├── .dockerignore            Files kept out of the image (.env, .git, ...)
├── .env.example             Template for the .env file (no real secrets)
├── .gitignore               Files kept out of Git (.env, __pycache__, ...)
├── requirements.txt         Python packages
├── manage.py
└── README.md
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `docker` is not recognized, or "cannot connect to the Docker daemon" | Start Docker Desktop and wait until it says it is running. |
| `KeyError: 'DJANGO_SECRET_KEY'` or `POSTGRES_...` in the web logs | The `.env` file is missing or incomplete. Run `copy .env.example .env` and fill in the values. |
| `port is already allocated` on 8000 | Another program uses port 8000. Set `WEB_PORT=8080` in `.env`, run `docker compose up -d`, and open http://localhost:8080. |
| Web container keeps restarting | Run `docker compose logs web` and read the last lines. Usually a wrong value in `.env`. |
| `password authentication failed for user` after changing `POSTGRES_PASSWORD` | PostgreSQL keeps the password it was created with in the volume. Put the old password back in `.env`. Only if the data is not needed: `docker compose down -v` then `docker compose up -d` (this deletes all data). |
| `Bad Request (400)` in the browser | Add the host name you use to `DJANGO_ALLOWED_HOSTS` in `.env`, then `docker compose up -d`. |
| Page looks unstyled or charts are missing | Bootstrap and Chart.js load from a CDN. Check your internet connection, then press Ctrl+F5. |
| Code changes do not show up | The code is copied into the image, so rebuild: `docker compose up --build -d`. |

## Group members

| Name | Role |
|---|---|
| [Member 1 name] | [Role] |
| [Member 2 name] | [Role] |
| [Member 3 name] | [Role] |
| [Member 4 name] | [Role] |

IT 120 - Integrative Programming and Technologies 2, College of Computing and Information Sciences, Caraga State University, 1st Semester 2026-2027.
