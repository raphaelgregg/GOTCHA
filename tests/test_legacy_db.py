"""Bancos criados por versões anteriores (esquema v1) continuam funcionando depois da atualização."""

import json
import sqlite3
from pathlib import Path

from gotcha.domain.builder import SimuladoSpec
from gotcha.storage.db import Database
from gotcha.storage.library import Library
from gotcha.storage.sessions import Sessions

OLD_SCHEMA = """
CREATE TABLE exams (id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE batches (id TEXT PRIMARY KEY, filename TEXT NOT NULL, format TEXT NOT NULL, title TEXT NOT NULL,
  status TEXT NOT NULL, exam_id TEXT, created_at REAL NOT NULL, payload TEXT NOT NULL);
CREATE TABLE cases (id TEXT PRIMARY KEY, exam_id TEXT NOT NULL, batch_id TEXT, title TEXT, text TEXT NOT NULL);
CREATE TABLE questions (id TEXT PRIMARY KEY, exam_id TEXT NOT NULL, batch_id TEXT, topic INTEGER NOT NULL,
  number INTEGER NOT NULL, data TEXT NOT NULL, UNIQUE (exam_id, topic, number));
CREATE TABLE assets (sha TEXT PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE sessions (id TEXT PRIMARY KEY, spec TEXT NOT NULL, created_at REAL NOT NULL, finished_at REAL,
  question_ids TEXT NOT NULL, responses TEXT NOT NULL, marks TEXT NOT NULL, elapsed_before REAL NOT NULL,
  resumed_at REAL, limit_seconds INTEGER, result TEXT);
CREATE TABLE question_stats (question_id TEXT PRIMARY KEY, last_outcome TEXT, marked INTEGER NOT NULL DEFAULT 0);
"""


def v1_question(qid: str, n: int) -> dict:  # type: ignore[type-arg]
    return {
        "id": qid, "exam_id": "ex1", "batch_id": "b1", "topic": 1, "number": n, "kind": "single",
        "stem": f"<p>Pergunta {n}</p>", "answer": ["A"], "explanation": "", "images": [], "case_id": None,
        "warnings": [], "choices": [{"letter": "A", "text": "a"}, {"letter": "B", "text": "b"}],
    }  # fmt: skip


def make_legacy(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(OLD_SCHEMA)
    con.execute("INSERT INTO exams VALUES ('ex1', 'Antigo', 1.0)")
    for i, qid in enumerate(("aaaaaaaaaaaa", "bbbbbbbbbbbb"), start=1):
        con.execute(
            "INSERT INTO questions (id, exam_id, batch_id, topic, number, data) VALUES (?, 'ex1', 'b1', 1, ?, ?)",
            (qid, i, json.dumps(v1_question(qid, i))),
        )
    old_result = {
        "summary": {"auto_total": 2, "auto_correct": 1, "self_total": 0, "self_correct": 0, "unanswered": 0},
        "details": [
            {"question_id": "aaaaaaaaaaaa", "outcome": "correct", "selected": ["A"], "self_mark": None},
            {"question_id": "bbbbbbbbbbbb", "outcome": "incorrect", "selected": ["B"], "self_mark": None},
        ],
        "duration_seconds": 30,
    }
    spec = SimuladoSpec(exam_ids=["ex1"]).model_dump_json()
    con.execute(
        "INSERT INTO sessions VALUES ('s1', ?, 1.0, 40.0, ?, ?, '[]', 30, NULL, NULL, ?)",
        (spec, json.dumps(["aaaaaaaaaaaa", "bbbbbbbbbbbb"]), json.dumps({"aaaaaaaaaaaa": {"selected": ["A"]}}), json.dumps(old_result)),
    )  # fmt: skip
    con.commit()
    con.close()


def test_old_database_is_upgraded_and_questions_keep_their_stored_ids(tmp_path: Path) -> None:
    make_legacy(tmp_path / "old.db")
    lib = Library(Database(tmp_path / "old.db"))
    questions = lib.questions(["ex1"])
    assert [q.type for q in questions] == ["multiple_choice", "multiple_choice"]
    # o identificador exposto precisa ser o da linha: as sessões antigas guardam esse valor
    assert [q.uid for q in questions] == ["aaaaaaaaaaaa", "bbbbbbbbbbbb"]
    assert lib.get_question("aaaaaaaaaaaa").uid == "aaaaaaaaaaaa"


def test_old_finished_session_can_still_be_listed_and_read(tmp_path: Path) -> None:
    make_legacy(tmp_path / "old.db")
    db = Database(tmp_path / "old.db")
    sessions = Sessions(db, Library(db))
    result = sessions.result_of("s1")
    assert result is not None and result.summary.auto_correct == 1 and result.summary.lab_total == 0
    assert sessions.list_sessions()[0]["auto_pct"] == 50.0


def test_new_session_on_an_old_exam_works_end_to_end(tmp_path: Path) -> None:
    make_legacy(tmp_path / "old.db")
    db = Database(tmp_path / "old.db")
    lib = Library(db)
    sessions = Sessions(db, lib)
    s = sessions.create(SimuladoSpec(exam_ids=["ex1"], shuffle=False))
    assert s.question_ids == ["aaaaaaaaaaaa", "bbbbbbbbbbbb"]
    sessions.answer(s.id, "aaaaaaaaaaaa", {"selected": ["A"]})
    assert sessions.finish(s.id).summary.auto_correct == 1
