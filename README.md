# Банк задач с подсказками — API

Курсовая работа по теме 16.
Разработка серверного приложения с CI/CD.

Сервер на Python и Flask хранит 45 задач по математике для 5–9 классов,
по три подсказки к каждой задаче, проверяет ответы и публикует документацию API.

## Запуск сервера

### 1. Скачивание Docker-образа

```bash
docker pull ghcr.io/faragondochka/tema16-hint-bank-api:latest
```

### 2. Запуск контейнера

```bash
docker run -d --name tema16-hint-bank -p 127.0.0.1:3000:3000 ghcr.io/faragondochka/tema16-hint-bank-api:latest
```

### 3. Проверка

Откройте http://localhost:3000/api/v1/health или выполните:

```bash
curl http://localhost:3000/api/v1/health
```

Ответ:

```json
{"status":"ok","service":"tema16-hint-bank-api","version":"1.0.0","taskCount":45}
```

## Документация API

https://faragondochka.github.io/tema16-hint-bank-api/

Спецификация: [docs/openapi.json](docs/openapi.json)

## Отчёт

[REPORT.md](REPORT.md)

## Локальный запуск

```bash
pip install -r requirements.txt
python app.py
```

Сервер будет доступен по адресу: http://localhost:3000

## Проверка

```bash
python -m unittest -v
```

## GitHub Actions

Один workflow `ci.yml`. При Pull Request выполняются тесты. При push в `main`
после тестов публикуются Docker-образ в ghcr.io и документация на GitHub Pages.
