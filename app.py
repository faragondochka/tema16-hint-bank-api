"""REST API банка математических задач с подсказками."""

from __future__ import annotations

import os
import re
import unicodedata
from fractions import Fraction

from flask import Flask, jsonify, make_response, request
from werkzeug.exceptions import BadRequest, HTTPException

from tasks import TASKS, TASKS_BY_ID, TOPICS, TOPIC_TITLES

SERVICE_NAME = "tema16-hint-bank-api"
SERVICE_VERSION = "1.0.0"
GRADES = (5, 6, 7, 8, 9)
DIFFICULTIES = ("easy", "medium", "hard")
TOPIC_SLUGS = tuple(topic["slug"] for topic in TOPICS)
QUERY_FIELDS = {"grade", "topic", "difficulty", "search", "page", "limit"}

app = Flask(__name__, static_folder=None)
app.json.ensure_ascii = False
app.json.sort_keys = False


class ApiError(Exception):
    def __init__(self, status_code, code, message, details=None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


@app.errorhandler(ApiError)
def handle_api_error(error):
    body = {"code": error.code, "message": error.message}
    if error.details:
        body["details"] = error.details
    return jsonify({"error": body}), error.status_code


@app.errorhandler(404)
def handle_not_found(_error):
    return jsonify({"error": {"code": "ROUTE_NOT_FOUND", "message": "Маршрут не найден."}}), 404


@app.errorhandler(HTTPException)
def handle_http_error(error):
    if error.code == 405:
        return jsonify({"error": {"code": "METHOD_NOT_ALLOWED", "message": "Метод не поддерживается."}}), 405
    return jsonify({"error": {"code": "HTTP_ERROR", "message": error.description}}), error.code


@app.after_request
def add_cors_headers(response):
    origin = request.headers.get("Origin")
    response.headers["Access-Control-Allow-Origin"] = origin or "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Accept"
    response.headers["Access-Control-Max-Age"] = "86400"
    if origin:
        response.headers["Vary"] = "Origin"
    return response


@app.before_request
def handle_preflight():
    if request.method == "OPTIONS":
        return make_response("", 204)


def parse_numeric_answer(raw):
    """Возвращает точное рациональное значение строки или None."""
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    for dash in ("\u2212", "\u2012", "\u2013", "\u2014"):
        value = value.replace(dash, "-")
    value = value.replace(",", ".")

    mixed = re.fullmatch(r"([+-]?\d+)\s+(\d+)\s*/\s*(\d+)", value)
    if mixed:
        whole, numerator, denominator = map(int, mixed.groups())
        if denominator == 0:
            return None
        sign = -1 if whole < 0 else 1
        return Fraction(sign * (abs(whole) * denominator + numerator), denominator)

    value = re.sub(r"\s+", "", value)
    if value.endswith("%"):
        value = value[:-1]
    if not value:
        return None

    fraction = re.fullmatch(r"([+-]?\d+)/(\d+)", value)
    if fraction:
        numerator, denominator = map(int, fraction.groups())
        return None if denominator == 0 else Fraction(numerator, denominator)

    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)", value):
        return None
    negative = value.startswith("-")
    unsigned = value.lstrip("+-")
    integer, _, fractional = unsigned.partition(".")
    digits = int((integer or "0") + fractional)
    result = Fraction(digits, 10 ** len(fractional))
    return -result if negative else result


def answers_are_equivalent(raw, expected):
    actual = parse_numeric_answer(raw)
    target = parse_numeric_answer(expected)
    return actual is not None and target is not None and actual == target


def normalize_search(value):
    value = unicodedata.normalize("NFKC", value).lower().replace("ё", "е")
    return re.sub(r"\s+", " ", value).strip()


def task_summary(task):
    return {
        "id": task["id"],
        "title": task["title"],
        "grade": task["grade"],
        "topic": task["topic"],
        "topicTitle": TOPIC_TITLES[task["topic"]],
        "difficulty": task["difficulty"],
        "hintCount": len(task["hints"]),
    }


def parse_integer(raw, low, high, field):
    if not isinstance(raw, str) or not re.fullmatch(r"[+-]?\d+", raw.strip()):
        raise ApiError(400, "INVALID_QUERY", "Некорректные параметры запроса.", [{"path": field, "message": "Ожидается целое число."}])
    number = int(raw)
    if number < low or number > high:
        raise ApiError(400, "INVALID_QUERY", "Некорректные параметры запроса.", [{"path": field, "message": f"Допустимый диапазон: {low}..{high}."}])
    return number


def parse_list_query(arguments):
    unknown = sorted(set(arguments.keys()) - QUERY_FIELDS)
    repeated = sorted(key for key, values in arguments.lists() if len(values) > 1)
    if unknown or repeated:
        details = [{"path": key, "message": "Неизвестный параметр."} for key in unknown]
        details += [{"path": key, "message": "Параметр указан несколько раз."} for key in repeated]
        raise ApiError(400, "INVALID_QUERY", "Некорректные параметры запроса.", details)

    result = {}
    if "grade" in arguments:
        result["grade"] = parse_integer(arguments["grade"], 5, 9, "grade")
    if "topic" in arguments:
        if arguments["topic"] not in TOPIC_SLUGS:
            raise ApiError(400, "INVALID_QUERY", "Некорректные параметры запроса.", [{"path": "topic", "message": "Неизвестная тема."}])
        result["topic"] = arguments["topic"]
    if "difficulty" in arguments:
        if arguments["difficulty"] not in DIFFICULTIES:
            raise ApiError(400, "INVALID_QUERY", "Некорректные параметры запроса.", [{"path": "difficulty", "message": "Недопустимая сложность."}])
        result["difficulty"] = arguments["difficulty"]
    if "search" in arguments:
        search = arguments["search"].strip()
        if len(search) > 100:
            raise ApiError(400, "INVALID_QUERY", "Некорректные параметры запроса.", [{"path": "search", "message": "Строка длиннее 100 символов."}])
        if search:
            result["search"] = search
    result["page"] = parse_integer(arguments["page"], 1, 10**9, "page") if "page" in arguments else 1
    result["limit"] = parse_integer(arguments["limit"], 1, 50, "limit") if "limit" in arguments else 12
    return result


