<div align="center">

<img src="frontend/assets/logo-icon.svg" alt="Agentic GraphRAG logo" width="88">

# Agentic GraphRAG

**Turn your documents into a knowledge graph, ask it questions, and get answers you can check.**

[![License: MIT](https://img.shields.io/badge/License-MIT-7C5CE6?style=for-the-badge)](LICENSE)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)](#installation)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](#api-documentation)
[![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](#streamlit-explanation)
[![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=for-the-badge&logo=langgraph&logoColor=white)](#agent-workflow)
[![Neo4j 5](https://img.shields.io/badge/Neo4j-5-4581C3?style=for-the-badge&logo=neo4j&logoColor=white)](#neo4j-setup)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](#postgresql-setup)
[![Redis 7](https://img.shields.io/badge/Redis-7-FF4438?style=for-the-badge&logo=redis&logoColor=white)](#redis-setup)
[![Celery](https://img.shields.io/badge/Celery-37814A?style=for-the-badge&logo=celery&logoColor=white)](#services)
[![Self-hosted with Docker](https://img.shields.io/badge/Self--hosted-Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)](#docker-setup)
[![PRs welcome](https://img.shields.io/badge/PRs-Welcome-2EA44F?style=for-the-badge)](https://github.com/MohdSakib535/Agentic-GraphRAG-Intelligent-Knowledge-Graph-Assistant/pulls)

[![Claude on Amazon Bedrock](https://img.shields.io/badge/Claude-Amazon_Bedrock-D97757?logo=claude&logoColor=white)](#choose-a-model-provider)
[![GPT on OpenAI](https://img.shields.io/badge/GPT-OpenAI-412991)](#choose-a-model-provider)
[![Ollama, OpenAI-compatible](https://img.shields.io/badge/Ollama-OpenAI--compatible-000000?logo=ollama&logoColor=white)](#choose-a-model-provider)
[![vLLM, OpenAI-compatible](https://img.shields.io/badge/vLLM-OpenAI--compatible-30A2FF?logo=vllm&logoColor=white)](#choose-a-model-provider)
[![Offline mode, no API key](https://img.shields.io/badge/Offline_mode-no_API_key-555555)](#choose-a-model-provider)

[Quick start](#quick-start) ·
[Project tour](#project-tour) ·
[Services](#services) ·
[Architecture](#architecture) ·
[API](#api-documentation) ·
[Configuration](#environment-variables) ·
[Evaluation](#evaluation) ·
[All contents](#contents)

</div>

Agentic GraphRAG is a self-hosted knowledge graph assistant for your own documents. Upload PDF, Word, text or Markdown
files, and it builds a Neo4j knowledge graph and a vector index from them. When you ask a question, a LangGraph agent
decides how to search, checks whether the evidence is good enough, searches again if it is not, and answers with
numbered sources. Click a source, and the document opens at that page with the sentence marked. If your documents do not
contain the answer, it says so instead of guessing. You can ask in English, Hindi or Hinglish.

It starts with one `docker compose up`, and it also runs without an API key.

<p align="center">
  <img src="docs/images/chat-answer.png" alt="Chat page: a question about Kafka projects, the answer with its numbered source, and the six steps the agent took" width="100%">
  <br>
  <sub>One question, its cited answer, and the steps the agent took to get there.</sub>
</p>

---

## Quick start

All you need is Docker. An API key is optional.

```bash
git clone https://github.com/MohdSakib535/Agentic-GraphRAG-Intelligent-Knowledge-Graph-Assistant.git
cd Agentic-GraphRAG-Intelligent-Knowledge-Graph-Assistant
cp .env.example .env         # then set your own passwords and JWT secret in it
docker compose up --build    # builds and starts all seven services
```

Then open http://localhost:8501, click **Create demo workspace**, and then **Log in as demo user**. Four sample documents
are processed in the background; the *Documents* page shows when they are ready. `make seed` does the same from the
command line (`demo@techcorp.com` / `DemoPassw0rd`). The button is for development only and is switched off when
`ENVIRONMENT=production`.

| What | Address |
|---|---|
| The app (Streamlit) | http://localhost:8501 |
| API with interactive docs (Swagger) | http://localhost:8000/docs (ReDoc: `/redoc`) |
| Neo4j Browser | http://localhost:7474 |

Sign-up and login need no email step: a new account can use the workspace right away. Email is only used for
"Forgot password" links. In development those emails are written to an outbox instead of being sent: run `make mail`
and open the link. To deliver them for real, set `MAIL_BACKEND=smtp` and the `SMTP_*` variables.

### Choose a model provider

**No API key? It still works.** With `OPENAI_API_KEY` empty, `LLM_PROVIDER=auto` selects a deterministic offline
provider: rule-based entity/relationship extraction, graph-grounded routing, extractive answer generation and
feature-hashing embeddings. Every component — ingestion, graph, vector index, agent, verification, evaluation — runs
for real; set a key (or any OpenAI-compatible `OPENAI_BASE_URL`, e.g. vLLM/Ollama/Azure gateway) to switch the
reasoning steps to the LLM.

**Switch between OpenAI and Amazon Bedrock with one setting.** Configure both credentials in `.env`, then
choose the provider with `USE_BEDROCK`:

| `USE_BEDROCK` | `OPENAI_API_KEY` | LLM | Embeddings |
|---|---|---|---|
| `false` | set | OpenAI `LLM_MODEL` | OpenAI `EMBEDDING_MODEL` (1536 dims) |
| `true` | ignored | Bedrock `BEDROCK_LLM_MODEL` (default `anthropic.claude-opus-5-5`) | Bedrock `BEDROCK_EMBEDDING_MODEL` (Titan v2, 1024 dims) |
| `false` | empty | offline heuristic | feature hashing |

Bedrock authenticates with `BEDROCK_API_KEY` (a Bedrock API key), or with standard AWS credentials (access keys,
profile or IAM role) when that is empty. Set `AWS_REGION` to a region where the models are enabled. Switching
providers changes the embedding size. An empty index is rebuilt automatically at startup; if documents are already
indexed, run **`make reindex`** once. It re-embeds every chunk with the new provider (no re-extraction, no
LLM calls). `LLM_PROVIDER` / `EMBEDDING_PROVIDER` can still pin each side separately (e.g. Bedrock LLM + OpenAI
embeddings).

---

## Project tour

This tour follows one path through the app: sign in, add documents, explore the graph, ask questions, check the quality,
and look at the services underneath. The pictures show the demo workspace running without an API key; a few pages
contain extra example data. Click a picture to see it in full size.

[1. Sign in](#1-sign-in) ·
[2. Upload documents](#2-upload-documents) ·
[3. Explore the graph](#3-explore-the-graph) ·
[4. Ask questions](#4-ask-questions) ·
[5. Chat with a CSV](#5-chat-with-a-csv) ·
[6. Measure the quality](#6-measure-the-quality) ·
[7. Manage the workspace](#7-manage-the-workspace) ·
[8. Look inside](#8-look-inside) ·
[9. Monitor it](#9-monitor-it)

Streamlit draws every page and FastAPI answers every request. **Behind it** names the other services that take part, and
**How it works** explains what they do.

### 1. Sign in

Create an account, or start with the demo workspace. Every new account gets its own private workspace, and the home page
shows what to do first.

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/images/login.png" alt="Sign-in page with the login form and the button Create demo workspace" width="100%">
<br><b>Sign-in page.</b> Log in, register, or create the demo workspace with one click.
</td>
<td width="50%" valign="top">
<img src="docs/images/home.png" alt="Home page with document and graph counts, three first steps, and links to all tools" width="100%">
<br><b>Home.</b> Three first steps, all tools, and a short picture of how the agent answers.
</td>
</tr>
</table>

> **Behind it:** PostgreSQL · Redis
>
> **How it works:** Passwords are stored as Argon2 hashes. After login the app holds a short-lived access token and a
> refresh token that is replaced every time it is used. Users and workspaces live in PostgreSQL, and Redis limits how
> often someone can try to log in. *Sign in with Google* appears once you configure it.

### 2. Upload documents

Add PDF, Word, text or Markdown files and watch each step of the processing. You can limit a document to certain groups
of people.

<p align="center">
  <img src="docs/images/document-processing.png" alt="Documents page while a PDF is processed: seven steps are done and graph construction is running at 85 percent" width="100%">
  <br>
  <sub>A 56-page PDF on its way into the graph.</sub>
</p>

<p align="center">
  <img src="docs/images/documents.png" alt="Document list with four processed files, their chunks, entities, relationships and access groups, and the details of architecture.pdf" width="100%">
  <br>
  <sub>What came out of each file. Only admins and the group <i>engineering</i> can see <code>architecture.pdf</code>.
  <i>View</i> opens a document in the app, and <i>Download</i> saves the original.</sub>
</p>

> **Behind it:** Redis · Celery worker · Neo4j · PostgreSQL
>
> **How it works:** The API saves the file, puts a job in the Redis queue and answers at once. A Celery worker then reads
> the text (scanned pages go through Tesseract OCR), splits it into chunks, finds entities and relationships, merges
> duplicates, and writes the graph, the chunks and their embeddings to Neo4j. Temporary failures are retried.

### 3. Explore the graph

See who works on what, and which project uses which technology. Search for an entity, focus on it, and open its details.

<p align="center">
  <img src="docs/images/knowledge-graph.png" alt="Knowledge Graph page: people, projects, technologies, departments and a company, connected by labelled arrows" width="100%">
  <br>
  <sub>The graph built from the four sample documents.</sub>
</p>

**How are two connected?** Choose two names, such as a person and a technology. You see the shortest chains of facts
between them, each with the sentence that states it and a button that opens the document there.

<p align="center">
  <img src="docs/images/graph-connection.png" alt="Rahul and Kafka are connected in 2 steps: a drawing of the three shortest ways, and the first one in words with its two source sentences" width="100%">
  <br>
  <sub>Rahul and Kafka: three equally short ways, and the evidence for the first one.</sub>
</p>

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/images/entity-details.png" alt="Details of the entity Neo4j: its relationships, connected entities, and the passages that mention it" width="100%">
<br><b>Every fact has a source.</b> The relationships of an entity, next to the passages that mention it. A click opens
the document at that place.
</td>
<td width="50%" valign="top">
<img src="docs/images/graph-curation.png" alt="Curate panel with tabs to edit, merge and delete entities and to change relationships" width="100%">
<br><b>Mistakes can be fixed.</b> Admins rename, merge or delete entities, and add or remove relationships.
</td>
</tr>
</table>

<p align="center">
  <img src="docs/images/knowledge-graph-large.png" alt="Knowledge Graph page for a 56-page PDF with 348 entities and 1,040 relationships" width="100%">
  <br>
  <sub>A larger example: one 56-page PDF gave 348 entities and 1,040 relationships. The page draws 300 relationships
  unless you raise the limit under <i>More options</i>.</sub>
</p>

> **Behind it:** Neo4j
>
> **How it works:** Neo4j keeps the graph, the text chunks and the embeddings together. Every query is limited to your
> workspace and to the documents you are allowed to see. The types of entities and relationships come from a fixed list,
> so a model cannot invent new ones. Renames, merges and relationships you add survive when a document is processed
> again. The page draws the graph with vis.js.

### 4. Ask questions

Each answer comes with numbered sources, as in the [first picture](#agentic-graphrag) on this page. **Click a source to
open the document.** A PDF opens at the cited page, a Word, text or Markdown file at the cited passage. Open *Evidence
and reasoning* below an answer to see the graph facts, the text chunks and every step of the agent.

<p align="center">
  <img src="docs/images/source-page.png" alt="Page 2 of architecture.pdf opened from an answer about Kafka, with the two cited sentences marked in yellow" width="80%">
  <br>
  <sub>The source of an answer about Kafka. The sentences behind the answer are marked, and <i>Previous</i> and
  <i>Next</i> turn the pages.</sub>
</p>

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/images/chat-suggestions.png" alt="Empty chat with four suggested questions, such as Who manages Project Alpha" width="100%">
<br><b>It suggests questions.</b> They are built from facts in your own documents.
<br><br>
<img src="docs/images/chat-chosen-documents.png" alt="The question Who reports to Rahul, answered only from team-directory.md, which is chosen at the top of the chat" width="100%">
<br><b>You choose what it answers from.</b> Pick one or more documents at the top, and the answer uses nothing else.
</td>
<td width="50%" valign="top">
<img src="docs/images/chat-hinglish.png" alt="A question in Hinglish and one in Hindi, each answered in its own language, with the English question that was searched for" width="100%">
<br><b>It speaks Hindi and Hinglish.</b> The answer comes in the language of the question, or in the one you choose.
<i>Understood as</i> shows the English question that was searched for.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/images/chat-follow-up.png" alt="Follow-up question What technologies does that project use, answered with four technologies and two sources" width="100%">
<br><b>It remembers the conversation.</b> "That project" is understood as Project Alpha.
<br><br>
<img src="docs/images/graph-facts.png" alt="Graph facts tab: twelve facts such as Amit WORKS_ON Project Alpha, each with hops and a score" width="100%">
<br><b>It shows the facts it used.</b> Each graph fact has its distance in hops and a score.
</td>
<td width="50%" valign="top">
<img src="docs/images/chat-not-enough-evidence.png" alt="Question about the budget of Project Beta: the agent rewrites the question three times and then says it does not have enough information" width="100%">
<br><b>It admits when it does not know.</b> No document mentions a budget, so the agent rewrote the question, searched
three more times, and then said so.
</td>
</tr>
</table>

> **Behind it:** LangGraph agent · model provider · Neo4j · Redis · PostgreSQL
>
> **How it works:** An agent with nine nodes analyses the question, chooses vector, graph or hybrid search, and grades
> what it found. If the evidence is weak, it rewrites the question and searches again, at most three times. Then it
> writes the answer and checks it against the sources. The page shows each step while it happens. PostgreSQL stores the
> conversation. Redis keeps recent answers, so opening a chat with the same question again is fast. A PDF page is drawn
> when you open it, and the stored file is never changed. More in [Agent workflow](#agent-workflow).

### 5. Chat with a CSV

Upload a table and ask about it in plain words. You get the answer, a chart, the result table, and the SQL behind it,
which you can edit and run again. To try it, use `backend/data/datasets/employees.csv`.

<p align="center">
  <img src="docs/images/chat-with-csv.png" alt="Chat with CSV page: average annual salary by department as a bar chart, a table and the SQL query" width="80%">
</p>

> **Behind it:** DuckDB, inside the API process
>
> **How it works:** The question becomes one `SELECT` statement. DuckDB's own parser checks it first, and then it runs in
> an in-memory DuckDB that cannot reach files or the network, with a limit of 15 seconds and 200 result rows. The
> database calculates the numbers, so they are exact and not a model's guess. More in
> [Chat with CSV](#chat-with-csv-vs-uploading-a-csv-as-a-document).

### 6. Measure the quality

Compare plain vector search, graph search and the agent on the same 38 questions. The page shows accuracy, faithfulness,
recall and speed, in total and for each kind of question.

<p align="center">
  <img src="docs/images/evaluation.png" alt="Evaluation page comparing Vector RAG, GraphRAG and Agentic GraphRAG in a table and three charts" width="100%">
  <br>
  <sub>In this run the agent reached an accuracy of 1.00, vector search alone 0.71 and graph search alone 0.58.</sub>
</p>

> **Behind it:** Redis · Celery worker · Neo4j · PostgreSQL
>
> **How it works:** The comparison runs as a background job, and the results are saved in PostgreSQL. Read this run as a
> demonstration: it uses the offline mode, whose rules were developed on these sample documents. Response times depend on
> your machine. More in [Evaluation](#evaluation).

### 7. Manage the workspace

Everyone sees the dashboard and the settings. Admins also manage people, groups, feedback and connectors, and see what
happened in the workspace.

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/images/dashboard.png" alt="Dashboard with document counts, graph size, entities and relationships by type, and recent activity" width="100%">
<br><b>Dashboard.</b> Documents, the size of the graph, and recent activity.
</td>
<td width="50%" valign="top">
<img src="docs/images/settings.png" alt="Settings page with service health, workspace usage, active models and features" width="100%">
<br><b>Settings.</b> Service health, usage limits, active models and features.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/images/users-and-groups.png" alt="Users and groups page: five users with roles and groups, and forms to edit and add a user" width="100%">
<br><b>Users and groups.</b> Groups decide who can see a restricted document.
</td>
<td width="50%" valign="top">
<img src="docs/images/answer-feedback.png" alt="Answer feedback tab listing rated questions, with a button to export the not-helpful ones" width="100%">
<br><b>Answer feedback.</b> Questions rated "Not helpful" can be exported as new test questions.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/images/activity.png" alt="Activity page: a table with the time, the person, what they did and to which document, and filters for the kind, the person and the time" width="100%">
<br><b>Activity.</b> Who signed in, uploaded, downloaded, changed or deleted something.
</td>
<td width="50%" valign="top">
<img src="docs/images/connectors.png" alt="Connectors page with the four setup steps and the form to connect a Google Drive folder" width="100%">
<br><b>Connectors.</b> Keep a Google Drive folder in sync with the graph.
</td>
</tr>
<tr>
<td colspan="2" align="center">
<img src="docs/images/light-theme.png" alt="The chat page in the light theme" width="60%">
<br><b>Light theme.</b> The app follows your system, or you choose light or dark.
</td>
</tr>
</table>

> **Behind it:** PostgreSQL · Neo4j · Celery beat · Celery worker
>
> **How it works:** Groups are applied inside every Neo4j query, so a restricted document stays hidden in search, in chat
> and in the graph. The activity log is the audit log in PostgreSQL. It does not contain anyone's questions. Celery beat
> starts the Google Drive sync every hour and the worker does it. The Google key is encrypted before it is stored.

### 8. Look inside

Everything the app does goes through the API, and the API documents itself. You can also open the graph directly in
Neo4j.

<table>
<tr>
<td width="50%" valign="top">
<img src="docs/images/api-docs.png" alt="Swagger page of the API with the chat endpoints expanded" width="100%">
<br><b>API docs</b> at <code>localhost:8000/docs</code>. Click <i>Authorize</i> and try each endpoint.
</td>
<td width="50%" valign="top">
<img src="docs/images/neo4j-browser.png" alt="Neo4j Browser showing one document, its four chunks and the eleven entities they mention" width="100%">
<br><b>Neo4j Browser</b> at <code>localhost:7474</code>. Log in as <code>neo4j</code> with the password from your
<code>.env</code>. The picture shows one document, its four chunks and the entities they mention:
<pre>
MATCH path =
  (:Document {filename: 'architecture.pdf'})
  -[:CONTAINS]-&gt;(:Chunk)
  -[:MENTIONS]-&gt;(:Entity)
RETURN path
</pre>
</td>
</tr>
</table>

> **Behind it:** FastAPI · Neo4j
>
> **How it works:** FastAPI builds the documentation from the code, so it always matches the version you run. The pages of
> the app use exactly these endpoints.

### 9. Monitor it

Jaeger, Prometheus and Grafana are optional. This starts them next to the app:

```bash
OTEL_ENABLED=true docker compose --profile observability up -d
```

<p align="center">
  <img src="docs/images/grafana.png" alt="Grafana dashboard with request rate, response times, chat turns by strategy, cache hits, jobs and feedback" width="100%">
  <br>
  <sub>Grafana at <code>localhost:3000</code> with generated example traffic. Log in as <code>admin</code> with
  <code>GRAFANA_ADMIN_PASSWORD</code> (<code>admin</code> if you did not set it).</sub>
</p>

<p align="center">
  <img src="docs/images/jaeger.png" alt="Jaeger trace of one chat request: the agent steps and the Redis calls as bars on a time line" width="100%">
  <br>
  <sub>Jaeger at <code>localhost:16686</code>: one chat request, with a bar for each step of the agent.</sub>
</p>

> **Behind it:** Prometheus · Grafana · Jaeger
>
> **How it works:** Prometheus collects numbers from the `/metrics` address of the API, and Grafana draws them.
> OpenTelemetry sends the trace of each request to Jaeger. Chat questions and document text are in neither of them; words
> you type into the graph search do appear in the traces, as part of the request address. *5xx ratio* says "No data"
> until the first server error, and the token chart stays at 0 in offline mode.

---

## Services

`docker compose up` starts seven containers. The three monitoring containers are optional.

| Service | What it does here | Where in the code |
|---|---|---|
| **Streamlit** (`frontend`, port 8501) | Draws the eleven pages of the app. It holds no business logic and talks only to the API. | [frontend/pages/](frontend/pages/), [frontend/services/api_client.py](frontend/services/api_client.py) |
| **FastAPI** (`backend`, port 8000) | The REST API: login, permissions, uploads, streamed answers. The agent and DuckDB run inside it. | [backend/app/api/](backend/app/api/), [backend/app/services/](backend/app/services/) |
| **Celery worker** (`celery-worker`) | Does the slow work in the background: reading documents, building the graph, evaluations, Google Drive sync. | [backend/app/workers/](backend/app/workers/), [backend/app/ingestion/](backend/app/ingestion/) |
| **Celery beat** (`celery-beat`) | The clock: starts the Google Drive sync every hour. | [backend/app/workers/celery_app.py](backend/app/workers/celery_app.py) |
| **Neo4j 5** (`neo4j`, port 7474) | Stores the knowledge graph, the text chunks and the embeddings, with an HNSW vector index and full-text indexes. | [backend/app/graph/](backend/app/graph/), [backend/app/retrieval/](backend/app/retrieval/) |
| **PostgreSQL 16** (`postgres`) | Stores users, workspaces, documents, jobs, conversations, agent memory, feedback, evaluations and the audit log. | [backend/app/models/](backend/app/models/), [backend/alembic/](backend/alembic/) |
| **Redis 7** (`redis`) | The job queue for Celery, cached answers and embeddings, rate limits and revoked tokens. | [backend/app/db/redis.py](backend/app/db/redis.py) |
| **Prometheus**, **Grafana**, **Jaeger** (optional, ports 9090, 3000, 16686) | Metrics, dashboards and traces. | [observability/](observability/), [backend/app/core/telemetry.py](backend/app/core/telemetry.py), [backend/app/core/metrics.py](backend/app/core/metrics.py) |

These parts are not containers. They run inside the API, and the worker uses the agent and the model provider too:

| Part | What it does here | Where in the code |
|---|---|---|
| **LangGraph agent** | Chooses the search, grades the evidence, writes the answer and checks it. | [backend/app/agents/](backend/app/agents/) |
| **Model provider** | OpenAI, Amazon Bedrock, any OpenAI-compatible server, or the offline mode, called through LangChain. Pydantic validates what the model returns. | [backend/app/llm/](backend/app/llm/) |
| **DuckDB** | Runs the SQL for *Chat with CSV* in a sandbox. | [backend/app/datasets/](backend/app/datasets/) |

The backend is Python 3.11 with Pydantic v2, SQLAlchemy 2 and Alembic migrations, and it writes JSON logs with a request
id. Images, health checks and the start order are in [Docker setup](#docker-setup).

### How the services work together

**When you upload a document**, the API answers at once and the worker does the rest:

```mermaid
sequenceDiagram
    participant UI as Streamlit
    participant API as FastAPI
    participant P as PostgreSQL
    participant R as Redis
    participant W as Celery worker
    participant N as Neo4j

    UI->>API: POST /documents/upload
    API->>P: Save document and job
    API->>R: Put the job in the queue
    API-->>UI: 202 Accepted
    R->>W: Next job
    W->>W: Read, chunk, extract, merge
    W->>N: Write graph, chunks, embeddings
    W->>P: Update the progress
    UI->>API: Ask for the progress
```

**When you ask a question**, the agent searches until the evidence is good enough:

```mermaid
sequenceDiagram
    participant UI as Streamlit
    participant API as FastAPI + agent
    participant R as Redis
    participant N as Neo4j
    participant P as PostgreSQL

    UI->>API: POST /chat/stream
    API->>R: Check rate limit and cached answers
    loop At most 3 retries
        API->>N: Vector, graph or hybrid search
        API->>API: Grade the evidence
        API-->>UI: Show the step
    end
    API->>API: Write and verify the answer
    API->>P: Save the message and the memory
    API-->>UI: Answer with sources
```

---

## Contents

* **Start here:** [Quick start](#quick-start) · [Choose a model provider](#choose-a-model-provider) · [Project tour](#project-tour) · [Services](#services)
* **Design:** [Architecture](#architecture) · [System design](#system-design) · [Features](#features) · [Folder structure](#folder-structure) · [Graph schema](#graph-schema)
* **Setup:** [Installation](#installation) · [Environment variables](#environment-variables) · [Docker](#docker-setup) · [PostgreSQL](#postgresql-setup) · [Neo4j](#neo4j-setup) · [Redis](#redis-setup)
* **How it works:** [GraphRAG](#graphrag-explanation) · [Vector search](#vector-search-explanation) · [Hybrid search](#hybrid-search-explanation) · [Agent workflow](#agent-workflow) · [LangGraph](#langgraph-explanation) · [Streamlit](#streamlit-explanation)
* **API and quality:** [API](#api-documentation) · [Evaluation](#evaluation) · [Testing](#testing)
* **In production:** [Security](#security) · [Scaling](#scaling) · [Deployment](#deployment) · [Known limitations](#known-limitations) · [Future improvements](#future-improvements)
* **More:** [License](#license) · [ARCHITECTURE.md](ARCHITECTURE.md), a long walk-through of the internals in Hinglish

---

## Architecture

```mermaid
flowchart TB
    UI[Streamlit UI<br/>login · documents · chat · graph · evaluation] -->|REST + SSE, Bearer JWT| API

    subgraph API[FastAPI /api/v1]
        AUTH[Auth API] --- DOCS[Document API] --- CHAT[Chat API] --- SEARCH[Search & Graph API] --- EVAL[Evaluation API]
    end

    DOCS -->|enqueue job| REDIS[(Redis<br/>broker · cache · rate limits · token revocation)]
    REDIS --> WORKER[Celery worker]
    WORKER --> PIPE[Ingestion pipeline<br/>parse → clean → chunk → extract entities/relations → resolve → graph → embed → index]
    PIPE --> NEO[(Neo4j<br/>knowledge graph · HNSW vector index · full-text index)]

    CHAT --> AGENT[LangGraph agent]
    AGENT --> AN[Query analyzer / router]
    AN --> VS[Vector search] & GS[Graph search + Text2Cypher] & HS[Hybrid search]
    VS & GS & HS --> NEO
    AGENT -->|checkpoints · memory| PG[(PostgreSQL<br/>users · tenants · documents · jobs · conversations · messages · evaluations · audit)]
    API --> PG
    AGENT -.->|optional| LLM[OpenAI-compatible LLM + embeddings]
```

## System design

* **API layer (FastAPI)** — thin routers; business logic lives in `services/`. Consistent error envelope, request-id
  middleware, security headers, CORS, rate limiting, dependency-injected auth/tenant context.
* **Composition root** (`core/container.py`) — builds the graph reader, embedder, LLM client, retrievers, reranker,
  tools and the compiled LangGraph agent once per process. Tests inject an in-memory graph store through the same seam.
* **Asynchronous ingestion** — uploads return `202 Accepted` immediately; Celery workers (separate queues for
  `ingestion` and `evaluation`, `acks_late`, idempotent tasks, retries with backoff for transient Neo4j/embedding
  failures) process documents and report stage-by-stage progress.
* **Storage split** — Neo4j holds everything retrieval needs (graph, chunks, embeddings, indexes). PostgreSQL holds
  transactional/system-of-record data and LangGraph checkpoints. Redis holds ephemeral state.
* **Tenant isolation everywhere** — every table row, graph node and relationship carries `tenant_id`; every query
  filters on it; cache keys and checkpoint thread ids embed it (details in [Security](#security)).

## Features

* JWT auth (access + **rotating refresh tokens with reuse detection**, logout revocation), Argon2 password hashing.
* Multi-tenancy: registering creates an isolated tenant; admins can add users to their tenant.
* Upload PDF (PyMuPDF), DOCX (python-docx, incl. tables), TXT, Markdown — with signature, size, zip-bomb and type checks.
* Section/page-aware, token-based chunking (default 800 tokens / 100 overlap), never crossing page boundaries.
* Entity + relationship extraction with **validated** structured LLM output (or deterministic offline extraction),
  whitelisted relationship types with domain/range constraints.
* Entity resolution (normalisation, aliases, exact, fuzzy/semantic, LLM tie-break) within documents and against the graph.
* Neo4j knowledge graph + HNSW vector index + BM25 full-text indexes.
* Vector, graph (multi-hop, bridge detection), hybrid (RRF fusion + metadata filters) retrieval, optional reranking.
* **Safe Text2Cypher**: validation, schema check, tenant-filter injection, read-only execution.
* LangGraph agent: analyze → route → retrieve → grade → rewrite (≤3) → generate → verify (→ regenerate once) → memory.
* Grounded answers with inline `[n]` citations, abstention when evidence is insufficient.
* Conversation memory ("that project" → *Project Alpha*) persisted with LangGraph's Postgres checkpointer.
* SSE streaming of agent progress, tokens, citations and verification.
* Streamlit UI: login/register, dashboard, documents with live pipeline progress, ChatGPT-style chat with agent trace,
  interactive knowledge graph explorer, evaluation dashboard, settings. Branded theme with a light / dark / auto switch.
* Evaluation harness (38 questions, 6 categories) comparing Vector RAG vs GraphRAG vs Agentic GraphRAG, with an
  optional **LLM-as-judge** (correctness + faithfulness) when an LLM is configured.

### Added in `dev-v1`

| Feature | What it does | Where |
|---|---|---|
| **Document-level permissions** | Documents (and datasets, connector syncs) can be restricted to *access groups*. A user sees a document, its chunks, and every entity/relationship it supports only if they share a group (admins see all). Enforced inside every Cypher read (fail-closed), the agent, search, graph explorer, caches and Text2Cypher (disabled for restricted users). | `core/access.py`, `graph/queries.py`, Documents & Users pages |
| **Redis answer + embedding cache** | First-turn answers cached per tenant × permission fingerprint × model; query embeddings cached for 24 h. Invalidated on ingestion, deletion, ACL change and graph edits. | `services/chat_service.py`, `retrieval/vector.py` |
| **LLM-as-judge evaluation** | `EVAL_LLM_JUDGE=true` scores correctness and faithfulness with the LLM (abstentions still scored deterministically). | `services/evaluation_service.py` |
| **OCR for scanned PDFs** | Pages with no text layer are OCR'd with Tesseract (`OCR_LANGUAGE`, `OCR_DPI`). | `ingestion/parser.py` |
| **Table-aware chunking** | PDF/DOCX/Markdown tables become dedicated chunks with the header repeated on every split; table rows yield graph facts (e.g. *Manager* → `MANAGES`). | `ingestion/chunker.py`, `relationship_extractor.py` |
| **Answer feedback** | 👍/👎 on every answer; admins review feedback and export down-voted questions in the evaluation-dataset format. | Chat & Users pages, `/chat/messages/{id}/feedback` |
| **Export** | Conversations as Markdown or PDF, with strategy, confidence and citations. | `/chat/conversations/{id}/export` |
| **Chat with CSV** | Upload a CSV; questions become one validated, read-only SQL query run in a sandboxed DuckDB. Answer, SQL (editable), table, and chart are returned. | `app/datasets/`, *Chat with CSV* page |
| **Google Drive connector** | Sync a shared folder (service account, key Fernet-encrypted at rest) incrementally: new and changed files are ingested, files deleted in Drive are removed. Hourly via `celery-beat`. | `app/connectors/`, *Connectors* page |
| **Graph curation** | Admins rename, re-type, describe, merge, and delete entities, and add (schema-validated) or delete relationships. Edits are audited, invalidate caches, and survive re-ingestion. | `graph/editor.py`, Knowledge Graph page |
| **Observability** | OpenTelemetry traces (FastAPI, Redis, httpx, Celery, one span per agent node), Prometheus `/metrics`, a provisioned Grafana dashboard, LangSmith pass-through. | `core/telemetry.py`, `observability/` |
| **Sign in with Google** | OIDC authorization code + PKCE. Workspace domains join their tenant automatically; existing accounts are linked by verified email. | `services/google_login.py` |
| **Open the source** | A click on a source opens the PDF page with the cited sentences marked, or the passage of a Word, text or Markdown file. The original file can be downloaded. | `services/page_view.py`, `ingestion/page_image.py`, `components/source_viewer.py` |
| **Answer from chosen documents** | A question can be limited to up to 50 documents. Passages, graph facts, tools and cached answers all follow the choice. | `core/access.py` (`limit_to_documents`), Chat page |
| **Suggested questions** | An empty chat offers questions built from graph facts in the documents you can see, or in the ones you chose. | `services/suggestion_service.py` |
| **How are two connected?** | The shortest chains of facts between two entities (up to 6 steps). Each fact comes with its sentence and opens the document there. | `/graph/path`, Knowledge Graph page |
| **Activity log** | Admins see sign-ins, uploads, downloads, deletions, user changes and graph edits, filtered by kind, person and time. | `services/activity_service.py`, Activity page |
| **Hindi and Hinglish** | Ask in Hindi or Hinglish, and get the answer in the same language or in the one you choose. | `utils/language.py`, `retrieval/hinglish.py`, `agents/phrases.py` |

#### Chat with CSV vs. uploading a CSV as a document

Uploading a `.csv` to **Documents** is rejected with `USE_DATASETS_FOR_TABULAR_DATA`, by design. RAG retrieves a few
text chunks, so it cannot correctly answer *"average salary by department"* or *"top 5 cities"* over thousands of
rows. Tables go to **Chat with CSV** instead:

1. The CSV is profiled (types, nulls, distinct values, ranges, top values) and stored as Parquet.
2. A planner turns the question into **one** SQL `SELECT` over a table named `data`. With an LLM, it uses the
   schema and profile and gets one self-repair attempt. Offline, a rule-based planner handles counts, sums, averages,
   min/max, group-by, top-N, filters and time buckets.
3. The SQL is parsed with DuckDB's own parser and rejected unless it is a single SELECT that reads only `data` (or its
   own CTEs). Table functions (`read_csv`, …), file and network access, and dangerous functions are blocked.
4. It runs in an in-memory DuckDB with external access disabled, configuration locked, a timeout and a row limit.

You get the answer, the SQL (editable and re-runnable), the result table (downloadable), and a chart.

## Folder structure

```
.
├── backend/
│   ├── app/
│   │   ├── main.py                 FastAPI app: middleware, error handlers, routers, lifespan
│   │   ├── core/                   config, logging (JSON + redaction), security (JWT/argon2), dependencies, errors, container,
│   │   │                           access (document ACL scopes), crypto (Fernet), metrics (Prometheus), telemetry (OpenTelemetry)
│   │   ├── api/                    auth (+ Google OIDC), documents, chat (JSON + SSE, suggestions, feedback, export), search & graph,
│   │   │                           graph_admin (curation), datasets, connectors, evaluation, activity, demo, health (+ /metrics)
│   │   ├── models/                 SQLAlchemy models: tenant, user (+refresh tokens), document, job, conversation, message, feedback,
│   │   │                           dataset, connector, evaluation, audit
│   │   ├── schemas/                Pydantic request/response models
│   │   ├── db/                     postgres (async + sync engines), neo4j drivers & schema, redis (tenant cache, rate limiter)
│   │   ├── ingestion/              loader, parser, chunker, metadata, entity/relationship extraction, entity resolver, embedding, pipeline,
│   │   │                           page_image (draws one PDF page, in a process of its own)
│   │   ├── graph/                  schema (whitelists), queries (Cypher), repository, builder, editor (curation), cypher_validator, text2cypher
│   │   ├── datasets/               Chat with CSV: store (profiling, Parquet), planner (rules + LLM), sql_safety (validator + sandbox), service
│   │   ├── connectors/             google_drive (service-account client), sync (incremental)
│   │   ├── retrieval/              vector, graph, hybrid, reranker, retriever (facade + cache), query_parsing, hinglish, types
│   │   ├── agents/                 state, workflow (LangGraph), router (query analyzer), phrases (answers in three languages), nodes/, tools/
│   │   ├── llm/                    OpenAI-compatible and Bedrock client: structured output, streaming, timeouts, usage tracking;
│   │   │                           safety (fences untrusted text in prompts)
│   │   ├── services/               document, page_view, chat, suggestion, search, evaluation, auth, account_tokens, google_login, mailer,
│   │   │                           quotas, feedback, export, demo_setup, audit, activity
│   │   ├── workers/                celery_app (+ beat schedule), tasks (ingestion, evaluation, connector sync)
│   │   ├── scripts/                generate_samples, generate_load_test_data, reindex_embeddings, seed_demo
│   │   └── utils/                  text, tokens, ids, language
│   ├── alembic/                    migrations
│   ├── data/samples/               sample enterprise corpus (PDF, DOCX, MD, TXT)
│   ├── data/evaluation/            questions.json (38 questions)
│   ├── data/datasets/              employees.csv (Chat with CSV demo)
│   ├── tests/                      unit/, integration/, evaluation/, fakes (in-memory graph), openai_stub, google_stub
│   ├── docker/entrypoint.sh        api | worker | beat | migrate | seed
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── app.py                      entry point: login/register, home page, st.navigation
│   ├── pages/                      1_Dashboard, 2_Documents, 3_Chat, 4_Knowledge_Graph, 5_Evaluation, 6_Settings,
│   │                               7_Chat_with_CSV, 8_Users (admin), 9_Connectors (admin), 10_Activity (admin)
│   ├── components/                 ui (design layer), charts, graph (pyvis), connection, chat, citations, source_viewer, agent_status
│   ├── assets/                     logo, wordmark, favicon
│   ├── .streamlit/config.toml      theme (light + dark), upload limit
│   ├── services/api_client.py      the only way the UI talks to the backend
│   ├── utils/session.py            session-state auth helpers
│   ├── requirements.txt
│   └── Dockerfile
├── docs/images/                    screenshots used in this README
├── neo4j/                          schema.cypher, seed.cypher
├── observability/                  prometheus.yml, grafana provisioning + dashboard
├── tests/e2e/                      system tests against the running docker stack
├── docker-compose.yml
├── .env.example
├── Makefile
├── ARCHITECTURE.md                 long walk-through of the internals (in Hinglish)
├── LICENSE
└── README.md
```

## Installation

**Docker (recommended):** see [Quick start](#quick-start).

**Local development** (Python 3.11+):

```bash
docker compose up -d postgres neo4j redis      # or run them yourself; expose ports as needed
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export POSTGRES_HOST=localhost NEO4J_URI=bolt://localhost:7687 REDIS_URL=redis://localhost:6379/0 UPLOAD_DIR=/tmp/uploads
alembic upgrade head
uvicorn app.main:app --reload --port 8000
celery -A app.workers.celery_app worker -Q ingestion,evaluation,default --loglevel=INFO

cd ../frontend && pip install -r requirements.txt && API_BASE_URL=http://localhost:8000/api/v1 streamlit run app.py
```

> The compose file publishes only the backend (8000), frontend (8501) and Neo4j (7474/7687) ports. For local
> development against compose-managed Postgres/Redis, add `ports:` entries in a `docker-compose.override.yml`.

## Environment variables

All configuration is environment-based (`backend/app/core/config.py`); secrets are never logged or returned by the API.

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | – | Enables the OpenAI-compatible provider (`LLM_PROVIDER=auto`) |
| `OPENAI_BASE_URL` | – | Any OpenAI-compatible endpoint (vLLM, Ollama, Azure gateway, …) |
| `LLM_PROVIDER` / `EMBEDDING_PROVIDER` | `auto` | `openai` \| `bedrock` \| `heuristic` / `openai` \| `bedrock` \| `hashing` (`auto` follows `USE_BEDROCK`, then `OPENAI_API_KEY`) |
| `USE_BEDROCK` | `false` | `true` = the whole app (LLM + embeddings) runs on Amazon Bedrock |
| `BEDROCK_API_KEY` | – | Bedrock API key; empty = AWS credential chain (`AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`/`AWS_SESSION_TOKEN`, profile, IAM role) |
| `AWS_REGION` / `BEDROCK_ENDPOINT_URL` | `us-east-1` / – | Bedrock region · optional VPC endpoint |
| `BEDROCK_LLM_MODEL` / `BEDROCK_MAX_TOKENS` | `anthropic.claude-opus-5-5` / `16000` | Any Converse model or inference profile |
| `BEDROCK_TEMPERATURE` | – | Leave unset for Claude 5.x (sampling parameters are rejected) |
| `BEDROCK_STRUCTURED_OUTPUT` | `json_schema` | Native structured output; `function_calling` for models without it |
| `BEDROCK_EMBEDDING_MODEL` / `BEDROCK_EMBEDDING_DIMENSIONS` | `amazon.titan-embed-text-v2:0` / `1024` | Replaces `EMBEDDING_DIMENSIONS` when Bedrock embeds |
| `LLM_MODEL` / `EMBEDDING_MODEL` | `gpt-4o-mini` / `text-embedding-3-small` | Models |
| `EMBEDDING_DIMENSIONS` | `1536` | Must match the embedding model (vector index dimension) |
| `POSTGRES_HOST/PORT/DB/USER/PASSWORD` | | PostgreSQL |
| `NEO4J_URI/USERNAME/PASSWORD` | | Neo4j |
| `REDIS_URL` | `redis://redis:6379/0` | Broker, cache, rate limits |
| `JWT_SECRET_KEY` | – | ≥32 chars, enforced in `ENVIRONMENT=production` |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` / `JWT_REFRESH_TOKEN_EXPIRE_DAYS` | `30` / `7` | Token lifetimes |
| `MAX_UPLOAD_SIZE_MB` | `25` | Upload limit (streamed, aborts early) |
| `RATE_LIMIT_AUTH` / `RATE_LIMIT_CHAT` / `RATE_LIMIT_UPLOAD` | `10/minute` / `30/minute` / `10/hour` | `<n>/<second\|minute\|hour\|day>` |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `800` / `100` | Tokens |
| `TOP_K` / `RETRIEVAL_THRESHOLD` | `8` / `0.55` | Retrieval depth / evidence-grade threshold |
| `RERANKER` | `score` | `none` \| `score` \| `cross_encoder` (optional `sentence-transformers`) |
| `AGENT_MAX_RETRIES` | `3` | Query-rewrite budget |
| `CORS_ORIGINS` | `http://localhost:8501` | Comma-separated; wildcards rejected in production |
| `MAIL_BACKEND` / `MAIL_FROM` | `outbox` | Mail only carries password-reset links. `smtp` (delivers them) \| `outbox` (`.eml` files, `make mail`) \| `disabled` |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USERNAME` / `SMTP_PASSWORD` / `SMTP_STARTTLS` / `SMTP_SSL` | – / `587` | Outgoing mail server |
| `PASSWORD_RESET_TTL_MINUTES` | `30` | Reset-link lifetime (single use) |
| `RATE_LIMIT_FAIL_OPEN` | `false` | `false` = rate-limited endpoints and quota checks return 503 when Redis is down |
| `QUOTA_MAX_DOCUMENTS` / `QUOTA_MAX_DATASETS` / `QUOTA_MAX_STORAGE_MB` | `1000` / `100` / `2048` | Per-workspace storage limits (0 = unlimited) |
| `QUOTA_DAILY_QUESTIONS` / `QUOTA_DAILY_LLM_TOKENS` | `2000` / `2000000` | Per-workspace daily limits (chat + Chat-with-CSV; reset 00:00 UTC) |
| `ALLOW_SSO_DOMAIN_CLAIMS` | `true` | Let admins claim their own Google Workspace domain |
| `ANSWER_CACHE_ENABLED` / `ANSWER_CACHE_TTL_SECONDS` / `EMBEDDING_CACHE_TTL_SECONDS` | `true` / `1800` / `86400` | Redis answer & query-embedding caches |
| `EVAL_LLM_JUDGE` | `true` | Use the LLM as evaluation judge when one is configured |
| `OCR_ENABLED` / `OCR_LANGUAGE` / `OCR_DPI` | `true` / `eng` / `300` | OCR of image-only PDF pages (needs Tesseract; image build arg `INSTALL_OCR=true`) |
| `DATASET_MAX_ROWS` / `DATASET_QUERY_TIMEOUT_SECONDS` / `DATASET_RESULT_LIMIT` | | Chat-with-CSV limits |
| `ENCRYPTION_KEY` | derived from `JWT_SECRET_KEY` | Fernet key for connector credentials (set explicitly in production) |
| `CONNECTOR_SYNC_INTERVAL_MINUTES` | `60` | Scheduled Drive sync (`0` disables `celery-beat` scheduling) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | – | Enables *Sign in with Google* |
| `GOOGLE_REDIRECT_URI` | `http://localhost:8000/api/v1/auth/google/callback` | Must be registered in the Google OAuth client |
| `GOOGLE_ALLOWED_DOMAINS` | – | Comma-separated email / Workspace domains allowed to sign in (empty = any) |
| `FRONTEND_URL` / `PUBLIC_API_URL` | `http://localhost:8501` / `http://localhost:8000/api/v1` | Browser-facing URLs for the Google sign-in round trip |
| `OTEL_ENABLED` / `OTEL_EXPORTER_OTLP_ENDPOINT` | `false` / `http://jaeger:4318` | OpenTelemetry traces (OTLP/HTTP) |
| `METRICS_ENABLED` / `METRICS_TOKEN` | `true` / – | Prometheus `/metrics`; optional bearer token |
| `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` | `false` | LangChain/LangGraph traces to LangSmith (sends prompts, including document excerpts, to LangSmith; opt in deliberately) |

Switching embedding providers changes the vector dimensions. If documents are already indexed, run `make reindex` once
afterwards (see [Choose a model provider](#choose-a-model-provider)).

## Docker setup

`docker compose up --build` starts seven services with health checks and ordered startup:

| Service | Image | Health check | Depends on |
|---|---|---|---|
| `postgres` | postgres:16-alpine | `pg_isready` | – |
| `neo4j` | neo4j:5.26-community | HTTP 7474 | – |
| `redis` | redis:7-alpine (AOF on) | `redis-cli ping` | – |
| `backend` | ./backend (runs `alembic upgrade head`, then uvicorn) | `/api/v1/health/ready` (checks all 3 stores) | postgres, neo4j, redis healthy |
| `celery-worker` | ./backend (`worker` role) | `celery inspect ping` | backend healthy |
| `celery-beat` | ./backend (`beat` role) — scheduled connector syncs | schedule file present | backend healthy |
| `frontend` | ./frontend (Streamlit) | `/_stcore/health` | backend healthy |

Uploads are stored on a named volume shared by `backend` and `celery-worker`. Containers run as a non-root user.

**Observability profile:** `docker compose --profile observability up -d` adds Jaeger (http://localhost:16686),
Prometheus (http://localhost:9090) and Grafana (http://localhost:3000, dashboard *Agentic GraphRAG – Overview*:
request rate, 5xx ratio, chat p95, cache hit ratio, latency by route, turns by strategy, tokens, rewrites, ingestion
jobs, CSV queries, feedback). Set `OTEL_ENABLED=true` to send traces. Metric labels are bounded (route templates,
strategy, status), never tenant ids, users or text. The API runs Prometheus in multiprocess mode across uvicorn workers.

Behind a TLS-intercepting corporate proxy, pass its CA to the image build (mounted only during `pip install`, never
stored in a layer): `BUILD_CA_FILE=/path/to/ca.pem docker compose build`.

**No Tesseract mirror reachable?** Build with `INSTALL_OCR=false docker compose up --build`; scanned pages are then
skipped and *Settings* shows OCR as off.

## PostgreSQL setup

Schema is managed by Alembic (`0001_initial_schema.py`, `0002_features.py`, `0003_account_security.py`) and applied
automatically when the backend starts (`alembic upgrade head`; also `make migrate`). Tables: `tenants`, `users`,
`refresh_tokens`, `documents`, `ingestion_jobs`, `conversations`, `messages`, `message_feedback`, `datasets`, `connectors`,
`evaluation_runs`, `evaluation_results`, `audit_logs`, plus
LangGraph's checkpoint tables (created by `AsyncPostgresSaver.setup()`). All tenant-owned tables index `tenant_id`;
`documents` has a `(tenant_id, checksum)` unique constraint for de-duplication.

## Neo4j setup

Constraints and indexes are created idempotently at backend start-up and by every worker (`neo4j/schema.cypher`
documents the same DDL): unique ids for `Entity`/`Chunk`/`Document`, composite `(tenant_id, …)` indexes, the
`chunk_embedding_index` HNSW vector index (cosine) and full-text indexes over chunk text and entity names/aliases.
`neo4j/seed.cypher` loads the sample entity graph for a given tenant without APOC; `make seed` is the recommended path
because it runs the real pipeline (so chunks, embeddings and citations exist too).

## Redis setup

Redis is the Celery broker/result backend and stores: tenant-namespaced retrieval cache
(`tenant:{tenant_id}:v{version}:query:{namespace}:{hash}`, invalidated by bumping a per-tenant version after
ingestion/deletion), sliding-window rate limits (`ratelimit:{scope}:{identity}`) and revoked access-token ids
(`revoked:access:{jti}`, expiring with the token). Cache and rate-limit failures degrade gracefully (configurable
fail-open) instead of failing requests.

## API documentation

Interactive docs at **`/docs`** (Swagger, with descriptions and examples) and `/redoc`. Base path `/api/v1`.

| Method | Path | Description |
|---|---|---|
| POST | `/auth/register` · `/auth/login` · `/auth/refresh` · `/auth/logout` | JWT auth (rotating refresh tokens) |
| GET / POST | `/auth/me` · `/auth/users` | Current user & tenant · admin creates a user in their tenant |
| POST | `/documents/upload` | Upload (202) → Celery ingestion job |
| GET | `/documents` · `/documents/{id}` · `/documents/{id}/status` · `/documents/stats` | List, metadata, stage-by-stage progress, counts |
| POST / DELETE | `/documents/{id}/reprocess` · `/documents/{id}` | Re-ingest · delete (prunes graph) |
| GET | `/documents/{id}/file` · `/documents/{id}/passage` | The original file · the text of one cited passage |
| POST | `/documents/{id}/pages/{page}/image` | One PDF page as a PNG, with the given sentences marked |
| POST | `/chat` · `/chat/stream` | Agent answer (JSON) · Server-Sent Events |
| GET | `/chat/suggestions` | Questions that your documents can answer |
| GET / DELETE | `/chat/conversations`, `/chat/conversations/{id}/messages`, `/chat/conversations/{id}` | History & memory |
| POST | `/search` | Direct VECTOR / GRAPH / HYBRID retrieval (no agent) |
| GET | `/graph/stats` · `/graph/entities` · `/graph/entities/{id}` · `/graph/subgraph` | Graph explorer |
| GET | `/graph/path` | The shortest chains of facts between two entities |
| POST / GET | `/evaluation/run` · `/evaluation/results` · `/evaluation/dataset` | Benchmark |
| GET | `/health` · `/health/ready` · `/settings` | Probes · public (non-secret) config |
| GET / PATCH | `/auth/users` · `/auth/users/{id}` | Admin: list users · change role, groups, active |
| POST | `/auth/password/forgot` · `/auth/password/reset` | Password recovery by email (single-use link; signs out everywhere) |
| PUT · GET | `/auth/tenant/sso-domain` · `/auth/tenant/usage` | Admin: claim/release Google Workspace domain · workspace usage & limits |
| GET | `/auth/providers` · `/auth/google/login` · `/auth/google/callback` · POST `/auth/google/exchange` | Sign in with Google (OIDC + PKCE, single-use code) |
| PUT | `/documents/{id}/access` | Admin: set a document's access groups |
| GET | `/chat/conversations/{id}/export?format=markdown\|pdf` | Export a conversation |
| PUT / DELETE / GET | `/chat/messages/{id}/feedback` · `/chat/feedback` · `/chat/feedback/evaluation-questions` | 👍/👎 · admin review · export as eval items |
| POST / GET / DELETE | `/datasets/upload` · `/datasets` · `/datasets/{id}` · POST `/datasets/{id}/query` | Chat with CSV |
| POST / GET / DELETE | `/connectors` · `/connectors/{id}` · POST `/connectors/{id}/sync` | Admin: Google Drive connectors |
| PATCH / DELETE / POST | `/graph/entities/{id}` · `/graph/entities/merge` · `/graph/relationships` · `/graph/relationships/delete` · GET `/graph/schema` | Admin: graph curation |
| GET | `/activity` | Admin: who did what in the workspace, and when |
| GET | `/metrics` (root, not under `/api/v1`) | Prometheus exposition |

`POST /api/v1/chat` → `{"conversation_id": "...", "message": "Which projects use Kafka?"}` returns
`answer, sources[], retrieval_strategy, confidence` plus `graph_evidence, retrieved_chunks, trace, verification,
rewritten_query, retry_count, latency_ms, token_usage, language, documents, understood_as`. Two more fields are optional
in the request: `document_ids` (answer only from these documents) and `language` (`auto`, `en`, `hi` or `hinglish`). Each
source has the ids to open it and `quotes`, the sentences the answer rests on.

`POST /api/v1/chat/stream` emits `agent_started, query_analyzed, retrieval_started, retrieval_completed, reasoning,
token, citation, verification, completed` (and `error`).

Errors always use one envelope (no stack traces): `{"success": false, "error": {"code": "DOCUMENT_NOT_FOUND",
"message": "Document not found"}, "request_id": "..."}`. Codes include `INVALID_FILE`, `UNSUPPORTED_FILE_TYPE`,
`FILE_TOO_LARGE`, `DOCUMENT_PROCESSING_FAILED`, `LLM_TIMEOUT`, `MALFORMED_LLM_OUTPUT`, `EMBEDDING_FAILED`,
`NEO4J_UNAVAILABLE`, `POSTGRES_UNAVAILABLE`, `REDIS_UNAVAILABLE`, `CYPHER_VALIDATION_FAILED`, `RETRIEVAL_FAILED`,
`AUTHENTICATION_FAILED`, `TOKEN_EXPIRED`, `TOKEN_REVOKED`, `RATE_LIMIT_EXCEEDED` (+ `Retry-After`), `VALIDATION_ERROR`.

## Graph schema

```mermaid
graph LR
    D[Document] -->|CONTAINS| C[Chunk<br/>text · embedding · page · section]
    C -->|MENTIONS| E((Entity))
    P[Person] -->|WORKS_FOR| CO[Company]
    P -->|WORKS_ON| PR[Project]
    P -->|MANAGES| PR
    P -->|REPORTS_TO| P
    PR -->|USES| T[Technology]
    PR -->|DEPENDS_ON| PR
    DE[Department] -->|BELONGS_TO| L[Location]
    X[Any] -->|RELATED_TO| Y[Any]
```

* Entity labels: `Person, Company, Project, Technology, Department, Product, Location, Concept` (+ `:Entity`).
* Relationship types are a closed whitelist (`WORKS_FOR, WORKS_ON, MANAGES, USES, BELONGS_TO, REPORTS_TO,
  DEPENDS_ON, RELATED_TO` + structural `CONTAINS, MENTIONS`) with source/target type constraints
  (`graph/schema.py`). Relationships keep `chunk_ids`, `document_ids` and an `evidence` sentence, so every graph fact
  can be cited back to its source page.
* Entity ids are deterministic (`hash(tenant, type, canonical name)`), which makes re-ingestion idempotent.

## GraphRAG explanation

Plain vector RAG retrieves passages that *look like* the question; it cannot follow relationships spread across
documents. GraphRAG extracts entities and relationships into a graph, so multi-hop questions become traversals:

> *Which developers work on Kafka projects managed by Rahul?*

1. **Link anchors** in the tenant graph: `Rahul (Person)`, `Kafka (Technology)` (exact/alias/fuzzy matching).
2. **Relation hints** from the question: `WORKS_ON` (developers), `MANAGES`.
3. **Bridges**: entities adjacent to *all* anchors through relation types compatible with each anchor
   → `Project Alpha` (`Rahul -MANAGES-> Project Alpha -USES-> Kafka`). `Project Gamma` uses Kafka but is managed by
   Priya, so it is excluded; Amit `REPORTS_TO` Rahul is not a valid bridge edge.
4. **Bounded, hint-guided expansion** (≤ `GRAPH_MAX_HOPS`) collects `Amit -WORKS_ON-> Project Alpha`, `Neha -WORKS_ON-> Project Alpha`.
5. **Answer candidates** of the expected type (`Person`, from "developers") attached to the bridges → **Amit, Neha**.
   When the question names an intermediate kind (*"technologies used by **projects** that Priya manages"*), the
   traversal goes anchor → intermediate type → answer type.

For questions the templates cannot express, **Text2Cypher** (LLM mode) generates Cypher that is validated, tenant-scoped
and executed read-only (see [Security](#security)).

## Vector search explanation

Chunks are embedded (`OpenAIEmbeddings`, batched, dimension-checked; or offline feature hashing) and stored as a
Neo4j vector property indexed by HNSW. `similarity_search(query, tenant_id, top_k)` returns chunk, score, document,
page, section and metadata. Tenant isolation never relies on post-filtering alone: small tenants use an **exact,
tenant-scoped k-NN scan** (`vector.similarity.cosine` over `(:Chunk {tenant_id})`); large tenants use the ANN index
with adaptive over-fetching and a mandatory `tenant_id` filter. Metadata filters (document ids, filenames, page range,
section) are applied in the same query.

## Hybrid search explanation

Hybrid = **vector + BM25 keyword + graph** + metadata filtering, run concurrently and fused with weighted
**Reciprocal Rank Fusion**. Graph knowledge enters the fusion as two extra ranked lists: chunks cited as evidence by
the top graph facts, and chunks that `MENTION` linked/bridge entities — so graph reasoning directly promotes the right
passages. Results are optionally reranked (`RERANKER=score`: retrieval score + query-term overlap + graph relevance +
metadata relevance; `cross_encoder` optional), and cached per tenant.

| Question | Strategy |
|---|---|
| What is Kafka? | VECTOR |
| Who manages Project Alpha? | GRAPH |
| Which developers work on Kafka projects managed by Rahul? | HYBRID |
| How is Redis used in Project Alpha? (explanation + relationship) | HYBRID |
| Tell me something not contained in the documents. | → insufficient-evidence answer |

## Agent workflow

```mermaid
flowchart TD
    S([START]) --> A[analyze_query<br/>intent · entities · relations · temporal · answer type · coreference]
    A -->|route_retrieval| R{strategy}
    R -->|VECTOR| V[vector_search]
    R -->|GRAPH| G[graph_search]
    R -->|HYBRID| H[hybrid_search]
    R -->|DIRECT small talk| GEN
    V & G & H --> GR[grade_context]
    GR -->|sufficient| GEN[generate_answer]
    GR -->|insufficient & retries < 3| RW[rewrite_query<br/>reformulate + escalate strategy]
    RW --> R
    GR -->|retries exhausted| GEN
    GEN --> VER[verify_answer]
    VER -->|failed, first time| GEN
    VER --> F[finalize<br/>memory · data minimisation]
    F --> E([END])
```

**Query analyzer / router** (`agents/router.py`). Produces a validated `QueryAnalysis`. With an LLM it uses a
structured classifier — but it skips the call for trivially classifiable questions (small talk, plain definitions), and
the decision is always **grounded in the graph**: candidate entities are linked against Neo4j first, and a `GRAPH` route
with no linked entity is upgraded to `HYBRID`; `DIRECT` is only allowed for small talk.

**Languages.** Your documents, the graph and all searches stay in English. A Hindi or Hinglish question is first put into
English: by the model, or in offline mode by a phrase book of common question forms (`retrieval/hinglish.py`). The answer
is then written in the language of the question, or in the one you chose. The app shows the English question, so you can
see how yours was understood.

**Chosen documents.** Limiting a question to some documents uses the permission filter: for this one question, every other
document counts as hidden. So the choice holds in every search, tool and cache, and it can never show more than you are
allowed to see. Relationships added by hand are left out, because no document states them.

**Tools** (`agents/tools/`): `vector_search_tool`, `graph_search_tool`, `hybrid_search_tool`, `document_search_tool`.
Each validates input (Pydantic args schema), takes the tenant **from the runnable config set by the server — never
from model-controlled arguments**, applies a timeout, returns structured `ToolOutput`, and logs execution.

**Evidence grading** combines entity coverage, coverage of the question's *information terms* (what is being asked
beyond entity names — e.g. "budget" in *"What is the budget of Project Beta?"*), retrieval scores and graph signals.
Clear passes/fails cost no LLM call; only the ambiguous band is sent to the LLM grader.

**Query rewriting** reformulates (canonical entity names, keywords) and escalates strategy
(e.g. VECTOR → HYBRID → GRAPH). Loops are bounded twice: `AGENT_MAX_RETRIES=3` in the routing function and LangGraph's
`recursion_limit`.

**Generation** sees only the question and numbered evidence (graph facts + passages + source metadata) and must cite
`[n]` for every claim, or emit an insufficient-evidence sentinel. **Verification** checks claim support against the cited
evidence, citation validity, relevance and confidence (LLM verifier + deterministic checks). On failure it regenerates
once with a stricter prompt, then falls back to the insufficient-evidence answer.

### LangGraph explanation

* `StateGraph(AgentState)` with nine nodes and conditional edges (`agents/workflow.py`).
* **Checkpointing**: `AsyncPostgresSaver` (pooled psycopg) with thread id `"{tenant_id}:{conversation_id}"`; runs use
  `durability="exit"` so only the final state of each turn is persisted, and `finalize` clears bulky evidence
  (chunks, facts) before it is saved — memory keeps recent turns and *focus entities* only.
* **Conversation memory**: focus entities (answer bridges, linked entities, answer candidates) let follow-ups such as
  *"What technologies does **that project** use?"* resolve to *Project Alpha*.
* **Streaming**: nodes publish progress with `get_stream_writer()`; the chat service consumes
  `astream(stream_mode=["updates", "custom"])` and forwards SSE events; LLM answers stream token by token.

## Streamlit explanation

The UI (`frontend/`) contains no business logic: every action goes through `services/api_client.py` (typed methods,
consistent `APIError`, transparent token refresh, SSE parsing). Tokens live only in server-side `st.session_state`
(never URLs or browser storage); `st.navigation` exposes protected pages only after login.

| Page | What it shows |
|---|---|
| Login / Register | Creates a tenant workspace or logs in |
| Dashboard | Total/processed/processing/failed documents, entities, relationships, chunks, conversations, charts, recent activity |
| Documents | Multi-file upload, live ingestion stepper (Parsing → … → Completed), status filter, a clickable table with a detail card (view, download, metadata, reprocess, delete, access) |
| Chat | `st.chat_message`/`st.chat_input`, suggested questions on an empty chat, choice of documents and answer language, live agent status (`st.status`), streamed tokens, answer with numbered sources that open the document, strategy / confidence / latency chips, and one evidence panel (sources with quotes, graph facts, retrieved chunks, agent trace) |
| Knowledge Graph | Interactive pyvis/vis.js graph coloured by entity type with a legend (self-contained, sandboxed `data:` iframe), entity search, focus and depth controls, details, neighbours, relationships, source documents; a second view shows how two entities are connected |
| Evaluation | Run benchmarks; accuracy, faithfulness, context relevance, recall, latency, tokens; per-system and per-category charts |
| Chat with CSV | Upload CSVs, column profile + preview, ask questions, see answer, chart, table and the SQL; edit & re-run SQL |
| Settings | Effective non-secret configuration, feature flags and service health |
| Users & groups *(admin)* | Users, roles, access groups, activation; answer-feedback review and export |
| Connectors *(admin)* | Connect Google Drive folders, sync now, last-sync statistics, remove |
| Activity *(admin)* | Who did what and when, with filters for the kind, the person and the time |

The login page shows **Sign in with Google** when it is configured. The Chat page adds 👍/👎 per answer and
Markdown/PDF export. Documents accept access groups on upload (admins can change them later). The Knowledge Graph page
has a **Curate** panel for admins.

**Look and feel.** The theme lives in `frontend/.streamlit/config.toml`, in a light and a dark variant. An
**Auto / Light / Dark** switch (sidebar, or the top-right corner of the sign-in page) lets each person choose; *Auto*
follows the device and the choice is remembered in a browser cookie (`ui_theme`). It flips the whole UI at once
without a reload. That relies on Streamlit 1.64 internals (keep the version pinned) and on inline scripts being allowed
by any proxy in front of the app; *Auto* overrides nothing, so it is always safe.
`components/ui.py` is the shared design layer (page setup, chips, empty states, KPI tiles, the ingestion stepper,
usage meters) and `components/charts.py` draws the charts with one fixed colour per system. Status is never shown by
colour alone (always an icon and a word), and destructive actions (delete document, dataset, chat or connector) ask in
a modal that names the item. After changing anything in `frontend/components/`, restart the Streamlit server; page
files reload on their own.

## Evaluation

`backend/data/evaluation/questions.json` — **38 questions** over the sample corpus in six categories: simple factual (6),
semantic (5), graph relationship (9), multi-hop (8), hybrid (5), unanswerable (5). Three systems are compared:

* **Vector RAG** — single-shot vector retrieval + grounded generation.
* **GraphRAG** — single-shot graph retrieval + grounded generation.
* **Agentic GraphRAG** — the full agent.

Metrics per question (stored in `evaluation_results`): correctness (expected-keyword recall; for unanswerable
questions, whether the system abstained), faithfulness (claim support), context relevance, retrieval recall, latency
and token usage; plus routing accuracy for the agent. Run from the UI, `POST /api/v1/evaluation/run`, or `make eval`.

Results from the Docker stack (offline heuristic provider, executed by the Celery worker):

| System | Accuracy | Faithfulness | Context relevance | Retrieval recall | Avg latency | Routing accuracy |
|---|---|---|---|---|---|---|
| Vector RAG | 0.706 | 1.00 | 0.454 | 1.00 | 22 ms | – |
| GraphRAG | 0.583 | 1.00 | 0.571 | 0.829 | 44 ms | – |
| **Agentic GraphRAG** | **1.000** | **1.00** | 0.562 | **1.00** | 69 ms | **1.00** |

| Category | Vector RAG | GraphRAG | Agentic |
|---|---|---|---|
| simple factual | 1.00 | 0.00 | 1.00 |
| semantic | 1.00 | 0.00 | 1.00 |
| graph relationship | 0.89 | 1.00 | 1.00 |
| multi-hop | 0.50 | 1.00 | 1.00 |
| hybrid | 0.57 | 0.63 | 1.00 |
| unanswerable | 0.20 | 0.40 | 1.00 |

**Read these numbers honestly**: the offline extraction/routing heuristics were developed against this same sample
corpus and question set, so the agentic score is an in-sample upper bound that demonstrates the *mechanisms*
(routing, multi-hop traversal, grading-driven abstention), not generalisation. Measure with your own corpus and an
LLM before drawing conclusions. Token usage is 0 in offline mode; with an LLM it is captured from the API's usage
metadata. The baselines' low unanswerable scores show why grading + abstention matter: without them, systems answer
"What is the budget of Project Beta?" with whatever passage looks closest.

## Testing

```bash
cd backend && pytest                       # unit + agent + evaluation; integration when services are reachable
docker compose exec backend python -m pytest   # same suite inside the container against the compose services
pytest tests/e2e                           # (repo root) system tests against the running stack
```

| Suite | Count | Covers |
|---|---|---|
| `backend/tests/unit` | 319 | JWT/argon2/config/redaction, parsing (all 4 formats), upload validation, chunking, entity & relationship extraction, LLM-output validation, entity resolution, Cypher validation (25 attack queries), routing, coreference, grading, verification, RRF/reranking, tenant cache, rate limiter, vector/graph/hybrid retrieval, **agent tests** (VECTOR, GRAPH, HYBRID, multi-hop, unanswerable, query requiring rewrite, retry bound, memory, streaming events, tenant isolation), Hindi and Hinglish, suggested questions, drawing and marking PDF pages, OpenAI-compatible path |
| `backend/tests/evaluation` | 3 | Dataset coverage, scoring rules, benchmark thresholds (agent ≥ baselines, 100% abstention on unanswerables) |
| `backend/tests/integration` | 58 | Real PostgreSQL/Neo4j/Redis: auth flow incl. refresh-token reuse detection and logout revocation, error envelope & headers, ingestion stages, graph API, search strategies, chat, memory, SSE, tenant isolation, graph pruning on delete, evaluation run, rate limiting (429 + Retry-After), repository isolation, read-only Text2Cypher, opening sources, answers from chosen documents, connections, activity log |
| `tests/e2e` | 12 | The §64 flow against `docker compose`: real Celery ingestion of PDF/DOCX/MD/TXT, chunks/entities/relationships/embeddings, VECTOR/GRAPH/HYBRID answers with citations, abstention, memory, SSE, tenant isolation, frontend health, worker-executed evaluation, opening a source, Hinglish, connections, activity log |

Unit/agent tests run the **real** ingestion pipeline, retrievers and LangGraph agent over an in-memory implementation of
the graph repository (`tests/fakes.py`), so they are fast and need no services. The OpenAI-compatible path
(`ChatOpenAI` structured output + streaming, `OpenAIEmbeddings`) is exercised against a local OpenAI-compatible stub
server (`tests/openai_stub.py`).

`dev-v1` adds tests for document ACLs (agent, search, graph, cache, Cypher), OCR and table chunking, Chat with CSV
(SQL validator attack cases, planner, sandbox), LLM-judge and LLM error mapping, embedding cache, feedback/export,
graph curation (incl. survival across re-ingestion), the Google Drive connector and Google sign-in (against local fake
Google servers that verify the RS256 assertion, PKCE and ID-token checks), agent tracing, and `/metrics`.

Latest run: **380 passed** (unit + evaluation + integration against PostgreSQL/Neo4j/Redis), **12 passed** end-to-end
against the Docker stack.

## Security

* **Passwords**: Argon2 (pwdlib); constant-time path for unknown users; password policy. Plain text is never stored.
* **JWT**: HS256 pinned (no `alg` switching / `none`), issuer + required claims, typed tokens (access vs refresh);
  refresh tokens are single-use, stored hashed, rotated, and **re-use revokes the whole token family**; logout revokes
  the access token (Redis denylist until expiry) and the refresh token.
* **Tenant isolation**: `tenant_id` comes only from the verified token (re-checked against the DB user). PostgreSQL
  queries filter on it (another tenant's id yields 404, not 403); every Cypher query matches `tenant_id`; labels and
  relationship types are interpolated only from whitelists; vector search is tenant-scoped; cache keys and checkpoint
  thread ids embed the tenant; agent tools read the tenant from server config, not from model output.
* **LLM-generated Cypher is never trusted**: string literals masked; comments, multiple statements, backticks,
  `CALL`/procedures/APOC, subqueries, every write/DDL/admin keyword rejected; labels/types checked against the schema;
  variable-length paths bounded; **`tenant_id: $tenant_id` injected into every node pattern** (patterns that cannot be
  rewritten are rejected); `LIMIT` enforced; executed in a READ transaction with a timeout; rows containing foreign-tenant
  nodes dropped.
* **LLM output validation**: entities/relationships are validated item by item; unknown types, forbidden characters,
  invented endpoints and type-constraint violations are dropped.
* **Uploads**: extension + content-type + magic-byte checks, UTF-8 checks, zip-bomb guard for DOCX, streamed size limit,
  sanitised filenames, server-generated storage paths, path-traversal guard.
* **API hardening**: rate limiting (auth per IP; chat/upload per user), strict CORS (no wildcard in production),
  security headers (CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, HSTS on HTTPS), no stack traces in responses.
* **Logging**: structured JSON with request/tenant/user ids; passwords, API keys, JWTs and bearer tokens are redacted;
  document text is never logged (questions are truncated).
* **UI**: tokens only in server-side session state; graph tooltips HTML-escaped and rendered in an opaque-origin iframe.
* **Secrets**: environment-only, `.env` git-ignored, production config validation refuses weak JWT secrets.
* **Document ACLs**: the caller's denied-document set is computed per request and injected into every graph read;
  reads without a scope fail closed. Free text that could come from a hidden document (evidence, descriptions, aliases)
  is withheld. Answer-cache keys include the permission fingerprint.
* **Opening a document**: the original file, a page or a passage is only sent to people who can see the document; everyone
  else gets the same 404 as for an unknown id. PDF pages are drawn by a separate, short-lived process with time and memory
  limits and without the API's secrets, because an uploaded file is not trusted. Files are always sent as attachments, and
  downloads are logged. The sentences to mark travel in the request body, so they do not end up in access logs.
* **Activity log**: admin-only and limited to the own workspace. It never contains questions or answers.
* **Chat with CSV**: LLM-written SQL is never trusted. It is parsed into DuckDB's AST and must be a single `SELECT` over
  `data` with no table functions or blocked functions. It runs in a sandbox (no external access, locked config,
  timeout, row cap).
* **Connectors**: service-account keys are Fernet-encrypted at rest, never returned by the API or logged; folder
  access is verified before saving. The token address inside an uploaded key is ignored, so a key cannot make the server
  send requests anywhere but to the configured Google addresses.
* **Google sign-in**: state, nonce and PKCE stored server-side (single use, 10 min); ID token signature checked against
  Google's JWKS with audience, issuer, expiry, nonce and `email_verified`; tokens never travel in URLs (single-use
  2-minute code instead); optional domain allow-list.
* **Graph curation**: admin-only, schema-validated, one transaction per edit, audited.
* **Account security**:
  * Sign-up and login have no email step: nothing is sent when an account is created. Signing up does not prove the
    mailbox, so the address stays unverified until a password reset or a Google sign-in proves it.
  * "Forgot password" sends a single-use, 30-minute link and gives the same response whether or not the account
    exists.
  * A password reset signs the account out everywhere. Every access and refresh token issued before it is
    rejected.
  * Reset tokens are stored only as hashes in Redis.
* **No pre-account hijacking**: Google sign-in links only to an account whose email ownership is already proven (by a
  password-reset link or an earlier Google sign-in). Someone who registers (or, as another workspace's admin, creates)
  an account with your address can't capture your Google identity.
* **Workspace domains** are never claimed automatically. An admin claims one explicitly, and only after signing in
  with a Google Workspace account of that domain. Public mail domains are refused, a domain belongs to one workspace,
  and people joining through it become members.
* **Destructive actions**: only the uploader or an admin can delete or reprocess a document or dataset.
  Connector-synced documents are admin-only. Seeing a file is never enough to destroy it.
* **Prompt-injection hardening**:
  * Retrieved passages, graph evidence, CSV cells and extraction input are fenced as untrusted data.
  * Fake fence tags inside the content are neutralised.
  * Every prompt that receives such content says never to follow instructions inside it.
  * The verification step and citations still check every answer.
* **Abuse & cost limits**: rate limits fail closed when Redis is down. Per-workspace quotas cover documents,
  datasets, storage, daily questions and daily AI tokens. `GET /auth/tenant/usage` and the Settings page show them.

## Scaling

The design targets 10k+ users, millions of chunks and high chat concurrency:

* **FastAPI** — stateless; scale horizontally behind a load balancer (`API_WORKERS` per container). All per-user state
  lives in Postgres/Redis/Neo4j; SSE works per connection.
* **Celery** — scale workers independently per queue (`ingestion`, `evaluation`); `acks_late` + idempotent tasks make
  scaling and crashes safe; LLM extraction runs with bounded concurrency inside a task.
* **Redis** — Sentinel/Cluster or a managed service; separate broker and cache instances at scale.
* **PostgreSQL** — pooled connections (SQLAlchemy + psycopg pool for checkpoints), tenant-leading indexes, read
  replicas for history/dashboards, partition `messages`/`audit_logs` by time.
* **Neo4j** — composite `(tenant_id, …)` indexes keep traversals tenant-local; ANN with tenant filtering for large tenants;
  for very large estates use Neo4j Enterprise/Aura clustering with read replicas (reads use `RoutingControl.READ`),
  or database-per-tenant for strict physical isolation.
* **LLM calls** — skipped when deterministic signals are decisive (routing, grading); semaphores bound concurrency;
  timeouts + retries; cache retrieval per tenant; use a smaller model for classification/grading and a stronger one for
  generation.
* **Embeddings** — batched requests (`EMBEDDING_BATCH_SIZE`), done once per chunk at ingestion, dimension-checked.

## Deployment

* Build the two images (`backend`, `frontend`) in CI; run `backend` with role `api` (runs migrations) or `migrate` as
  a separate job, and `worker` for Celery.
* Provide secrets via the platform's secret store; set `ENVIRONMENT=production` (enforces strong JWT secret, no CORS
  wildcard). Terminate TLS at the ingress (HSTS is emitted for HTTPS).
* Use managed PostgreSQL/Redis and Neo4j Aura/Enterprise; back up Postgres and Neo4j; persist the uploads volume (or
  swap `FileStorage` for object storage).
* Probe `/api/v1/health` (liveness) and `/api/v1/health/ready` (readiness).

## Known limitations

* **Offline provider**: rule-based extraction recognises common enterprise phrasings and a technology gazetteer; it is
  far less general than LLM extraction, and hashing embeddings are lexical rather than semantic. Use an LLM for real data.
* The LLM paths are verified end-to-end against local stubs (OpenAI-compatible, and Bedrock Converse /
  ConverseStream / InvokeModel driven through the real `langchain-aws` + `botocore` clients), not against live
  hosted models in this repository's CI (no keys available); evaluate prompt quality with your models and data.
* Evaluation results above are in-sample (see [Evaluation](#evaluation)); the offline provider scores keyword-based
  correctness (the LLM judge needs an LLM).
* Deleted entities/relationships come back if a document that states them is re-processed (renames, merges and manual
  relationships do persist).
* The Google Drive connector uses service accounts (folder sharing), not per-user OAuth; Drive permissions are not
  mirrored into access groups automatically.
* **Hindi and Hinglish** are for questions and answers; the documents are expected to be in English. Offline mode
  understands only common, simple question forms, with names in Latin letters ("Project Alpha ko kaun manage karta hai?").
  *Chat with CSV* was not extended: ask in English there.
* OCR quality depends on scan quality and the Tesseract language packs installed. On a scanned page the cited sentence
  cannot be marked, so it is quoted above the page instead.
* DOCX page numbers are not available (python-docx has no layout), so a Word citation names the section and opens the
  passage, not a page.
* Uploads are stored on a shared volume; multi-node deployments should use object storage.
* Neo4j Community has no role-based access control or multi-database; tenant isolation is enforced in the application.
* Password sign-up does not verify the email address, so anyone can register an address they don't own. Such an
  account blocks Google sign-in for that address until the real owner uses "Forgot password" (which proves the
  mailbox and takes the account over). The squatter can't hijack the account.
* The access-token denylist fails open if Redis is unavailable (bounded by the 30-minute access-token lifetime);
  refresh tokens are always checked in PostgreSQL.
* Database queries are not part of the traces: the OpenTelemetry package for SQLAlchemy does not support the pinned
  SQLAlchemy 2.1 yet.

## Future improvements

* A larger, held-out benchmark; regression tracking per release.
* Community detection / graph summaries (Microsoft-style GraphRAG global search) for corpus-level questions.
* Incremental re-ingestion with chunk diffing; object storage + virus scanning for uploads.
* Layout-aware DOCX pagination; Excel workbooks in Chat with CSV; joins across datasets.
* Per-tenant quotas and usage billing; SAML/other OIDC providers; mirroring Drive sharing into access groups.
* More connectors (SharePoint, Confluence, Notion, S3).
* Cross-encoder reranking as a separate GPU-backed service.

---

## License

Released under the [MIT License](LICENSE).

**Topics:** `graphrag` `rag` `knowledge-graph` `langgraph` `langchain` `neo4j` `fastapi` `streamlit` `llm`
`ai-agent` `amazon-bedrock` `openai` `multi-tenant` `text-to-sql` `python`
