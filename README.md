# SiteBot

A backend-only chatbot API for small websites. You upload your documents; visitors ask questions;
the bot answers **only from those documents**, cites them, and says when they do not cover a question.
There is no widget or admin screen: your website calls the HTTP API.

## What it does

1. Upload PDF, DOCX, Markdown and text files (up to 50 per request, 10 MB each). Uploading a file
   with the same name replaces it.
2. Anonymous visitors ask questions and get an answer with sources, or "I do not have that information".
3. You see which questions could not be answered, with no visitor identity stored.
4. You pick the model provider and key (OpenAI, Gemini, Anthropic, DeepSeek, Groq). The key is stored
   encrypted and never returned.

## Run it

```sh
cp .env.example .env    # fill in every change_me
docker compose up -d --build
```

The API listens on `127.0.0.1:8000`; interactive docs are at `/api/docs`. For a public site put it
behind HTTPS: see [docs/deployment.md](docs/deployment.md).

## Use it

```sh
export ADMIN_API_KEY=...   # from .env
export SITE_KEY=...        # from .env
export LLM_API_KEY=...     # your provider's key

# choose the model
curl -X PUT http://127.0.0.1:8000/api/admin/ai-provider \
  -H "Authorization: Bearer $ADMIN_API_KEY" -H "Content-Type: application/json" \
  -d "{\"provider\": \"groq\", \"model\": \"llama-3.3-70b-versatile\", \"api_key\": \"$LLM_API_KEY\"}"

# upload several files at once
curl http://127.0.0.1:8000/api/admin/documents -H "Authorization: Bearer $ADMIN_API_KEY" \
  -F "files=@hours.md" -F "files=@prices.pdf"

# check they are "ready"
curl http://127.0.0.1:8000/api/admin/documents -H "Authorization: Bearer $ADMIN_API_KEY"

# ask as a visitor (the Origin must be listed in ALLOWED_ORIGINS)
curl http://127.0.0.1:8000/api/chat -H "X-Site-Key: $SITE_KEY" -H "Origin: https://www.example.com" \
  -H "Content-Type: application/json" -d '{"question": "When are you open?"}'
```

From a web page:

```js
const response = await fetch("https://bot.example.com/api/chat", {
  method: "POST",
  headers: { "Content-Type": "application/json", "X-Site-Key": SITE_KEY },
  body: JSON.stringify({ question, previous_questions: earlier.slice(-3) }),
});
if (!response.ok) throw new Error((await response.json()).detail);
const { answer, answered, sources } = await response.json();
```

Show `answer` as text, never as HTML.

Admin routes: `GET /api/admin/documents`, `GET|DELETE /api/admin/documents/{id}`,
`GET|PUT|DELETE /api/admin/ai-provider`, `POST /api/admin/ai-provider/test`,
`GET /api/admin/unanswered`, `DELETE /api/admin/unanswered/{id}`.

## Measured retrieval

Real embedding model (BAAI/bge-small-en-v1.5) on a **small invented set**: 5 short documents,
22 answerable and 12 unanswerable questions. These numbers say nothing about your documents.

| Search | hit@1 | hit@3 | MRR |
|---|---|---|---|
| hybrid | 0.91 | 0.95 | 0.94 |
| meaning only | 0.91 | 0.95 | 0.94 |
| keyword only | 0.64 | 0.86 | 0.75 |

| Similarity cutoff | answerable kept | unanswerable stopped before the model |
|---|---|---|
| 0.45 | 22/22 | 4/12 |
| **0.50 (default)** | 22/22 | 5/12 |
| 0.55 | 20/22 | 7/12 |
| 0.60 | 16/22 | 9/12 |

No passage from a replaced or deleted document was returned. The cutoff was chosen on this same set.
Reproduce: `python -m evaluation.run --real` against an empty database named `*_eval`.

## Develop

```sh
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5434/sitebot_test .venv/bin/pytest -q
```

Tests need Postgres with pgvector and wipe the database they are given, so its name must end in `_test`.

Read [docs/limitations.md](docs/limitations.md) before relying on it. MIT licence.
