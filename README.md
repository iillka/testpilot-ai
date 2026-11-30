<p align="center">
  <img src="docs/logo.svg" alt="TestPilot AI" width="260">
</p>

# TestPilot AI

I built this to make API testing less repetitive. You send a request, an AI suggests tests for the response, you pick the ones you like, and the app runs them. If one fails, the AI explains why.

The AI only makes suggestions. Nothing runs until you approve it, and pass or fail is decided by plain rules, not by the AI.

<p align="center">
  <img src="docs/screenshots/test-results.jpg" alt="Test results with an AI explanation of a failed test" width="780">
</p>

| Workspace | Dashboard | History |
|---|---|---|
| ![Workspace](docs/screenshots/workspace.jpg) | ![Dashboard](docs/screenshots/dashboard.jpg) | ![History](docs/screenshots/history.jpg) |

## How to use it

1. Open *API Workspace*, enter any URL (for example `https://jsonplaceholder.typicode.com/posts/1`) and press *Send*.
2. Click *Generate tests*, tick the ones you want and press *Approve & run*.
3. If a test fails, click *Ask AI* to see why.

Your requests are saved in *History*, and *Dashboard* shows your results over time. Passwords and tokens are never saved or sent to the AI.

## Running it

You need Python 3.12, Node.js 20 and Docker Desktop.

```bash
cp .env.example .env
docker compose up -d
python3.12 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
(cd backend && .venv/bin/alembic upgrade head)
npm --prefix frontend install
```

Then start these in three terminals and open http://127.0.0.1:5173:

```bash
backend/.venv/bin/python -m uvicorn app.main:create_app --factory --app-dir backend --port 8000
backend/.venv/bin/python -m uvicorn mock_api.main:create_mock_app --factory --app-dir backend --port 8001
npm --prefix frontend run dev
```

**Choosing an AI.** Put a free [Gemini key](https://aistudio.google.com) in `.env` as `GEMINI_API_KEY`. To use another AI instead, such as Ollama, Groq or OpenAI, fill in `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY` and `OPENAI_COMPAT_MODEL`, then choose *OpenAI-compatible* in *Settings*. With no key at all, *Mock AI* still lets you try everything.

It's meant to run on your own computer. There's no login, so don't put it online as it is.

## Built with

React, TypeScript, FastAPI, MySQL and Gemini, tested with Pytest and Vitest.
