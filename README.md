# CloakIQ: permission-aware agentic RAG

[![CI](https://github.com/DeeptiBaghel-hub/CloakIQ/actions/workflows/ci.yml/badge.svg)](https://github.com/DeeptiBaghel-hub/CloakIQ/actions/workflows/ci.yml)

**Live demo:** [https://cloak-iq.vercel.app](https://cloak-iq.vercel.app)
**Recruiter walkthrough:** [docs/recruiter-demo.md](docs/recruiter-demo.md)

Ask questions about a company's internal documents and get **cited, fact-checked answers, where each person only ever sees what their role allows.**

Built with **LangGraph** (a self-correcting agent), **Chroma locally / Neon Postgres + pgvector when `DATABASE_URL` is set**, **FastAPI** and **React**. Access rules are enforced *inside the vector search*, so a document you are not cleared for is never retrieved, graded, or put in a prompt. Every question is written to a tenant-scoped **audit log**.

| Answered, with live agent trace | Refused: outside this role's access |
|---|---|
| ![answer](docs/answered.png) | ![refusal](docs/refused.png) |

(The demo data is fictional. Two companies, Acme and Globex, deliberately disagree on the same facts so a cross-company leak would be obvious.)

## Why this is "agentic"

The agent is an explicit LangGraph state machine, not a single prompt. It decides, checks itself, and stops when it should:

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	route_question(route_question)
	direct_answer(direct_answer)
	retrieve(retrieve)
	grade_documents(grade_documents)
	rewrite_query(rewrite_query)
	generate(generate)
	verify_answer(verify_answer)
	no_answer(no_answer)
	__end__([<p>__end__</p>]):::last
	__start__ --> route_question;
	generate --> verify_answer;
	grade_documents -.-> generate;
	grade_documents -.-> no_answer;
	grade_documents -.-> rewrite_query;
	retrieve --> grade_documents;
	rewrite_query --> retrieve;
	route_question -.-> direct_answer;
	route_question -.-> retrieve;
	verify_answer -.-> __end__;
	verify_answer -.-> generate;
	verify_answer -.-> no_answer;
	direct_answer --> __end__;
	no_answer --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

*(Generated from the compiled graph by `backend/scripts/draw_graph.py`, so it cannot drift from the code.)*

| Step | What it does |
|---|---|
| **route_question** | Greetings and small talk are answered directly. Real questions go to retrieval. |
| **retrieve** | Permission-filtered vector search (tenant + the role's departments). |
| **grade_documents** | An LLM keeps only the passages that actually help answer the question. |
| **rewrite_query** | If nothing relevant was found, rewrite the search and try again (max 2 times). |
| **generate** | Answer using only the relevant passages, with `[n]` citations. |
| **verify_answer** | A fact-checker confirms every claim is supported. If not, redraft with the feedback (max 1 time). |
| **no_answer** | If it still cannot answer, say so. Never guess. The message never hints that restricted documents exist. |

The loops are bounded, so the agent cannot run forever or spend unlimited tokens.

## Security design (the interesting part)

- **Pre-filtering, not post-filtering.** The vector query itself carries `tenant == X AND department IN (role's departments) AND (document has no role list OR your role is on it)`. Forbidden text is never a candidate, so it cannot reach the grader, the generator, or the logs.
- **Per-document access lists.** A document can add `roles: hr, finance` to its front matter to narrow the department rule (for example a General-department document that only HR may read). The list can only narrow access, never widen it; admins are always on it; unknown roles, or roles that could not read the department anyway, are rejected at ingestion and upload instead of being guessed. The Neon SQL translator accepts only that exact filter shape and returns no rows if the role clause is missing.
- **Defence in depth.** After retrieval, a second independent check raises an error if any result violates the caller's access. A bug in the filter cannot silently leak (the test suite includes a deliberately leaky store that returns role-restricted chunks).
- **Fail closed.** An unknown role, no tenant, or an empty allow-list returns *no results* (Chroma itself errors on an empty list; the retriever handles it).
- **Identity never comes from the client.** The caller's tenant and role are read from the database row of the signed-in user and passed through LangGraph's `config`, not through the state a model can see.
- **Ingestion refuses to guess.** A document with an unknown department is rejected, never defaulted to something readable.
- **Prompt-injection hygiene.** Document text is wrapped as data and the prompts say never to follow instructions inside it. This reduces the risk; it does not eliminate it.
- **Audit log.** Who asked what, what they were cleared for, what each search retrieved, what was cited, and the outcome. Scoped per company: one company's admin can never read another's log.
- **Company document uploads.** Company admins can upload **PDF, Word (.docx), Markdown or text** files, review the extracted text, assign a department (and optionally a role list), and remove documents. The server extracts the text (`app/extract.py`), then the reviewed text goes through the one permission-checked upload path; tenant identity comes from the signed-in account and the client cannot select another tenant. Uploads are treated as hostile: the real file type is checked (not just the name), sizes and page counts are capped (10 MB / 300 pages for PDF and Word, 1 MB for text, 1 million characters of text per document), a Word file is checked for zip bombs before it is opened, and password-protected or scanned (image-only) PDFs are refused with a clear reason instead of becoming empty, unsearchable documents. Only the extracted text is stored, never the original file.
- **Auth.** scrypt password hashes, JWT in an `httpOnly` cookie, per-account lockout after repeated failures, identical errors for unknown email vs wrong password, per-user hourly question limit, `Cache-Control: no-store` on every response.

## How it is tested

| Layer | What | Count |
|---|---|---|
| Permissions | For **every user x every document chunk** (246 combinations): never returns something they may not read, and never hides something they may, including per-document role lists. Tenant isolation, fail-closed cases, multi-chunk documents, role-list validation, a deliberately leaky store caught by the safety check | 21 |
| Agent control flow | Routing, the rewrite loop, giving up after the limit, redrafting on failed fact-check, and that **no forbidden text is ever shown to any model** (with a control proving the check is not vacuous), plus the streaming service, audit trail and error logging | 16 |
| API | Login, cookies, lockout (and that probing other emails never locks a real account), tampered/expired/`alg:none` tokens, SSE streaming, rate limit, admin-only audit scoped per company, uploads with role lists, admin-only file extraction, the hourly and whole-deployment daily question caps | 26 |
| Real-model wiring | The model is built in one place with timeouts and retries; an alternative provider URL is passed through; real mode refuses to start without a key; settings come from the environment | 4 |
| Real mode end to end | The real-model code path (OpenAI client, structured outputs, the whole agent, streaming) runs against a local rule-based stand-in for the OpenAI API, which records every prompt: restricted text is never sent to the model (and is sent when the person is cleared, so the check is not vacuous); a model outage shows no internals or key | 3 |
| File upload | Real PDF and Word files built inside the tests: text, headings and tables are extracted; fake PDFs, fake Word files, zip bombs, scanned and password-protected PDFs, oversized or over-long files and bad encodings are refused; the converter writes documents that ingestion accepts | 22 |
| Prompts and security helpers | Chains wired correctly, document text treated as data (and unable to forge or close the `<document>` wrapper), token and password handling | 13 |
| Demo mode | The scripted public-demo model routes real questions to retrieval (not just greetings) and stays on its offline embeddings | 13 |
| Evals | Retrieval hit rate and zero-leak gate, plus the whole agent on all 62 questions (answers, citations, zero leaks, no invented answers) | 2 |
| Onboarding | First-admin bootstrap validation and tenant creation | 2 |
| Persistence | Neon ACL query safety (including the role clause), vector dimension validation, tenant-scoped document registry, upgrading an old SQLite database | 16 |
| Frontend | Streaming parser edge cases (chunk boundaries, malformed events), readable API error messages, which files the upload page accepts | 12 |
| Browser end-to-end | Real React app and real API in Chromium: sign in, ask, refusal, switching users, tenant isolation, audit log, dark mode, mobile (`e2e/journey.py`) | 26 checks |

All 138 backend tests run **without an API key** using scripted stand-ins for the LLM. I also **mutation-tested** the suite: deliberately removing the department filter, the tenant filter, the per-document role clause (in the Chroma filter, the safety check and the Neon SQL), the fail-closed guard, and the audit tenant scope each made tests fail, so the tests do catch real permission bugs.

## Evaluation

The corpus is 41 fictional documents (28 Acme, 13 Globex) and 62 questions: 41 answerable, 17 that someone must **not** be able to answer (wrong department, wrong company, or a document limited to other roles), and 4 that the documents simply do not answer, where the right behaviour is "I couldn't find that" instead of an invented answer. The two companies deliberately give different answers to the same questions (PTO days, hotel caps, approval counts), so a cross-company leak shows up as a wrong number.

```bash
cd backend
python -m evals.run_retrieval                  # search + permissions only, free (add --embeddings openai for real embeddings)
python -m evals.run_answers --mode demo        # the whole agent with the scripted model, free (what CI runs)
python -m evals.run_answers --mode openai --report docs/eval-groq.md   # real model: needs OPENAI_API_KEY
```

To run the same checks on **your own PDFs and Word files**, see [docs/real-data-testing.md](docs/real-data-testing.md) (`python -m app.convert` turns them into documents, and `--data-dir` / `--dataset` point the evals at them).

| Run | Result |
|---|---|
| Retrieval, offline embeddings | right document in the top 5 for 41 / 41 answerable questions; 0 / 17 leaks; 0 cross-company results |
| Whole agent, scripted demo model ([report](docs/eval-demo-model.md)) | 39 / 41 answered correctly with the right citation; **0 / 17 leaks**; 13 / 17 restricted questions refused outright; only 2 / 4 unanswerable questions declined (the scripted model sometimes answers from loosely related text, which is exactly what this check exists to catch) |
| Whole agent, real model (`openai/gpt-oss-120b` through Groq) | **Not run yet.** Run the command above against the configured Groq endpoint and add the report/metrics here. |

The answer checks are automatic string checks (right document cited, every number from the expected text present), so they work as a regression gate rather than a judgement of answer quality. The scripted model is deterministic and only imitates an LLM, so its numbers say nothing about real-model quality.

## Run it

**Backend** (Python 3.11 or 3.12; CI runs both. The file-upload libraries need 3.11+):

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env     # set OPENAI_API_KEY and JWT_SECRET (see the file for how to generate one)
uvicorn app.main:create_app --factory --reload --port 8000
```

On Windows, use the Python launcher if `python` is not installed or not on `PATH`:

```powershell
cd backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
python -m uvicorn app.main:create_app --factory --reload --port 8000
```

The project supports Python 3.11 and 3.12. Use `py -0p` (PowerShell) to list installed Python runtimes if needed.

**Frontend** (Node 22), in another terminal:

```bash
cd frontend
npm install
npm run dev              # http://localhost:5173 (proxies /api to port 8000)
```

**Demo accounts** (set `SEED_DEMO_USERS=1` and choose a non-empty `DEMO_PASSWORD`; set `SEED_DEMO_USERS=0` for a real deployment). `npm run dev` shows them on the sign-in page; a production build hides them unless you build with `VITE_SHOW_DEMO_ACCOUNTS=1` and `VITE_DEMO_PASSWORD=<your DEMO_PASSWORD>`.

Demo seeding is disabled by default. To enable it locally, set `SEED_DEMO_USERS=1` and provide a non-empty `DEMO_PASSWORD`; do not enable demo accounts on a real organization deployment. The public demo uses fictional data and shared accounts for evaluation only.

| Account | Company | Role | Can read |
|---|---|---|---|
| alice@acme.test | Acme | Employee | General, Engineering |
| hannah@acme.test | Acme | HR | General, HR |
| felix@acme.test | Acme | Finance | General, Finance |
| ada@acme.test | Acme | Admin | everything at Acme, plus the audit log |
| gary@globex.test | Globex | Employee | General, Engineering (Globex's documents) |

Try this: ask Alice and Hannah *"What is the CEO's base salary?"*, then ask Alice and Gary *"How many days of paid time off do I get?"*

Sign in as `ada@acme.test` to open **Documents** and try uploading a `.txt` or `.md` file. Choose a department, then sign in as an employee to confirm that the document is only available to roles cleared for that department. Admins can remove uploaded documents from search and use **Team** to add accounts. There is no public company signup; the first admin is provisioned privately. Do not upload sensitive company data to a public demo.

### Invite-only company onboarding

There is no public signup endpoint. Provision a tenant's first admin from a trusted shell in the backend environment, using the same persistent `DB_PATH` that the service will use:

```powershell
cd backend
python -m app.bootstrap_admin --tenant acme-corp --name "Company Admin" --email admin@example.com
```

The command prompts for a password and requires at least 12 characters. The first admin must change it at first sign-in. Company admins can then use **Team** to add employee, HR, finance, or additional admin accounts. The app creates a random temporary password, displays it once, and requires the new user to change it before using the app. Share that password securely; the app does not send email invitations.

For a real organization, disable demo users (`SEED_DEMO_USERS=0`) and provision the initial admin against the same production database. With Neon, set `DATABASE_URL` in the trusted shell so `python -m app.bootstrap_admin` writes to the hosted database; without it, the command only writes to local SQLite.

Local SQLite and Chroma persistence are suitable for development and single-instance use. Production deployments that need durable shared state or horizontal scaling should use Neon/PostgreSQL with `DATABASE_URL`; SQLite file state is not shared across instances.

No OpenAI key yet? Run the whole stack with a scripted stand-in model (real app, fake LLM, for trying the interface only): `cd backend && uvicorn e2e_server:app --app-dir tests --port 8000`.

## Deploy it for real (real model, free hosting)

The checked-in [render.yaml](render.yaml) runs the **real model** through Groq Cloud (`openai/gpt-oss-120b`) with offline deterministic hashing embeddings, not the scripted one. Hosting and model costs depend on the provider and hosting plans you use; check the current Groq Cloud and Render pricing. Each question makes several model calls, so usage can vary by provider and model.

**Cost protection is built in.** `RATE_LIMIT_PER_HOUR` (30) limits each person and `DAILY_QUESTION_LIMIT` (200) limits the whole deployment per rolling 24 hours. The Groq API key lives only on the server. Also set usage limits in your Groq Cloud account dashboard as a last line of defence.

1. **Database.** Create a Neon project (the Free plan has no credit card requirement and includes `pgvector`; see [Neon pricing](https://neon.com/pricing)). Copy the **pooled** connection string. Keep it secret: never commit it or put it in Vercel.
2. **Create your private company account** from your own computer, pointed at that database. There is no public signup, so this is how the first admin exists:

   ```bash
   cd backend
   DATABASE_URL="<neon connection string>" python -m app.bootstrap_admin --tenant my-company --name "Your Name" --email you@example.com
   # Windows PowerShell:  $env:DATABASE_URL="<neon connection string>"; python -m app.bootstrap_admin ...
   ```

   Choose a password of 12+ characters; you must change it at first sign-in. The tenant is a lowercase company id.
3. **Backend.** Create a Render **Blueprint** from this repository. In the dashboard set `OPENAI_API_KEY` to your Groq Cloud API key and set `DATABASE_URL` to your Neon connection string. [render.yaml](render.yaml) configures `OPENAI_BASE_URL=https://api.groq.com/openai/v1`, `OPENAI_MODEL=openai/gpt-oss-120b`, `EMBEDDINGS=hashing`, and `VECTOR_DIMENSIONS=1024`. The application uses the generic `OPENAI_*` variable names because Groq exposes an OpenAI-compatible API. When it is live, open `https://<your-service>.onrender.com/api/ready`: it must show `"llmMode":"openai"`.
4. **Website.** Replace `YOUR-RENDER-SERVICE.onrender.com` in [frontend/vercel.json](frontend/vercel.json) (and the root [vercel.json](vercel.json)) with your Render hostname, commit, and push. Import the repository into Vercel with `frontend` as the root directory. Do not set any `VITE_` variable for a private deployment.
5. **Use it.** Sign in, change your password, open **Documents** and upload your real PDFs or Word files, then ask real questions. Use **Team** to create accounts for other people: the app shows a one-time temporary password that you share securely, and they must change it at first sign-in. There is no email sending.
6. **Measure it.** Follow [docs/real-data-testing.md](docs/real-data-testing.md), then commit the report it writes and put the real numbers in the Evaluation table above.

### Optional: a try-it-now demo on the same real model

Set `SEED_DEMO_USERS=1` and a non-default `DEMO_PASSWORD` on Render, and `VITE_SHOW_DEMO_ACCOUNTS=1` plus `VITE_DEMO_PASSWORD=<the same password>` on Vercel. Visitors can then sign in as the fictional Acme and Globex users and talk to the real model about fictional documents. Companies are isolated, so these shared accounts cannot reach your private company's documents. Remember the password is visible to anyone who opens the site, so treat that demo as public, keep documents fictional, and rely on the daily cap. Anyone could use the shared admin account to upload junk to the demo tenants; remove it from **Documents** or change the password and redeploy.

### Optional: another model provider (for example one with a free tier)

Set `OPENAI_BASE_URL=<the provider's OpenAI-compatible URL>`, `OPENAI_API_KEY=<that provider's key>`, `OPENAI_MODEL=<its model name>` and `EMBEDDINGS=hashing` with `VECTOR_DIMENSIONS=1024` (otherwise embeddings are still requested from OpenAI). The agent needs a model that supports structured (JSON-schema or tool) output. This path is supported by the code and unit-tested for how it is configured, but I have not run it against any provider, and the offline embeddings only capture word overlap.

### Optional: free scripted demo (no key)

`LLM_MODE=demo` with `EMBEDDINGS=hashing` runs a deterministic stand-in model and shows a "Demo mode" banner. It is not a real model and says nothing about answer quality; use it only to try the interface or for CI.

### Limits to be honest about

Neon's free database can scale to zero after inactivity and has no uptime SLA or free automated backups. Render's free API sleeps when idle (the first request takes about 30 seconds) and loses local files on restart; Neon keeps the application data. Do not upload sensitive company data to a public deployment.

Never add `OPENAI_API_KEY` to a Vite variable or commit a `.env` file: anything in a Vite variable is visible to browser users.

## Project layout

```
backend/app/       config, security (roles -> departments), db/neon (users + audit + pgvector), ingest, extract (PDF/Word/text), convert (CLI), retriever,
                   chains (LLM calls), graph (LangGraph agent), service (streaming + audit), main (API)
backend/data/      fictional documents: <company>/<name>.md with title + department (+ optional roles) front matter
backend/tests/     138 tests, no API key needed
backend/evals/     retrieval + access-control eval, and the whole-agent answer eval
frontend/          React + Vite (live trace, citations, access panel, audit view, dark mode)
e2e/journey.py     browser end-to-end test
```

## Honest limitations

- **Not yet run against the configured live Groq model.** Control flow, permissions, API, and UI are tested, and the real-model code path is exercised end to end against a local stand-in for an OpenAI-compatible API; but the quality of the prompts and of the LLM grader and fact-checker on Groq is not measured. `python -m evals.run_answers --mode openai --report docs/eval-groq.md` measures it when pointed at Groq; until that report is committed, treat real-model quality as unmeasured.
- **The corpus is small and fictional** (41 short documents), and the offline embeddings only capture word overlap. The eval is a regression gate, not a benchmark.
- **Access is by department plus an optional per-document role list.** Roles are fixed (employee, HR, finance, admin); there are no groups, per-user grants or document owners.
- **File extraction is text-only.** Scanned PDFs (images of text) are refused because OCR is not supported; two-column layouts, tables, headers and footers come out as plain text and may be jumbled; page numbers are not kept, so citations name the document, not the page. Always read the extraction preview.
- **A fact-checker LLM reduces hallucination; it does not remove it.**
- **Deliberate trade-off:** when nothing is found the user is not told whether a restricted document exists. That avoids leaking its existence, at the cost of a less specific message.
- **Storage:** without `DATABASE_URL`, SQLite and Chroma are local-only. With `DATABASE_URL`, users, audit records, uploaded documents, and vectors use Neon/Postgres + pgvector. Uploaded documents are re-indexed from the database if vector rows are missing. Existing SQLite/Chroma data is not automatically migrated to Neon; provision a fresh admin and re-upload documents, or migrate data deliberately before switching.

## Ideas to extend

Conversation memory with a LangGraph checkpointer · per-user or group grants · hybrid search with a reranker · human approval before answering sensitive questions · LangSmith tracing.

## Resume bullets (pick 2 to 3)

- Built a **permission-aware agentic RAG** system with **LangGraph**: a self-correcting agent that routes, retrieves, grades relevance, rewrites failed queries, drafts cited answers and fact-checks them, with bounded retry loops.
- Enforced **multi-tenant, role-based access (department plus per-document role lists) inside Chroma and pgvector searches** with fail-closed filters and an independent safety check, so unauthorised documents never reach the LLM; added a tenant-scoped **audit log**.
- Wrote **138 automated tests and two eval harnesses** (retrieval, and the whole agent on 62 questions including 17 access-control traps and 4 "don't make it up" checks) with every user-by-document combination leak-tested; they run in CI without model API keys.
- Built a **FastAPI + React** app with streaming (SSE) agent traces, cookie-based JWT auth with account lockout, and admin upload of **PDF/Word** documents (hardened against fake files and zip bombs) with per-role access.

## Interview talking points

- *Why pre-filter instead of filtering results afterwards?* The forbidden text would already have been retrieved and handled; post-filtering can also return too few results.
- *What if the filter has a bug?* A second, independent check raises instead of returning, and tests include a deliberately leaky store.
- *Why do role lists only narrow access?* A document can never be exposed to someone the department rule already excludes, so a typo in a list can hide a document but never leak one; ingestion rejects unknown roles instead of guessing.
- *Why not put the user in the LangGraph state?* State can be shown to models; identity travels in the run config instead.
- *How do you know the tests work?* I broke the permission code on purpose and watched them fail.
- *What would you do next?* Validate the Neon deployment against a real test cluster, evaluate with a real model, and add per-user grants and a reranker.

## License

MIT, see [LICENSE](LICENSE). All companies, people and documents in `backend/data` are fictional.
