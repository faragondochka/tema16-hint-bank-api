"""Автоматические тесты банка задач."""

import unittest

from app import SERVICE_NAME, SERVICE_VERSION, answers_are_equivalent, app, parse_numeric_answer
from tasks import TASKS, TOPICS, TOPIC_TITLES


class AnswerTests(unittest.TestCase):
    def test_valid_formats(self):
        cases = {
            "42": 42,
            "+007": 7,
            "4,75": 19 / 4,
            "-0.5": -0.5,
            "−2,5": -2.5,
            "-1/2": -0.5,
            "6/8": 0.75,
            "1 / 2": 0.5,
            "1 1/2": 1.5,
            "-2 1/4": -2.25,
            ".5": 0.5,
            "48%": 48,
            "−0": 0,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                value = parse_numeric_answer(raw)
                self.assertIsNotNone(value)
                self.assertEqual(float(value), expected)

    def test_invalid_formats(self):
        for raw in ["", "   ", "abc", "1/0", "1 1/0", "1/2/3", "2x", "1,2.3", "--2", "5/", "/5", "1e3", "∞"]:
            with self.subTest(raw=raw):
                self.assertIsNone(parse_numeric_answer(raw))

    def test_equivalent_forms(self):
        for actual, expected in [("4.75", "19/4"), ("0,75", "3/4"), ("0,5", "1/2"), ("2", "2/1"), ("48%", "48"), ("-1/2", "-0,5"), ("−2 1/2", "-5/2")]:
            with self.subTest(actual=actual, expected=expected):
                self.assertTrue(answers_are_equivalent(actual, expected))

    def test_different_values(self):
        for actual, expected in [("4", "5"), ("0.3", "1/3"), ("-3", "3"), ("3/4", "4/3"), ("abc", "4"), ("4", "abc")]:
            with self.subTest(actual=actual, expected=expected):
                self.assertFalse(answers_are_equivalent(actual, expected))


class DataTests(unittest.TestCase):
    def test_task_count(self):
        self.assertEqual(len(TASKS), 45)
        for grade in (5, 6, 7, 8, 9):
            self.assertEqual(sum(task["grade"] == grade for task in TASKS), 9)

    def test_unique_ids_and_format(self):
        ids = [task["id"] for task in TASKS]
        self.assertEqual(len(ids), len(set(ids)))
        for task in TASKS:
            self.assertRegex(task["id"], rf"^g{task['grade']}-0[1-9]$")

    def test_topics(self):
        known = {topic["slug"] for topic in TOPICS}
        for task in TASKS:
            self.assertIn(task["topic"], known)
            self.assertTrue(TOPIC_TITLES[task["topic"]])
        for topic in TOPICS:
            self.assertTrue(any(task["topic"] == topic["slug"] for task in TASKS))

    def test_difficulty_balance(self):
        counts = {value: sum(task["difficulty"] == value for task in TASKS) for value in ("easy", "medium", "hard")}
        self.assertEqual(counts, {"easy": 12, "medium": 24, "hard": 9})

    def test_every_task_is_complete(self):
        for task in TASKS:
            with self.subTest(task=task["id"]):
                self.assertGreater(len(task["title"].strip()), 3)
                self.assertGreater(len(task["prompt"].strip()), 10)
                self.assertGreater(len(task["answerHint"].strip()), 3)
                self.assertGreater(len(task["explanation"].strip()), 15)
                self.assertEqual(len(task["hints"]), 3)
                self.assertEqual(len(set(task["hints"])), 3)
                self.assertTrue(all(len(hint.strip()) > 10 for hint in task["hints"]))
                self.assertIsNotNone(parse_numeric_answer(task["answer"]))


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()

    def get(self, path, **kwargs):
        return self.client.get(path, **kwargs)

    def post(self, path, payload):
        return self.client.post(path, json=payload)

    def test_health(self):
        response = self.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION, "taskCount": 45})

    def test_meta(self):
        data = self.get("/api/v1/meta").get_json()
        self.assertEqual(data["taskCount"], 45)
        self.assertEqual([item["count"] for item in data["grades"]], [9, 9, 9, 9, 9])
        self.assertEqual(len(data["topics"]), 10)
        self.assertEqual(sum(item["count"] for item in data["topics"]), 45)
        self.assertEqual([item["value"] for item in data["difficulties"]], ["easy", "medium", "hard"])

    def test_cors_and_preflight(self):
        origin = "https://faragondochka.github.io"
        response = self.get("/api/v1/health", headers={"Origin": origin})
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], origin)
        preflight = self.client.options("/api/v1/tasks/g5-01/attempts", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
        self.assertEqual(preflight.status_code, 204)
        self.assertEqual(preflight.headers["Access-Control-Allow-Origin"], origin)
        self.assertIn("POST", preflight.headers["Access-Control-Allow-Methods"])

    def test_unknown_route(self):
        response = self.get("/api/v1/unknown")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.get_json()["error"]["code"], "ROUTE_NOT_FOUND")

    def test_default_list_is_safe(self):
        data = self.get("/api/v1/tasks").get_json()
        self.assertEqual((data["page"], data["limit"], data["total"], data["totalPages"]), (1, 12, 45, 4))
        self.assertEqual(len(data["items"]), 12)
        self.assertEqual(data["items"][0]["id"], "g5-01")
        for item in data["items"]:
            self.assertEqual(set(item), {"id", "title", "grade", "topic", "topicTitle", "difficulty", "hintCount"})

    def test_grade_filter(self):
        for grade in (5, 6, 7, 8, 9):
            with self.subTest(grade=grade):
                data = self.get(f"/api/v1/tasks?grade={grade}&limit=50").get_json()
                self.assertEqual(data["total"], 9)
                self.assertTrue(all(item["grade"] == grade for item in data["items"]))

    def test_topic_and_difficulty_filter(self):
        self.assertEqual(self.get("/api/v1/tasks?topic=equations&limit=50").get_json()["total"], 8)
        data = self.get("/api/v1/tasks?topic=geometry&difficulty=hard&limit=50").get_json()
        self.assertEqual([item["id"] for item in data["items"]], ["g7-06", "g8-07", "g9-06"])

    def test_search_normalization(self):
        cases = {"  НАИМЕНЬШЕЕ   ОБЩЕЕ  ": "g6-02", "трём": "g8-08", "трем": "g8-08", "g9-06": "g9-06"}
        for query, expected in cases.items():
            with self.subTest(query=query):
                data = self.get("/api/v1/tasks", query_string={"search": query}).get_json()
                self.assertIn(expected, [item["id"] for item in data["items"]])
        self.assertEqual(self.get("/api/v1/tasks", query_string={"search": "   "}).get_json()["total"], 45)
        missing = self.get("/api/v1/tasks", query_string={"search": "нет такой задачи"}).get_json()
        self.assertEqual((missing["items"], missing["total"], missing["totalPages"]), ([], 0, 0))

    def test_pagination(self):
        pages = [self.get(f"/api/v1/tasks?grade=8&page={page}&limit=4").get_json() for page in (1, 2, 3)]
        ids = [item["id"] for data in pages for item in data["items"]]
        self.assertEqual(len(ids), 9)
        self.assertEqual(len(set(ids)), 9)
        self.assertEqual((pages[1]["page"], pages[1]["limit"], pages[1]["total"], pages[1]["totalPages"]), (2, 4, 9, 3))
        self.assertEqual(self.get("/api/v1/tasks?page=99&limit=10").get_json()["items"], [])

    def test_invalid_query(self):
        for query in ["grade=4", "grade=10", "grade=abc", "grade=5&grade=6", "limit=0", "limit=51", "page=0", "page=1.5", "topic=unknown", "difficulty=impossible", "unknown=1", "search=" + "а" * 101]:
            with self.subTest(query=query):
                response = self.get("/api/v1/tasks?" + query)
                self.assertEqual(response.status_code, 400)
                body = response.get_json()["error"]
                self.assertEqual(body["code"], "INVALID_QUERY")
                self.assertTrue(body["details"])

    def test_task_detail_does_not_leak(self):
        response = self.get("/api/v1/tasks/g8-09")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual((body["id"], body["grade"], body["topic"], body["hintCount"]), ("g8-09", 8, "equations", 3))
        self.assertIn("2x + y = 11", body["prompt"])
        for hidden in ("answer", "explanation", "hints"):
            self.assertNotIn(hidden, body)

    def test_hints_one_by_one(self):
        task = next(item for item in TASKS if item["id"] == "g9-04")
        for step, expected in enumerate(task["hints"], 1):
            with self.subTest(step=step):
                response = self.get(f"/api/v1/tasks/g9-04/hints/{step}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_json(), {"taskId": "g9-04", "step": step, "totalSteps": 3, "hint": expected})

    def test_not_found_resources(self):
        for path, code in [("/api/v1/tasks/missing", "TASK_NOT_FOUND"), ("/api/v1/tasks/missing/hints/1", "TASK_NOT_FOUND"), ("/api/v1/tasks/g5-01/hints/4", "HINT_NOT_FOUND"), ("/api/v1/tasks/g5-01/hints/999", "HINT_NOT_FOUND")]:
            with self.subTest(path=path):
                response = self.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.get_json()["error"]["code"], code)

    def test_invalid_hint_step(self):
        for step in ("0", "-1", "abc", "1.5"):
            with self.subTest(step=step):
                response = self.get(f"/api/v1/tasks/g5-01/hints/{step}")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.get_json()["error"]["code"], "INVALID_PATH_PARAMS")

    def test_all_canonical_answers(self):
        for task in TASKS:
            with self.subTest(task=task["id"]):
                response = self.post(f"/api/v1/tasks/{task['id']}/attempts", {"answer": task["answer"]})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(response.get_json(), {"correct": True, "formatValid": True, "feedback": "Верно! Ответ совпадает с эталонным значением.", "answer": task["answer"], "explanation": task["explanation"]})

    def test_equivalent_answers_via_api(self):
        for task_id, answer in [("g5-09", "19/4"), ("g5-09", "+4,750"), ("g6-04", " 2 / 1 "), ("g7-04", "−11"), ("g8-04", "-0.5"), ("g7-08", "0,3"), ("g6-01", "42%"), ("g9-01", "9.0")]:
            with self.subTest(task=task_id, answer=answer):
                self.assertTrue(self.post(f"/api/v1/tasks/{task_id}/attempts", {"answer": answer}).get_json()["correct"])

    def test_wrong_answer_does_not_reveal_solution(self):
        body = self.post("/api/v1/tasks/g5-01/attempts", {"answer": "207"}).get_json()
        self.assertEqual(body, {"correct": False, "formatValid": True, "feedback": "Пока неверно. Проверьте вычисления или откройте следующую подсказку."})

    def test_invalid_format_via_api(self):
        for answer in ("abc", "1/0", "1,2.3", "1e3"):
            with self.subTest(answer=answer):
                body = self.post("/api/v1/tasks/g5-01/attempts", {"answer": answer}).get_json()
                self.assertFalse(body["correct"])
                self.assertFalse(body["formatValid"])
                self.assertIn("Не удалось распознать число", body["feedback"])
                self.assertNotIn("answer", body)
                self.assertNotIn("explanation", body)

    def test_attempt_errors(self):
        self.assertEqual(self.post("/api/v1/tasks/missing/attempts", {"answer": "4"}).status_code, 404)
        for payload in [{}, {"answer": ""}, {"answer": "   "}, {"answer": "1" * 121}, {"answer": 4}, {"answer": "4", "extra": True}]:
            with self.subTest(payload=payload):
                response = self.post("/api/v1/tasks/g5-01/attempts", payload)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.get_json()["error"]["code"], "INVALID_BODY")

    def test_malformed_json_and_media_type(self):
        bad = self.client.post("/api/v1/tasks/g5-01/attempts", data='{"answer":', content_type="application/json")
        self.assertEqual((bad.status_code, bad.get_json()["error"]["code"]), (400, "BAD_REQUEST"))
        wrong = self.client.post("/api/v1/tasks/g5-01/attempts", data="answer=208", content_type="application/x-www-form-urlencoded")
        self.assertEqual((wrong.status_code, wrong.get_json()["error"]["code"]), (415, "UNSUPPORTED_MEDIA_TYPE"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