def find_task(task_id):
    if not isinstance(task_id, str) or not task_id.strip() or len(task_id.strip()) > 50:
        raise ApiError(400, "INVALID_PATH_PARAMS", "Некорректные данные запроса.")
    task = TASKS_BY_ID.get(task_id.strip())
    if task is None:
        raise ApiError(404, "TASK_NOT_FOUND", "Задача с указанным идентификатором не найдена.")
    return task


@app.get("/api/v1/health")
def health():
    return jsonify({"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION, "taskCount": len(TASKS)})


@app.get("/api/v1/meta")
def meta():
    return jsonify({
        "taskCount": len(TASKS),
        "grades": [{"grade": grade, "count": sum(task["grade"] == grade for task in TASKS)} for grade in GRADES],
        "topics": [{"slug": topic["slug"], "title": topic["title"], "count": sum(task["topic"] == topic["slug"] for task in TASKS)} for topic in TOPICS if any(task["topic"] == topic["slug"] for task in TASKS)],
        "difficulties": [{"value": value, "count": sum(task["difficulty"] == value for task in TASKS)} for value in DIFFICULTIES],
    })


@app.get("/api/v1/tasks")
def list_tasks():
    query = parse_list_query(request.args)
    matched = []
    needle = normalize_search(query.get("search", "")) if query.get("search") else ""
    for task in TASKS:
        if "grade" in query and task["grade"] != query["grade"]:
            continue
        if "topic" in query and task["topic"] != query["topic"]:
            continue
        if "difficulty" in query and task["difficulty"] != query["difficulty"]:
            continue
        if needle:
            haystack = normalize_search(" ".join([task["id"], task["title"], task["prompt"], TOPIC_TITLES[task["topic"]]]))
            if needle not in haystack:
                continue
        matched.append(task)
    page, limit = query["page"], query["limit"]
    start = (page - 1) * limit
    return jsonify({"items": [task_summary(task) for task in matched[start:start + limit]], "page": page, "limit": limit, "total": len(matched), "totalPages": (len(matched) + limit - 1) // limit})


@app.get("/api/v1/tasks/<task_id>")
def get_task(task_id):
    task = find_task(task_id)
    return jsonify({**task_summary(task), "prompt": task["prompt"], "answerHint": task["answerHint"]})


@app.get("/api/v1/tasks/<task_id>/hints/<step>")
def get_hint(task_id, step):
    task = find_task(task_id)
    if not re.fullmatch(r"\d+", step) or int(step) < 1:
        raise ApiError(400, "INVALID_PATH_PARAMS", "Некорректные данные запроса.")
    index = int(step) - 1
    if index >= len(task["hints"]):
        raise ApiError(404, "HINT_NOT_FOUND", f"У задачи {task['id']} нет подсказки с номером {step}.")
    return jsonify({"taskId": task["id"], "step": int(step), "totalSteps": len(task["hints"]), "hint": task["hints"][index]})


@app.post("/api/v1/tasks/<task_id>/attempts")
def check_attempt(task_id):
    task = find_task(task_id)
    if request.mimetype != "application/json":
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Ожидается Content-Type: application/json.")
    try:
        payload = request.get_json(silent=False)
    except BadRequest:
        raise ApiError(400, "BAD_REQUEST", "Некорректный JSON или параметры запроса.")
    if not isinstance(payload, dict) or set(payload.keys()) != {"answer"} or not isinstance(payload["answer"], str):
        raise ApiError(400, "INVALID_BODY", "Некорректные данные запроса.", [{"path": "answer", "message": "Ожидается строка."}])
    answer = payload["answer"].strip()
    if not answer or len(answer) > 120:
        raise ApiError(400, "INVALID_BODY", "Некорректные данные запроса.", [{"path": "answer", "message": "Длина строки должна быть от 1 до 120 символов."}])

    body = None
    if parse_numeric_answer(answer) is None:
        body = {"correct": False, "formatValid": False, "feedback": "Не удалось распознать число. Введите целое число, десятичную дробь (например, 4,75) или обыкновенную дробь (например, 3/4)."}
    elif answers_are_equivalent(answer, task["answer"]):
        body = {"correct": True, "formatValid": True, "feedback": "Верно! Ответ совпадает с эталонным значением.", "answer": task["answer"], "explanation": task["explanation"]}
    else:
        body = {"correct": False, "formatValid": True, "feedback": "Пока неверно. Проверьте вычисления или откройте следующую подсказку."}
    response = jsonify(body)
    response.headers["Cache-Control"] = "no-store"
    return response


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "3000")))
