# LibraSys - Smart Library Management System

IT 120 Final Project: a Dockerized Django + PostgreSQL web application that uses the **Repository Pattern**.
(Work in progress: Part C adds the dashboard, reports and user management. The full README comes last.)

## Architecture (Repository Pattern)

```
Views (views.py)  ->  Services (services.py)  ->  Repositories (repositories.py)  ->  Models/ORM  ->  PostgreSQL
 HTTP only             business rules              all database queries
```

- `library/repositories.py` - `BookRepository`, `MemberRepository`, `BorrowRepository` (the only code that queries the database)
- `library/services.py` - `BookService`, `MemberService`, `BorrowingService` (rules + `transaction.atomic()`)
- `library/views.py` - thin views that call services and never touch the ORM
- `library/tests/test_architecture.py` - automatically checks that views and services contain no ORM queries

## Prerequisites
Docker Desktop (running) and Git.

## Run
```powershell
copy .env.example .env        # then edit .env: set your own DJANGO_SECRET_KEY and POSTGRES_PASSWORD
docker compose up --build -d
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_demo      # optional sample data
```
Open http://localhost:8000 and sign in with the superuser you created.

## Tests
```powershell
docker compose exec web python manage.py test library --noinput
```

## Docker commands
```powershell
docker compose ps
docker compose logs
docker logs librasys_web
docker inspect librasys_web
docker compose stop
docker compose start
docker compose down          # removes containers, KEEPS the database volume
docker compose down -v       # removes containers AND the database volume (deletes all data)
```
