# CodeReview AI

**CodeReview AI** – Paste your code and get AI-powered feedback. Next.js frontend + Python (FastAPI) backend.

## File structure

The repo has two main code folders: **frontend** and **backend-python**. The root holds workspace config and scripts.

```
code-reviewer-ai/
├── frontend/               # Next.js app (UI and API route stubs)
│   ├── app/
│   ├── components/
│   ├── lib/
│   ├── public/
│   ├── package.json
│   ├── next.config.js
│   └── tsconfig.json
├── backend-python/         # FastAPI API server (POST /api/review, /api/chat)
│   ├── app.py
│   ├── requirements.txt
│   ├── .venv/              # (create with python -m venv .venv)
│   └── .env                # API keys (see .env.example)
├── package.json            # Root scripts (dev, dev:backend, build, etc.)
├── pnpm-workspace.yaml
├── .env.example
└── .gitignore
```

- **Frontend** (Next.js): `frontend/` — UI and stubs. Set `NEXT_PUBLIC_API_URL` to use the backend.
- **Backend** (Python): `backend-python/` — FastAPI app. Add your LLM logic (e.g. OpenAI/Groq) in `app.py`.

## Run

**1. Frontend**

```bash
pnpm install
pnpm dev
```

Open [http://localhost:3000](http://localhost:3000). Without a backend URL, it uses Next.js API route stubs.

**2. Backend (Python)**

From repo root:

```bash
pnpm dev:backend
```

Or from `backend-python`:

```bash
cd backend-python
.venv/bin/pip install -r requirements.txt   # first time
.venv/bin/uvicorn app:app --reload --port 8000
```

**3. Connect frontend to backend**

In **frontend/.env.local**:

```
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Restart the frontend (`pnpm dev`). The app will call `http://localhost:8000/api/review` and `/api/chat`.

## Backend API

- `POST /api/review` – body: `{ "code": string, "language"?: string }` → `{ "success", "report" }`
- `POST /api/chat` – body: `{ "session_id", "message", "code"?: string }` → `{ "success", "response" }`

Implement these in `backend-python/app.py` (e.g. with OpenAI or Groq SDK).

## Evaluation

`backend-python/eval/` holds a small benchmark: 21 code samples with known bugs (SQL injection,
unsafe deserialization, off-by-one, missing await, ...) plus clean samples, and a script that
runs them through `/api/review` and scores the result.

```bash
cd backend-python
python -m eval.run_eval                                       # local backend on :8000
python -m eval.run_eval --url https://<backend>.vercel.app --repeat 2 --label gpt-oss-20b
GROQ_MODEL=openai/gpt-oss-120b .venv/bin/uvicorn app:app --port 8000   # compare another model
```

It reports detection rate, line accuracy, false positives on clean code, valid-report rate and
latency, and writes a Markdown + JSON report to `eval/results/`.

Baseline (gpt-oss-20b, 42 reviews): 95% detection (100% when a report came back), 100% line
accuracy, 0 false positives on clean code, mean 5.4s. See `eval/results/20261214-baseline-gpt-oss-20b.md`.

## Deploy on Render

The repo includes a **Render Blueprint** (`render.yaml`) that defines two web services: the Python backend and the Next.js frontend.

1. **Push the repo to GitHub** and connect it to [Render](https://render.com).
2. **New → Blueprint** and link the repo. Render will create both services from `render.yaml`.
3. **Configure environment variables** in the Render Dashboard:
   - **Backend** (`code-reviewer-ai-backend`): add **`GROQ_API_KEY`** (your Groq API key).
   - **Frontend** (`code-reviewer-ai-frontend`): add **`NEXT_PUBLIC_API_URL`** = your backend URL (e.g. `https://code-reviewer-ai-backend.onrender.com`).
4. Redeploy the frontend after setting `NEXT_PUBLIC_API_URL` so the build picks it up.

The backend uses `PORT` from Render and allows CORS from `*.onrender.com` and localhost. No extra CORS config is needed for the default Render URLs.
