# Tangled

An AI course assistant that tells instructors **which topics their class is genuinely confused about**, without asking students one by one.
Students ask questions inside their course materials; Tangled answers from those materials (RAG) and, in the background, analyses each
question. The instructor sees a short list of topics that need attention, with the evidence behind each.

## Stack and why

| Layer | Choice | Why |
|---|---|---|
| API | **FastAPI** (Python 3.12) | async I/O for bursty LLM calls (a whole class pressing Enter at once), typed schemas, free OpenAPI docs at `/docs` (this is the future integration API), and the Python ML stack in the same process |
| DB | SQLModel + SQLite (Postgres by changing `DATABASE_URL`) | zero setup for the pilot, same code later |
| Vector search | ChromaDB (local, cosine) with the built-in ONNX MiniLM embeddings | free, no GPU or torch, no rate limits |
| LLM | any OpenAI-compatible API (`LLM_BASE_URL`, `LLM_MODEL`) | switch provider without code changes |
| Frontend | React 18 + Vite + TypeScript | separate student and instructor apps in one codebase |

Django was considered. It would add an admin and auth you do not need here, while this project's weight is async LLM calls and ML,
where FastAPI is the lighter and more natural fit.

## How confusion is detected (the core of the project)

```
student message ──► retrieve top passages (Chroma) ──► grounded answer + citations   (student waits only for this)
        │                    │
        │                    └─► topic = the course concept of the retrieved passages (not the chat)
        └─► background: intent classifier ──► confusion | information | other
                         (rubric LLM judge, or trained logistic regression on embeddings)

insights: count DISTINCT students with confusion on a topic
          flag only if  students >= MIN_STUDENTS  AND  a second signal agrees (quiz below QUIZ_LOW, or repeated confusion)
          group the confusion questions by meaning (agglomerative clustering) and highlight the evidence phrase
```

Design choices that control false alarms: per-message (not per-chat) topics, curiosity is classified out, students are counted
once, a minimum student count, required corroboration, a teacher "Not a real problem" button, and low retrieval similarity is treated
as a possible **material gap**, never as confusion. The rules live in `app/services/rules.py` as pure, tested functions.

## Run it

```bash
# backend
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # set LLM_API_KEY and a JWT_SECRET
uvicorn app.main:app --reload # API docs: http://localhost:8000/docs

# frontend (new terminal)
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Instructor: register or log in, create a course, add topics, upload materials, and import aggregate quiz results
(CSV: `item,concept,option,count,correct`). Share the generated join link or six-character code with students.
Students: open the join link or enter the course code, accept consent, and ask questions.
Tests: `cd backend && pytest -q`; frontend tests: `cd frontend && npm run test`.

For the container deployment, copy `backend/.env.example` to `backend/.env`, configure the values, then run
`docker compose up --build`. Docker Compose reads `backend/.env` and the entrypoint runs migrations before starting the API.

## Evidence that it works (what you present)

1. `python -m ml.export_labels data/to_label.csv` after the pilot (or after classmates test it) and hand-label ~200 messages; have a second person label too and report Cohen's kappa.
2. `python -m ml.evaluate data/gold.csv` compares the "any follow-up" baseline with embeddings + logistic regression (precision, recall, F1, confusion matrix) and picks a threshold for 85% precision. Set `INTENT_BACKEND=logreg` to use it.
3. Compare topic-level confusion with quiz results, and report how often the instructor pressed "Not a real problem".

## Status: what is tested and what is not

Tested here: decision rules, chunking, instructor auth, course isolation, student join and chat, quiz import, course deletion,
rate limits, analysis failure and retry handling, with **faked** retrieval, LLM and embeddings (`cd backend && pytest -q`), plus
Vitest tests for the dashboard, join and student pages (`cd frontend && npm test`); `e2e/` holds scripts for a real end-to-end run.
**Not tested automatically:** real embeddings and ChromaDB, real LLM calls, and the clustering on real data. Run the first real
upload and chat before relying on any number.

## Known gaps and next steps

- Instructor accounts use email + password with JWTs; students are anonymous per course. There is no password reset by email.
- Ingestion and analysis run as in-process background tasks; move them to a queue before running more than one worker (`docs/SCALING.md`).
- Only PDF previews render in the student app.
- Embeddable widget, LTI 1.3 and an API key scheme are planned (the "Integrations" page is a placeholder).
- Privacy: students are pseudonymous, but their questions go to the LLM provider. Tell students, and get the instructor's agreement.
