# LibraSys - Smart Library Management System

IT 120 Final Project: Dockerized Django + PostgreSQL application using the Repository Pattern.
(Part A: project skeleton and Docker setup. Features and full README come in later parts.)

## Prerequisites
- Docker Desktop (with WSL 2 on Windows), running
- Git

## Run with Docker
```powershell
copy .env.example .env      # then open .env and set your own secret key and DB password
docker compose up --build -d
docker compose ps
```
Open http://localhost:8000 - you should see the status page with "Connected" for PostgreSQL.

## Useful commands
```powershell
docker compose logs
docker logs librasys_web
docker inspect librasys_web
docker compose stop
docker compose start
docker compose down          # removes containers, KEEPS the database volume
docker compose down -v       # removes containers AND the database volume (deletes data)
```
