"""Regression tests for bugs found in review (each was reproduced before the fix)."""
import asyncio
import json

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import settings
from app.db import engine
from app.main import app
from app.models import AnalysisJob, Course, Instructor, Message, Student, Verdict
from app.services import analysis, llm, rate_limit
from app.services.rules import Stats, classify, wilson_lower


def instructor(client, email):
    token = client.post("/api/v1/auth/register", json={"email": email, "password": "password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_deleted_topic_data_does_not_leak_into_a_new_topic():
    with TestClient(app) as client:
        headers = instructor(client, "regress-topic@example.com")
        course = client.post("/api/v1/courses", json={"name": "Topics"}, headers=headers).json()
        client.post("/api/v1/student/join", json={"code": course["join_code"], "consent": True})
        old = client.post(f"/api/v1/courses/{course['id']}/topics", headers=headers,
                          json={"name": "Old", "module_label": "M", "description": "Old."}).json()
        with Session(engine) as s:
            student = s.exec(select(Student).where(Student.course_id == course["id"])).first()
            s.add(Message(course_id=course["id"], student_id=student.id, text="q", concept_id=old["id"],
                          intent="information", intent_conf=0.9, phrase="OLD PHRASE"))
            s.add(Verdict(course_id=course["id"], concept_id=old["id"], verdict="addressed"))
            s.commit()
        assert client.delete(f"/api/v1/courses/{course['id']}/topics/{old['id']}", headers=headers).status_code == 200
        new = client.post(f"/api/v1/courses/{course['id']}/topics", headers=headers,
                          json={"name": "New", "module_label": "M", "description": "New."}).json()
        detail = client.get(f"/api/v1/courses/{course['id']}/topics/{new['id']}/insights", headers=headers).json()
        assert detail["status"] is None
        assert detail["not_counted_evidence"] == []


def test_gap_message_is_not_analysed_or_given_a_topic(monkeypatch):
    async def fake_chat(messages, json_mode=False, temperature=0.2):
        if json_mode:
            return json.dumps({"intent": "confusion", "confidence": 0.9, "misconception": False, "evidence_phrase": ""})
        return "Answer [1]"

    monkeypatch.setattr(llm, "chat", fake_chat)
    monkeypatch.setattr("app.routers.student.rag.retrieve", lambda *args: [
        {"text": "passage", "meta": {"material": "n.txt", "section": "s", "topic_key": ""}, "sim": 0.9}])
    rate_limit._events.clear()
    with TestClient(app) as client:
        headers = instructor(client, "regress-gap@example.com")
        course = client.post("/api/v1/courses", json={"name": "Gap"}, headers=headers).json()
        client.post(f"/api/v1/courses/{course['id']}/topics", headers=headers,
                    json={"name": "Topic", "module_label": "M", "description": "Something."})
        token = client.post("/api/v1/student/join", json={"code": course["join_code"], "consent": True}).json()["access_token"]
        message_id = client.post("/api/v1/student/chat", headers={"Authorization": f"Bearer {token}"},
                                 json={"text": "I do not get the weather"}).json()["message_id"]
        with Session(engine) as s:
            message = s.get(Message, message_id)
            assert message.intent == "gap" and message.concept_id is None
            assert not s.exec(select(AnalysisJob).where(AnalysisJob.message_id == message_id)).first()


def test_running_analysis_is_not_started_twice(monkeypatch):
    with TestClient(app):
        pass  # runs migrations on the test database
    with Session(engine) as s:
        owner = Instructor(email="regress-inflight@example.com", password_hash="x")
        s.add(owner); s.commit(); s.refresh(owner)
        course = Course(instructor_id=owner.id, name="Inflight", join_code="INFL01")
        s.add(course); s.commit(); s.refresh(course)
        student = Student(course_id=course.id, consent_version="v")
        s.add(student); s.commit(); s.refresh(student)
        message = Message(course_id=course.id, student_id=student.id, text="I don't understand this")
        s.add(message); s.commit(); s.refresh(message)
        message_id = message.id

    calls = []

    async def slow_classify(message, passage):
        calls.append(1)
        await asyncio.sleep(0.2)  # still running when the sweeper (second call) arrives
        return analysis.Classification(intent="confusion", confidence=0.9, misconception=False,
                                       evidence_phrase="I don't understand")

    monkeypatch.setattr(analysis, "_classify", slow_classify)

    async def both():
        await asyncio.gather(analysis.analyze(message_id), analysis.analyze(message_id))

    asyncio.run(both())
    assert len(calls) == 1
    with Session(engine) as s:
        job = s.exec(select(AnalysisJob).where(AnalysisJob.message_id == message_id)).one()
        assert job.status == "done" and job.attempts == 1


def test_login_limit_is_per_client_behind_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy", "172.16.0.0/12")
    monkeypatch.setattr(settings, "login_rate_limit_per_min", 2)
    rate_limit._events.clear()
    with TestClient(app, client=("172.18.0.5", 40000)) as client:
        codes = [client.post("/api/v1/auth/login", headers={"X-Forwarded-For": f"203.0.113.{n}"},
                             json={"email": f"user{n}@example.com", "password": "password123"}).status_code
                 for n in range(1, 6)]
    assert 429 not in codes


def test_more_confused_students_than_class_size_does_not_crash():
    result = classify(Stats(25, 21, 3, 30, 21, 0, 0.4), enrolled=20, min_students=4, quiz_low=0.6)
    assert result["share"] <= 1
    assert 0 <= wilson_lower(21, 20) <= 1


def test_share_uses_joined_students_when_class_size_is_empty(monkeypatch):
    monkeypatch.setattr("app.routers.student.rag.retrieve", lambda *args: [])
    rate_limit._events.clear()
    with TestClient(app) as client:
        headers = instructor(client, "regress-enrolled@example.com")
        course = client.post("/api/v1/courses", json={"name": "Enrolled"}, headers=headers).json()
        tokens = [client.post("/api/v1/student/join", json={"code": course["join_code"], "consent": True}).json()["access_token"]
                  for _ in range(6)]
        client.post("/api/v1/student/chat", headers={"Authorization": f"Bearer {tokens[0]}"}, json={"text": "hello?"})
        summary = client.get(f"/api/v1/courses/{course['id']}/insights", headers=headers).json()["summary"]
        assert summary["enrolled"] == 6


def test_upload_with_one_invalid_file_creates_no_materials():
    with TestClient(app) as client:
        headers = instructor(client, "regress-upload@example.com")
        course = client.post("/api/v1/courses", json={"name": "Upload"}, headers=headers).json()
        response = client.post(f"/api/v1/courses/{course['id']}/materials", headers=headers,
                               files=[("files", ("good.txt", b"hello world", "text/plain")),
                                      ("files", ("bad.pdf", b"not a pdf", "application/pdf"))])
        assert response.status_code == 400
        assert client.get(f"/api/v1/courses/{course['id']}/materials", headers=headers).json() == []


def test_quiz_short_row_is_reported_not_a_server_error():
    with TestClient(app) as client:
        headers = instructor(client, "regress-quiz@example.com")
        course = client.post("/api/v1/courses", json={"name": "Quiz"}, headers=headers).json()
        csv_text = "item,concept,option,count,correct\nq1,Topic\n"
        response = client.post(f"/api/v1/courses/{course['id']}/quiz/import", headers=headers,
                               files={"file": ("quiz.csv", csv_text, "text/csv")})
        assert response.status_code == 422
        assert response.json()["detail"]["errors"][0]["row"] == 2
