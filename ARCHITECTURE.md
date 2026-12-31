# Agentic GraphRAG: application andar se kaise kaam karti hai

> Ye file project ko **deep mein samjhane** ke liye hai: app mein kya-kya ho raha hai, kaun si service (container) kya kaam karti hai, data kahan rehta hai, aur chalane ke liye kaunsi external cheezein (OpenAI key wagairah) chahiye.
>
> Language Hinglish hai, taaki samajhna asan ho. Technical words English mein hi rakhe hain, taaki code, logs aur API ke naamon se match karein. Koi shabd mushkil lage to pehle neeche wala **"Sabse aasaan bhasha mein"** section padho, aur [Glossary](#23-glossary) dekho.
>
> Ye file code padhkar likhi gayi hai (branch `dev-v1`, 2026-12-23; aakhri update 2026-12-31). Ports, defaults aur thresholds [`backend/app/core/config.py`](backend/app/core/config.py) aur [`docker-compose.yml`](docker-compose.yml) se liye gaye hain. Code badle to ye file bhi update karni padegi.

## 30 second mein

- App documents (PDF, DOCX, TXT, MD) padhkar ek **Neo4j knowledge graph aur vector index** banati hai. Phir ek **LangGraph agent** sawaalon ka jawab **citations ke saath** deta hai.
- Agar evidence kaafi nahi hai to agent guess nahi karta. Wo bolta hai: *"I don't have enough information in the uploaded knowledge base to answer this reliably."*
- Chalne ke liye **7 containers** chahiye: `postgres`, `neo4j`, `redis`, `backend`, `celery-worker`, `celery-beat`, `frontend`. Teen aur optional hain: `jaeger`, `prometheus`, `grafana`.
- **Koi bhi external key mandatory nahi hai.** OpenAI ya Bedrock ki key ho to jawab behtar milte hain. Na ho to app offline "heuristic" mode mein poori chalti hai. Detail: [section 3](#3-external-access-aur-keys).

## Sabse aasaan bhasha mein (pehle ye padho)

Socho ek **badi library** hai. Aap usme apni company ke documents jama karte ho, aur ek **smart librarian** se sawaal poochte ho. Ye app wahi library hai.

**1. Documents jama karna (upload)**

1. Aap PDF, Word ya text file upload karte ho.
2. App file ko chhote-chhote tukdon (**chunks**) mein kaat deti hai.
3. Har tukde mein se "kaun, kya, kiska" nikalti hai. Jaise: *Amit, Rahul ko report karta hai*, *Amit Kafka use karta hai*. Ye sab ek **map (knowledge graph)** mein jud jaata hai.
4. Har tukde ko ek "matlab ka number-code" (**embedding**) bhi milta hai, taaki baad mein "milte-julte matlab wala text" dhoondha ja sake.

**2. Sawaal poochna**

1. Aap sawaal likhte ho: *"Who reports to Rahul?"*
2. Librarian (**agent**) pehle sochta hai: ye sawaal "rishton" ka hai, to map dekhna chahiye. Ya ye "matlab samjhane" ka hai, to tukde dhoondhne chahiye. Ya dono.
3. Wo saboot (**evidence**) jama karta hai aur khud check karta hai: "kya ye kaafi hai?" Kaafi na ho to sawaal ko doosre tareeke se likhkar dobara dhoondhta hai (max 3 baar).
4. Jawab likhta hai aur **har baat ke saath source (citation)** deta hai: kaunsi file, kaunsa page.
5. Likhne ke baad apna jawab khud verify karta hai. Saboot na mile to **guess nahi karta**, seedha bolta hai: *"I don't have enough information..."*

**3. Kaun sa "kaam karne wala" kya karta hai** (ye 7 containers hain, detail [section 2](#2-services-aur-unka-kaam) mein)

| Service | Aasaan bhasha mein | Kya karti hai |
|---|---|---|
| `frontend` | **Reception / counter** | Wo screen jahan aap click karte ho aur chat karte ho |
| `backend` | **Manager** | Har request leta hai, check karta hai aap kaun ho, aur sahi kaam ko aage bhejta hai. Chat ka agent bhi yahin chalta hai |
| `postgres` | **Register / diary** | Users, documents ki list, chat history, kaam ka status |
| `neo4j` | **Map aur shelf** | Knowledge graph (cheezein aur unke rishte), documents ke tukde aur unke number-codes |
| `redis` | **Notice board aur line** | Kaam ki line (queue), jaldi yaad rakhne wala cache, "itni tez mat karo" ki speed limit, roz ki limit ki ginti |
| `celery-worker` | **Peeche ka mazdoor** | Bhaari kaam: document padhna, graph banana, evaluation, Drive sync. Isse chat slow nahi hoti |
| `celery-beat` | **Alarm clock** | Har ghante yaad dilata hai: "Drive sync karo" |
| OpenAI / Bedrock (optional) | **Bahar ka expert dimaag** | Bhasha samajhne aur jawab likhne mein behtar. Na ho to app apne rules se kaam chala leti hai |

**4. Chalane ke liye kya chahiye:** sirf Docker. Koi key zaroori nahi. OpenAI ki key lagane se jawab behtar hote hain, par app uske bina bhi chalti hai ([section 3](#3-external-access-aur-keys)).

## Index

1. [App ek nazar mein](#1-app-ek-nazar-mein)
2. [Services aur unka kaam](#2-services-aur-unka-kaam)
3. [External access aur keys](#3-external-access-aur-keys)
4. [Data kahan rehta hai](#4-data-kahan-rehta-hai)
5. [Ek request ka safar](#5-ek-request-ka-safar)
6. [Users, tenants aur permissions](#6-users-tenants-aur-permissions)
7. [Document ingestion](#7-document-ingestion)
8. [Neo4j graph ka structure](#8-neo4j-graph-ka-structure)
9. [Retrieval](#9-retrieval)
10. [Agent ka kaam](#10-agent-ka-kaam)
11. [LLM layer aur providers](#11-llm-layer-aur-providers)
12. [Chat with CSV](#12-chat-with-csv)
13. [Connectors](#13-connectors)
14. [Evaluation](#14-evaluation)
15. [Graph curation](#15-graph-curation)
16. [Cache, rate limit, quota aur observability](#16-cache-rate-limit-quota-aur-observability)
17. [Frontend pages](#17-frontend-pages)
18. [Postgres tables](#18-postgres-tables)
19. [Code ka map](#19-code-ka-map)
20. [Commands aur tests](#20-commands-aur-tests)
21. [Do poore examples](#21-do-poore-examples)
22. [Dhyan dene wali baatein](#22-dhyan-dene-wali-baatein)
23. [Glossary](#23-glossary)

---

## 1. App ek nazar mein

### 1.1 Ye app kya hai

Ye ek enterprise **knowledge assistant** hai. Aap documents upload karte ho. App unhe padhkar do cheezein banati hai:

1. **Vector index**: documents ke chhote tukde (**chunks**) aur unke **embeddings** (numbers jo text ka matlab pakadte hain). Isse "meaning se milta-julta text" dhoondha jaata hai. Example: *"Kafka kya hai?"*
2. **Knowledge graph**: documents se nikle **entities** (Person, Project, Technology...) aur unke beech ke **relationships** (`Rahul -MANAGES-> Project Alpha`). Isse "kaun kis se juda hai" jaise sawaal solve hote hain. Example: *"Rahul ke projects par kaun kaam karta hai?"*

Jab aap sawaal puchte ho, ek **agent** decide karta hai ki vector se dhoondhna hai, graph se, ya dono se. Phir wo evidence ko **grade** karta hai (kaafi hai ya nahi), jawab banata hai citations ke saath, aur jawab ko **verify** karta hai. Kamzor evidence par wo query rewrite karke dobara try karta hai (max 3 baar).

### 1.2 Teen bade kaam

```
 1. INGEST (document -> knowledge)    2. ASK (sawaal -> jawab)                3. MANAGE
 ---------------------------------    -------------------------------------   ---------------------------
 PDF / DOCX / TXT / MD                "Who manages Project Alpha?"            users, roles, groups
   | parse (+ OCR)                      | analyze query, strategy chuno         document permissions
   | chunks banao                       | retrieve: vector / graph / hybrid     connectors (Google Drive)
   | entities + relations nikalo        | evidence grade, kamzor to rewrite     graph curation (edit/merge)
   | duplicates resolve karo            | answer + citations generate           evaluation (quality measure)
   | embeddings banao                   | answer verify                         Chat with CSV (analytics)
   v                                    v
 Neo4j (graph + vectors)              jawab, ya "not enough information"
```

### 1.3 Features

| Feature | Kya hota hai | UI page | API prefix (`/api/v1/...`) |
|---|---|---|---|
| Sign-up / login | Email + password. Naya sign-up **naya workspace (tenant)** banata hai aur pehla user **admin** hota hai | Login/Register ([`frontend/app.py`](frontend/app.py)) | `/auth` |
| Sign in with Google | OIDC + PKCE. Button tabhi dikhta hai jab `GOOGLE_CLIENT_ID` aur `GOOGLE_CLIENT_SECRET` set hon | `app.py` | `/auth/google/*` |
| Forgot password | Email mein reset link, link se naya password | `app.py` | `/auth/password/*` |
| Dashboard | Document, graph aur conversation counts, recent activity | `1_Dashboard` | `/documents/stats`, `/graph/stats`, `/chat/conversations` |
| Documents | Upload, ingestion progress, document dekhna aur download, reprocess, delete, access groups | `2_Documents` | `/documents` |
| Chat | English, Hindi ya Hinglish mein sawaal, streaming jawab, source par click se document khulna, sirf chune hue documents se jawab, sawaal ke suggestions, agent trace, 👍/👎, export (Markdown/PDF) | `3_Chat` | `/chat` |
| Knowledge Graph | Graph explore karna, do cheezon ka connection dekhna; admin ke liye rename/merge/delete | `4_Knowledge_Graph` | `/graph` |
| Evaluation | Vector RAG vs GraphRAG vs Agentic ka comparison | `5_Evaluation` | `/evaluation` |
| Settings | Effective (non-secret) config, service health, workspace usage | `6_Settings` | `/settings`, `/health`, `/auth/tenant/usage` |
| Chat with CSV | CSV upload karke analytics sawaal (SQL se) | `7_Chat_with_CSV` | `/datasets` |
| Users (admin) | Users, roles, groups, answer feedback, SSO domain | `8_Users` | `/auth/users`, `/chat/feedback` |
| Connectors (admin) | Google Drive folder ko knowledge base se sync | `9_Connectors` | `/connectors` |
| Activity (admin) | Kisne kab login, upload, download, badlaav ya delete kiya | `10_Activity` | `/activity` |

> **Email OTP / email verification is project se hata diya gaya hai.** Sign-up aur login par koi mail nahi jaati. Mail sirf **password-reset link** ke liye use hoti hai.

### 1.4 Technology stack

| Layer | Technology | Kyun use hui |
|---|---|---|
| API | FastAPI, Python 3.11, Pydantic v2 | Async API, validation, auto OpenAPI docs (`/docs`) |
| Background jobs | Celery, broker = Redis | Bhaari kaam (parsing, OCR, bahut saari LLM calls) API se alag worker mein |
| Agent | LangGraph + LangChain | Sawaal ka multi-step workflow (loops, retries, checkpoints) |
| Graph DB + vector index | Neo4j 5.26 Community | Graph, HNSW vector index aur full-text index ek hi jagah |
| Relational DB | PostgreSQL 16, SQLAlchemy 2, Alembic | Users, documents, jobs, chats, audit, LangGraph checkpoints |
| Cache, limits, queue | Redis 7 | Celery queue, cache, rate limit, quota counters, token denylist |
| Frontend | Streamlit | Python mein hi multi-page UI |
| CSV analytics | DuckDB, Parquet | Sandboxed SQL, bina alag DB server ke |
| LLM / embeddings | OpenAI-compatible, Amazon Bedrock, ya offline heuristic | Provider ek switch se badalta hai |
| Observability | Prometheus, Grafana, Jaeger (OpenTelemetry), LangSmith (optional) | Metrics, traces, dashboards |

### 1.5 Do chalne ke modes

| | **LLM mode** | **Offline (heuristic) mode** |
|---|---|---|
| Kab | `OPENAI_API_KEY` set ho, ya `USE_BEDROCK=true` | Dono nahi hain (default) |
| Entity extraction | Har chunk par ek structured LLM call | Rule-based (gazetteers, patterns, table structure) |
| Query routing | Rules + LLM classifier | Sirf rules |
| Jawab | LLM, evidence se, citations ke saath | Extractive: evidence ke sentences aur graph facts |
| Embeddings | Semantic (OpenAI ya Titan) | Feature hashing (lexical, offline) |
| Kharcha | Paid API calls | Zero |

App dono modes mein poori chalti hai. Offline mode demo aur testing ke liye bahut kaam ka hai, par jawab ki quality LLM mode se kam hoti hai.

---

## 2. Services aur unka kaam

### 2.1 Topology

```
                         Browser
                            |
                            v
                  +---------------------+
                  | frontend  :8501     |   Streamlit UI (sirf API se baat karta hai)
                  +----------+----------+
                             | HTTP  http://backend:8000/api/v1
                             v
                  +---------------------+      +-------------------------------+
                  | backend   :8000     |----->| External LLM (optional)       |
                  | FastAPI + agent     |      | OpenAI / Bedrock / compatible |
                  +--+-------+-------+--+      +-------------------------------+
                     |       |       |
        +------------+       |       +-------------+
        v                    v                     v
 +--------------+    +---------------+     +----------------+
 | postgres     |    | neo4j         |     | redis          |
 | users, docs, |    | graph, chunks |     | queue, cache,  |
 | jobs, chats, |    | embeddings,   |     | rate limits,   |
 | checkpoints  |    | indexes       |     | quotas, denylist|
 +------^-------+    +-------^-------+     +--------^-------+
        |                    |                      | jobs aate hain
        |                    |                      |
        +--------------------+---- celery-worker ----+----> External LLM (optional)
                                       ^
                                       | schedule (har ghante)
                                  celery-beat
```

### 2.2 Har service ka kaam

| Service | Image / build | Host port | Kaam | Kispe depend | Volume |
|---|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` | nahi (sirf internal) | Saara relational data aur LangGraph checkpoints | koi nahi | `postgres-data` |
| `neo4j` | `neo4j:5.26-community` | 7474 (browser), 7687 (bolt) | Knowledge graph, chunk text, embeddings, vector aur full-text indexes. Heap 512m se 1G, pagecache 512m | koi nahi | `neo4j-data`, `./neo4j` (read-only, manual scripts) |
| `redis` | `redis:7-alpine` | nahi (sirf internal) | Celery queue, cache, rate limit, quota counters, token denylist, Google login state. AOF persistence ON | koi nahi | `redis-data` |
| `backend` | [`backend/Dockerfile`](backend/Dockerfile), command `api` | 8000 | Poori REST API, agent ka chalna, SSE streaming, Celery jobs enqueue karna | postgres, neo4j, redis (healthy) | `uploads`, `mail` |
| `celery-worker` | wahi backend code, command `worker` | nahi | Background tasks chalata hai: ingestion, evaluation, connector sync | backend (healthy) | `uploads` |
| `celery-beat` | wahi backend code, command `beat` | nahi | Sirf "ghadi": har `CONNECTOR_SYNC_INTERVAL_MINUTES` (default 60) par `sync_all_connectors` queue mein daalta hai. Khud koi kaam nahi karta | backend (healthy) | nahi |
| `frontend` | [`frontend/Dockerfile`](frontend/Dockerfile) | 8501 | Streamlit UI. Database ko seedha nahi chhoota, sirf backend API se baat karta hai | backend (healthy) | nahi |
| `jaeger` | `jaegertracing/all-in-one:1.62.0` | 16686 | Distributed traces dekhne ki UI (OTLP port 4318) | koi nahi | nahi |
| `prometheus` | `prom/prometheus:v2.55.1` | 9090 | `backend:8000/metrics` scrape karke metrics store karta hai | koi nahi | nahi |
| `grafana` | `grafana/grafana:11.3.0` | 3000 | Dashboard "Agentic GraphRAG – Overview" | prometheus | nahi |

Last teen services **optional** hain aur sirf is command se chalti hain: `docker compose --profile observability up -d`.

Sirf `backend`, `frontend` aur `neo4j` host par ports publish karte hain. `postgres` aur `redis` bahar se directly reachable nahi hain.

### 2.3 Kuch design baatein

- **Ek code, teen role.** `backend`, `celery-worker` aur `celery-beat` ka code ek hi hai ([`backend/`](backend)). Fark sirf command ka hai. Entrypoint [`backend/docker/entrypoint.sh`](backend/docker/entrypoint.sh) role dekhkar chalata hai: `api` (migrations phir uvicorn, default 2 workers), `worker` (Celery queues `ingestion,evaluation,default`, concurrency default 2), `beat`, `migrate`, `seed`.
- **API aur worker alag kyun.** PDF parsing, OCR aur har chunk par LLM call bahut dheeme hote hain. Agar ye API ke andar chalte to chat atak jaata. Ab upload turant `202 Accepted` deta hai aur kaam worker karta hai.
- **Redis `noeviction`.** Redis memory bhar jaaye to wo purani keys delete nahi karta, writes fail karta hai. Isse Celery queue ya token denylist ka data chupke se gayab nahi hota.
- **Startup order.** Pehle `postgres`, `neo4j`, `redis` healthy hote hain. Phir `backend` start hota hai aur **khud `alembic upgrade head` chalata hai** (Postgres tables). Uske healthy hone ke baad `celery-worker`, `celery-beat` aur `frontend` start hote hain. Backend ka healthcheck `/api/v1/health/ready` hai, jo Postgres, Neo4j aur Redis teeno check karta hai.
- **Backend startup mein kya hota hai** ([`backend/app/main.py`](backend/app/main.py) ka `lifespan`):
  1. Postgres engine, Neo4j driver, Redis client init.
  2. `ensure_schema`: Neo4j constraints aur indexes (vector index ki dimension current embedding provider se).
  3. LangGraph ka Postgres **checkpointer** (agar start na ho paye to in-memory fallback).
  4. `build_container`: saare components ek jagah jodta hai ([`backend/app/core/container.py`](backend/app/core/container.py)).
- **Kaun kisse baat karta hai** (browser ko Google login ke liye backend tak seedha pahunchna padta hai, isliye `PUBLIC_API_URL` alag se hai):

| Kaun | Kisse | Kyun |
|---|---|---|
| Browser | `frontend:8501` | UI |
| Browser | `backend:8000` (sirf "Sign in with Google") | Google redirect flow |
| `frontend` | `backend` (`API_BASE_URL`) | Har data operation |
| `backend` | `postgres`, `neo4j`, `redis` | Data, retrieval, cache |
| `backend`, `celery-worker` | External LLM (optional) | Agent, extraction |
| `prometheus` | `backend:8000/metrics` | Metrics scrape |
| `backend`, `celery-worker` | `jaeger:4318` (agar `OTEL_ENABLED=true`) | Traces |

---

## 3. External access aur keys

### 3.1 Seedha jawab

**Koi bhi external key ya account mandatory nahi hai.** Postgres, Neo4j aur Redis aapke apne machine par Docker mein chalte hain. Internet sirf **build/pull ke time** chahiye (Docker images, pip, apt). Uske baad app bina kisi API key ke offline mode mein poori chalti hai ([section 1.5](#15-do-chalne-ke-modes)).

Jo cheezein **optional** hain (aur jinke bina bhi app chalti hai):

| Feature | External cheez | `.env` variables | Na ho to kya hota hai |
|---|---|---|---|
| **Behtar jawab, extraction, routing (OpenAI)** | OpenAI API key, ya koi OpenAI-compatible server (vLLM, Ollama, Azure gateway) | `OPENAI_API_KEY`, optional `OPENAI_BASE_URL`, `LLM_MODEL` (default `gpt-4o-mini`), `EMBEDDING_MODEL` (default `text-embedding-3-small`, 1536 dims) | Offline heuristic mode |
| **Behtar jawab (Amazon Bedrock)** | Bedrock API key, ya AWS credentials / IAM role | `USE_BEDROCK=true`, `BEDROCK_API_KEY` ya `AWS_ACCESS_KEY_ID` + `AWS_SECRET_ACCESS_KEY` (+ `AWS_SESSION_TOKEN`), `AWS_REGION` (default `us-east-1`), `BEDROCK_LLM_MODEL` (default `anthropic.claude-opus-5-5`), `BEDROCK_EMBEDDING_MODEL` (default Titan v2, 1024 dims) | Offline heuristic mode |
| **Sign in with Google** | Google Cloud OAuth client (Web application) | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` (default `http://localhost:8000/api/v1/auth/google/callback`, wahi Google console mein register karna hoga), `FRONTEND_URL`, optional `GOOGLE_ALLOWED_DOMAINS` | Button nahi dikhta. Email + password login chalta hai |
| **Google Drive connector** | Google Cloud **service account** ki JSON key. Drive folder us service account ke email ke saath share hona chahiye | Env mein nahi. Connectors page par paste karte ho. DB mein Fernet se encrypted rehti hai | Feature use nahi hota |
| **Password-reset email** | SMTP server | `MAIL_BACKEND=smtp`, `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM` | Default `outbox`: mail `.eml` file banti hai (`mail` volume), `make mail` se dekh sakte ho. User ko asli email nahi milti |
| **LangSmith tracing** | LangSmith API key | `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | Band. **Dhyan:** on karne par prompts aur document content LangSmith ko jaata hai |
| **Traces aur dashboards** | Koi external nahi, Jaeger/Prometheus/Grafana local containers hain | `OTEL_ENABLED`, `--profile observability` | Band |
| **Cross-encoder reranker** | HuggingFace se model download (internet) | `RERANKER=cross_encoder` aur `sentence-transformers` package alag se install karna padega (requirements mein nahi hai) | Default `score` reranker chalta hai. Package na ho to bhi `score` par fallback |

Build ke time ek aur cheez: `tiktoken` ka tokenizer vocabulary download hoti hai (cache `/opt/tiktoken`). Download fail ho to app token count ka approximation use karti hai. Streamlit ka usage-stats reporting band hai.

### 3.2 OpenAI key lagane ka sahi tareeka

1. `.env` mein **variable ke naam ke saath** likho: `OPENAI_API_KEY=sk-...`. Sirf key akeli line mein likhne se kaam nahi chalta, kyunki app naam se value padhti hai.
2. `docker compose up -d` chalao, taaki containers nayi env ke saath dobara bane.
3. Agar documents pehle offline mode mein ingest ho chuke hain to `make reindex` chalao. Ye chunks ko naye embeddings se dobara embed karta hai. Graph, entities aur relationships nahi chhoote aur LLM calls nahi lagti.
4. Check karo: Settings page (ya `GET /api/v1/settings`) mein `llm_provider: openai` aur `embedding_provider: openai` dikhna chahiye.
5. `.env` gitignored hai. Key ko kabhi commit, screenshot, chat ya log mein mat daalo.

Agar `USE_BEDROCK=true` aur `OPENAI_API_KEY` dono set hon to **Bedrock jeetta hai** (`resolved_llm_provider` pehle Bedrock check karta hai).

### 3.3 Provider badalne par `make reindex` kyun

Neo4j vector index ki dimension fixed hoti hai. OpenAI embeddings 1536 dims ke hain, Bedrock Titan v2 ke 1024. Isliye provider badalne par [`backend/app/scripts/reindex_embeddings.py`](backend/app/scripts/reindex_embeddings.py) index ko drop karke naye dimension se banata hai aur sab chunks dobara embed karta hai. Offline se OpenAI par jaane par dimension wahi 1536 rehti hai, par vectors ka matlab badal jaata hai (lexical se semantic), isliye tab bhi reindex chahiye.

### 3.4 Kharcha (sirf LLM mode mein)

- **Ingestion:** har chunk par 1 structured LLM call. Bade document mein bahut saari calls. Kabhi-kabhi entity resolution ka ek yes/no tie-break bhi.
- **Chat:** analyze (small talk aur definition par skip), grade (sirf ambiguous band mein), generate (streaming), verify. Weak evidence par rewrite aur regenerate ki extra calls.
- **Roknewale guardrails:** `QUOTA_DAILY_LLM_TOKENS` (2,000,000 per workspace per din), `QUOTA_DAILY_QUESTIONS` (2000), `RATE_LIMIT_CHAT` (30/minute per user), `LLM_MAX_CONCURRENCY` (4 parallel calls), answer cache (wahi pehla sawaal dobara aaye to LLM call nahi) aur query-embedding cache.
- **Evaluation run** bhi tokens kharch karta hai, aur har user chala sakta hai (admin hona zaroori nahi).

### 3.5 Production mein kya badalna hai

| Variable | Kyun | Rule |
|---|---|---|
| `ENVIRONMENT=production` | Strict validations on hoti hain | |
| `JWT_SECRET_KEY` | Tokens sign hote hain | Kam se kam 32 chars aur `change-me` se shuru nahi. Warna backend **start hi nahi hota** |
| `CORS_ORIGINS` | Kaunse browser origins allowed | `*` allowed nahi |
| `POSTGRES_PASSWORD`, `NEO4J_PASSWORD` | Databases | `.env.example` mein placeholders hain (`change-me-...`), badlo |
| `ENCRYPTION_KEY` | Connector credentials ki Fernet key | Khud set karo. Khali ho to `JWT_SECRET_KEY` se banti hai, aur JWT secret badalte hi purani encrypted credentials padhi nahi jaayengi |
| `GRAFANA_ADMIN_PASSWORD` | Grafana (agar observability on hai) | Variable set na ho to compose ka fallback `admin/admin` hai, aur `.env.example` mein placeholder hai. Dono hi production ke liye kamzor hain, badlo |
| `METRICS_TOKEN` | `/metrics` par bearer token | Optional, par network level par bhi restrict karo |
| `MAIL_BACKEND=smtp` + `SMTP_*` | Reset emails asli mein jaayein | SMTP ke bina reset link sirf file mein banta hai |

### 3.6 Network: kaun bahar jaata hai

| Kaun | Kahan | Kab |
|---|---|---|
| `backend`, `celery-worker` | `api.openai.com` (ya `OPENAI_BASE_URL`) | OpenAI mode |
| `backend`, `celery-worker` | `bedrock-runtime.<AWS_REGION>.amazonaws.com` | Bedrock mode |
| `backend` | `accounts.google.com`, `oauth2.googleapis.com`, `www.googleapis.com` | Google sign-in (login redirect, token exchange, signing keys) |
| `celery-worker` | `oauth2.googleapis.com`, `www.googleapis.com/drive/v3` | Drive sync |
| `backend` | Aapka SMTP host | Reset email |
| `backend`, `celery-worker` | LangSmith | `LANGSMITH_TRACING=true` |
| Docker build | Image registries, PyPI, Debian apt (Tesseract OCR), tiktoken vocabulary | Sirf build/pull |

---

## 4. Data kahan rehta hai

| Data | Kahan | Note |
|---|---|---|
| Tenants, users, roles, groups | Postgres `tenants`, `users` | Password sirf **Argon2 hash** (Google-only account mein khali) |
| Refresh tokens | Postgres `refresh_tokens` | Token ka sirf `jti` hash, token khud nahi |
| Logout ho chuke access tokens | Redis `revoked:access:{jti}` | Token ki expiry tak |
| Document metadata, status, counts | Postgres `documents` | `(tenant_id, checksum)` unique: same file dobara upload nahi hoti |
| Ingestion progress | Postgres `ingestion_jobs` | Stage, progress %, stage history, stats |
| Original uploaded file | `uploads` volume: `/data/uploads/{tenant_id}/{document_id}.{ext}` | Backend aur worker dono mount karte hain |
| Chunk text, page, section, embedding | Neo4j `:Chunk` | Vector index isi par |
| Entities aur relationships | Neo4j `:Entity` aur relationships | Evidence text aur `chunk_ids` ke saath |
| Conversations, messages | Postgres | Message mein strategy, confidence, sources, trace |
| Agent ki memory (LangGraph checkpoint) | Postgres checkpoint tables | Thread id: `{tenant_id}:{conversation_id}` |
| Answer ratings (👍/👎) | Postgres `message_feedback` | |
| CSV datasets | Postgres `datasets` (metadata aur column profile) aur Parquet file `uploads` volume mein | |
| Connector config aur credentials | Postgres `connectors` | Credentials Fernet se encrypted, API kabhi wapas nahi deti |
| Evaluation runs aur results | Postgres | |
| Audit trail | Postgres `audit_logs` | |
| Dev emails | `mail` volume (`/data/mail`, `.eml`) | `make mail` |
| Cache, rate-limit counters, daily quota counters | Redis | AOF persistence on |
| Celery queue aur results | Redis | |
| Prometheus metrics ka data | Prometheus container | Compose mein volume nahi, restart par chala jaata hai |

**Backup:** zaroori volumes teen hain: `postgres-data`, `neo4j-data`, `uploads`. `make clean` stack ke saath **saare volumes delete** kar deta hai.

---

## 5. Ek request ka safar

### 5.1 Har API call par kya hota hai

```
Browser/Streamlit ──► backend :8000
   1. RequestContextMiddleware   request id (X-Request-ID), security headers, metrics, access log
   2. CORS                       sirf CORS_ORIGINS wale browsers
   3. Router  /api/v1/...        auth, documents, chat, search, graph, datasets, connectors, evaluation, health
   4. Dependencies               JWT verify -> denylist check -> user active? -> tenant match -> rate limit
   5. Access scope               kaun se documents ye user dekh nahi sakta (AccessScope)
   6. Service layer              business logic (Postgres / Neo4j / Redis / LLM)
   7. Response  ya  error envelope
```

Detail ([`backend/app/main.py`](backend/app/main.py), [`backend/app/core/dependencies.py`](backend/app/core/dependencies.py)):

- **Request id:** client ka `X-Request-ID` (max 64 chars, alphanumeric) use hota hai, warna naya banta hai. Logs, error response aur header mein wahi id aati hai, taaki ek request ko end-to-end trace kar sako.
- **Security headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, API paths par strict `Content-Security-Policy` aur `Cache-Control: no-store`, aur HTTPS par HSTS.
- **Auth check:** Bearer JWT ki signature aur expiry, phir Redis denylist (`revoked:access:{jti}`), phir user `is_active` aur token ka tenant user ke tenant se match karna. Password reset ke baad `sessions_revoked_at` se purane tokens bhi reject hote hain.
- **Rate limit:** Redis sliding window. Auth endpoints par per IP, chat aur upload par per user. Limits: auth `10/minute`, chat `30/minute`, upload `10/hour`, baaki `120/minute`.
- **Metrics:** har request `graphrag_http_requests_total` counter aur latency histogram mein jaati hai (route template ke saath, raw ids ke bina).

### 5.2 Error ka format

Har error ek hi shape mein aata hai:

```json
{ "success": false, "error": { "code": "NOT_FOUND", "message": "..." }, "request_id": "..." }
```

Known failures typed `AppError` hote hain ([`backend/app/core/errors.py`](backend/app/core/errors.py)), har ek ka fixed code aur HTTP status hai. Koi unexpected exception aaye to client ko generic `INTERNAL_ERROR` milta hai, andar ki detail sirf logs mein rehti hai.

| Code | HTTP | Matlab |
|---|---|---|
| `VALIDATION_ERROR` | 422 | Request galat hai |
| `AUTHENTICATION_FAILED` | 401 | Token ya password galat |
| `FORBIDDEN` | 403 | Permission nahi |
| `NOT_FOUND`, `CONFLICT` | 404, 409 | Nahi mila, ya pehle se hai |
| `RATE_LIMIT_EXCEEDED` | 429 | Bahut tez requests (`Retry-After` header ke saath) |
| `QUOTA_EXCEEDED` | 403 | Workspace ki limit poori |
| `INVALID_FILE`, `UNSUPPORTED_FILE_TYPE`, `FILE_TOO_LARGE` | 400, 415, 413 | Upload ki problem |
| `LLM_TIMEOUT`, `MALFORMED_LLM_OUTPUT`, `LLM_UNAVAILABLE` | 504, 502, 503 | LLM ki problem |
| `RETRIEVAL_FAILED`, `EMBEDDING_FAILED` | 502 | Search ya embedding fail |
| `NEO4J_UNAVAILABLE`, `POSTGRES_UNAVAILABLE`, `REDIS_UNAVAILABLE` | 503 | Dependency down |

Kuch jagah specific code bhi milte hain (jaise `DATASET_NOT_FOUND`, `NOT_OWNER`, `ACCESS_SCOPE_MISSING`, `ACCOUNT_EXISTS_UNVERIFIED`).

### 5.3 API groups

Saare paths `/api/v1` ke neeche hain. Interactive docs `http://localhost:8000/docs` par.

| Group | Endpoints | Kaun |
|---|---|---|
| **auth** `/auth` | `register`, `login`, `refresh`, `logout`, `me`, `providers` (public), `google/login`, `google/callback`, `google/exchange`, `password/forgot`, `password/reset`, `tenant/usage` | Public ya logged-in |
| | `users` (POST, GET, PATCH `/{id}`), `tenant/sso-domain` (PUT) | **Admin** |
| **documents** `/documents` | `upload`, list, `stats`, `/{id}`, `/{id}/status`, `/{id}/file`, `/{id}/passage`, `/{id}/pages/{page}/image` (POST), `/{id}/reprocess`, DELETE `/{id}` | Logged-in. Reprocess aur delete: uploader ya admin |
| | `/{id}/access` (PUT) | **Admin** |
| **chat** `/chat` | `""` (blocking), `stream` (SSE), `suggestions`, `conversations`, `conversations/{id}/messages`, `conversations/{id}/export`, DELETE conversation, `messages/{id}/feedback` (PUT/DELETE) | Logged-in |
| | `feedback`, `feedback/evaluation-questions` | **Admin** |
| **search aur graph** | `POST /search`, `GET /graph/stats`, `GET /graph/entities`, `GET /graph/entities/{id}`, `GET /graph/subgraph`, `GET /graph/path` | Logged-in |
| **graph curation** `/graph` | `schema`, PATCH/DELETE `entities/{id}`, `entities/merge`, `relationships`, `relationships/delete` | **Admin** |
| **datasets** `/datasets` | `upload`, list, `/{id}`, `/{id}/query`, DELETE | Logged-in |
| **connectors** `/connectors` | create, list, `/{id}`, `/{id}/sync`, DELETE | **Admin** |
| **evaluation** `/evaluation` | `run`, `results`, `dataset` | Logged-in |
| **activity** `/activity` | list (`category`, `user_id`, `since`) | **Admin** |
| **health** | `/health` (liveness), `/health/ready` (Postgres+Neo4j+Redis), `/settings` (logged-in, non-secret config) | Public / logged-in |
| `/metrics` | Prometheus scrape (`/api/v1` ke bahar) | Optional bearer `METRICS_TOKEN` |

---

## 6. Users, tenants aur permissions

### 6.1 Tenant = workspace

- **Register** karne par naya **tenant** banta hai aur registering user uska **admin**. Baaki users admin `POST /auth/users` se jodta hai (email, password, role, groups).
- Har row aur graph node par `tenant_id` hota hai. Ek tenant ka data doosre ko kabhi nahi dikhna chahiye. Ye kai layers par enforce hota hai:
  - Postgres queries `tenant_id` se filter hoti hain.
  - Neo4j ki har query `tenant_id` parameter leti hai (`_require_tenant`). Text2Cypher ki query mein validator khud `tenant_id` inject karta hai.
  - Redis cache keys mein tenant id hota hai.
  - Agent tools tenant id **server ke set kiye config se** lete hain, model ke arguments se kabhi nahi.
- Neo4j **Community** edition mein ek hi database hota hai, to tenant isolation database level par nahi, **application level** par hai. Isliye graph ki har query ka tenant-scoped hona zaroori hai ([`backend/app/graph/repository.py`](backend/app/graph/repository.py)).

### 6.2 Roles

| Kaam | member | admin |
|---|---|---|
| Documents upload karna, sawaal puchna | Haan (sirf wo documents jo visible hain) | Haan (sab documents) |
| Document delete ya reprocess | Sirf apne upload kiye hue | Sab. Connector se aaye documents sirf admin badal sakta hai |
| Document ka access group set karna | Upload ke time, sirf apne groups tak | Koi bhi, kabhi bhi |
| Users, roles, groups manage karna | Nahi | Haan |
| Connectors, graph curation | Nahi | Haan |
| Feedback list aur export | Nahi (sirf apni rating) | Haan |
| Activity log dekhna | Nahi | Haan (sirf apne workspace ka) |
| Google Workspace domain claim | Nahi | Haan |

### 6.3 Document-level permissions (access groups)

- Document, dataset aur connector par `access_groups` hota hai. **Khali = poore tenant ko dikhta hai.** Warna sirf un users ko jinke groups mein se kam se kam ek match kare. Admin sab dekhta hai.
- Group ka naam: lowercase `a-z`, `0-9`, `-`, `_`, max 40 chars.
- Har request par [`backend/app/core/access.py`](backend/app/core/access.py) ek `AccessScope` banata hai: wo documents ki list jo user **nahi** dekh sakta. Ye ambient context mein set hota hai aur knowledge graph ke saare reads ispar chalte hain. Chunk ids `chk_{document_uuid_hex}_{5-digit index}` format ke hote hain, isliye denied documents ke chunks prefix se filter ho jaate hain.
- **Fail closed:** scope ke bina koi KB read hua to `ACCESS_SCOPE_MISSING` error aata hai, "sab dikha do" nahi.
- Cache keys mein scope ka `fingerprint` hota hai, to alag-alag permission wale users ka cached result kabhi mix nahi hota.
- Agent mein `denied_document_ids` runnable config ke saath jaata hai aur har node `scoped()` wrapper se wahi scope dobara apply karta hai.
- **"Sirf in documents se jawab do"** bhi yahi mechanism use karta hai (`limit_to_documents`): us ek sawaal ke liye baaki saare documents "denied" maan liye jaate hain. Isliye chunks, graph facts, tools aur cache sab apne-aap choice maante hain, aur choice kabhi permission se zyada nahi dikha sakti. `documents_only=True` haath se jode gaye relationships ko bhi bahar rakhta hai, kyunki wo kisi document mein likhe nahi hain.

### 6.4 Login aur session

```
register / login ──► access JWT (30 min, HS256, jti)  +  refresh token (7 din)
      |
      | har API call:  Authorization: Bearer <access>
      v
 access expire ho gaya?  frontend khud POST /auth/refresh karta hai (ek baar retry)
      |
      v
 refresh = ROTATION: purana refresh token single-use. Naya pair milta hai.
           Purana token dobara use hua? -> poori token family revoke (chori ka shak)
 logout  = access jti Redis denylist mein (expiry tak) + refresh revoke
 password reset = sessions_revoked_at = abhi  ->  usse pehle ke saare tokens invalid
```

Passwords **Argon2** se hash hote hain. Frontend tokens ko sirf Streamlit ke server-side session state mein rakhta hai (URL, query params ya browser storage mein nahi).

### 6.5 Sign in with Google (OIDC + PKCE)

1. "Sign in with Google" button browser ko seedha backend ke `/auth/google/login` par bhejta hai. Backend `state`, PKCE verifier aur `nonce` Redis mein rakhkar Google ko redirect karta hai.
2. Google `/auth/google/callback` par wapas aata hai. Backend state check karta hai, code exchange karta hai, aur ID token verify karta hai (Google ki JWKS se signature, audience, issuer, expiry, nonce, aur `email_verified`).
3. **User kaun banega:**
   - Pehle se `google_sub` wala user hai: login.
   - Warna *verified* email wala existing user hai: Google identity us account se link.
   - Warna us Google Workspace domain ko kisi admin ne claim kiya hua hai: user us workspace mein **member** banta hai.
   - Warna naya workspace banta hai aur user uska admin.
4. Backend browser ko frontend par bhejta hai ek **chhote, single-use code** ke saath. Tokens URL mein kabhi nahi aate.
5. Frontend `POST /auth/google/exchange` se code ke badle JWTs leta hai.

`GOOGLE_ALLOWED_DOMAINS` se allowed domains limit kar sakte ho. Domains kabhi apne-aap claim nahi hote, sirf admin explicitly claim karta hai.

**Ek zaroori nuance:** password se sign-up karne par email *verify nahi hoti* (`email_verified=False`), kyunki ab verification flow hi nahi hai. Aise account ko Google identity automatically link nahi hoti (pre-account hijacking se bachne ke liye). User ko `ACCOUNT_EXISTS_UNVERIFIED` message milta hai: pehle **Forgot password** se mailbox prove karo, phir Google se sign in karo.

### 6.6 Forgot password

1. `POST /auth/password/forgot` email leta hai aur `202 Accepted` deta hai.
2. Mail mein link jaata hai: `FRONTEND_URL/?reset_token=...` (token ki validity `PASSWORD_RESET_TTL_MINUTES`, default 30).
3. Frontend `reset_token` dekhkar "Choose a new password" form dikhata hai, jo `POST /auth/password/reset` ko call karta hai.
4. Reset hone par naya password set hota hai, `sessions_revoked_at` update hota hai (purane tokens invalid), aur `email_verified=True` ho jaata hai (kyunki mailbox prove ho gaya).

Mail ka kaam [`backend/app/services/mailer.py`](backend/app/services/mailer.py) karta hai: `smtp` (asli bhejna), `outbox` (`.eml` file, development), ya `disabled`.

---

## 7. Document ingestion

Document upload se knowledge graph tak ka poora safar. Pehla hissa **API** (`backend`) mein hota hai aur tez hai. Doosra hissa **Celery worker** mein hota hai aur dheema hai.

### 7.1 Upload (backend, turant)

```
POST /documents/upload  (multipart: file + optional access_groups)
  1. Rate limit: 10/hour per user
  2. Member sirf apne groups tak restrict kar sakta hai
  3. read_limited: MAX_UPLOAD_SIZE_MB (25) se zyada hote hi padhna band
  4. validate_upload: safe filename, extension (pdf/docx/txt/md), content-type match,
                      file signature (magic bytes), size, sha256 checksum
  5. Quota check: max documents (1000), storage (2048 MB, documents + datasets)
  6. Duplicate? (same tenant + same checksum)  ->  409 DOCUMENT_ALREADY_EXISTS
  7. File atomically save: /data/uploads/{tenant_id}/{document_id}.{ext}   (tmp + fsync + rename)
  8. DB: documents(PENDING) + ingestion_jobs(QUEUED) + audit log
  9. Celery queue "ingestion" mein job (task id = job id)
 10. 202 Accepted  ->  UI GET /documents/{id}/status se progress poll karta hai
```

Queue (Redis) down ho to job `FAILED` (`QUEUE_UNAVAILABLE`) mark hota hai aur API `503` deti hai. File path kabhi user ke input se nahi banta.

### 7.2 Worker pipeline

Code: [`backend/app/ingestion/pipeline.py`](backend/app/ingestion/pipeline.py), task: [`backend/app/workers/tasks.py`](backend/app/workers/tasks.py). Har stage par job ka `stage`, `progress` aur `stage_history` Postgres mein update hota hai.

| # | Stage (progress %) | Kya hota hai |
|---|---|---|
| 1 | `PARSING` (10) | File load. **PDF:** PyMuPDF se text aur tables. Jis page par `OCR_MIN_PAGE_CHARS` (25) se kam text ho, use scanned maankar **Tesseract OCR** (`OCR_LANGUAGE=eng`, `OCR_DPI=300`) se padha jaata hai. **DOCX:** python-docx (headings = sections, tables). **TXT/MD:** plain ya markdown headings. Har block ke saath page aur section info rehti hai, isi se citation mein "page 3, section X" aata hai |
| 2 | `CLEANING` (15) | Text saaf, khali blocks drop. Document metadata: title, page count, sections, word/token count, top keywords |
| 3 | `CHUNKING` (20) | **TokenChunker**: 800 tokens ke chunks, 100 overlap, sentences ko todta nahi. **Tables atomic** hain: ek table = ek chunk (row kabhi nahi tootti). Table 800 tokens se bada ho to rows ke hisaab se split, har part mein header repeat. Chunk id: `chk_{document_uuid_hex}_{index}`, index 5 digit ka (jaise `_00003`) |
| 4-5 | `EXTRACTING_ENTITIES` (30), `EXTRACTING_RELATIONSHIPS` (50) | Ek hi joint pass. **LLM mode:** har chunk par 1 structured LLM call (parallel, max `LLM_MAX_CONCURRENCY`=4). **Offline mode:** rule-based extractor (gazetteers, typed patterns, aur Markdown table se relations) |
| 6 | `RESOLVING_ENTITIES` (60) | Duplicates ek entity mein merge ([7.3](#73-entity-resolution-duplicates-kaise-merge-hote-hain)) |
| 7 | `BUILDING_GRAPH` (85) | Purana version hatao (`reset_document`), phir Neo4j mein Document, Chunk, Entity, MENTIONS aur relationships likho. Orphan entities saaf |
| 8 | `EMBEDDING` (70) | Chunks ko batches (`EMBEDDING_BATCH_SIZE`=64) mein embed karna. Embedding text = `"{doc title} / {section}\n{chunk text}"`, taaki chunk apne context ke saath embed ho |
| 9 | `INDEXING` (95) | Embeddings Chunk nodes par set; HNSW vector index unhe utha leta hai |
| - | `COMPLETED` (100) | Document status `COMPLETED`, counts save (chunks, entities, relationships), job stats mein har stage ka time. **Tenant cache invalidate** (naya knowledge aaya, purane cached jawab ab nahi dikhenge) |

Note: `EMBEDDING` ka number (70) `BUILDING_GRAPH` (85) se chhota hai, par code mein embedding graph banne ke **baad** chalti hai. To progress bar 85 se 70 par wapas aa sakti hai. Ye sirf display ki baat hai, data par koi asar nahi.

**Extraction ki safety** ([`backend/app/ingestion/relationship_extractor.py`](backend/app/ingestion/relationship_extractor.py)):
- LLM ka output **untrusted** maana jaata hai. Pydantic se har item validate hota hai; galat item chupke drop hota hai, poora job fail nahi hota.
- Sirf 8 entity types aur 8 relationship types allowed hain ([section 8](#8-neo4j-graph-ka-structure)).
- Relationship tabhi valid hai jab (source type, target type) ka jodi schema ke constraints mein ho, **aur** dono endpoints usi chunk ke validated entities hon. Yaani LLM relationship ke zariye naya node invent nahi kar sakta.
- Chunk ka text prompt mein `<untrusted_data>` fence ke andar jaata hai (prompt injection se bachav, [section 11.4](#114-prompt-injection-se-bachav)).

### 7.3 Entity resolution: duplicates kaise merge hote hain

"Apache Kafka", "Kafka" aur "kafka platform" ek hi cheez hai. [`backend/app/ingestion/entity_resolver.py`](backend/app/ingestion/entity_resolver.py) sasti se mehngi taraf ye ladder chalata hai:

1. **Normalisation:** casefold, punctuation hatana, alias table, type-wise prefix/suffix hatana (`Apache Kafka` aur `kafka platform` dono `kafka` ban jaate hain).
2. **Exact match** canonical key par, pehle isi document ke andar, phir tenant ke maujooda graph ke against.
3. **Fuzzy / semantic similarity:** string similarity aur embedding cosine mein se jo zyada ho. `ENTITY_SIMILARITY_THRESHOLD` (0.90) se upar ho to merge.
4. **LLM yes/no:** sirf tab jab similarity ambiguous band (0.80 se 0.90, `ENTITY_LLM_RESOLUTION_BAND`) mein ho. Saaf haan ya saaf na par LLM call nahi lagti.

Entity ids deterministic hain, isliye doosre document mein wahi entity aaye to **wahi node** milta hai. Isi se alag-alag documents ka knowledge ek graph mein jud jaata hai.

### 7.4 Fail hone par kya hota hai

| Situation | Kya hota hai |
|---|---|
| **Transient error** (Neo4j/service down, session expire, embedding fail, connection error) | Celery **3 baar retry** karta hai, `2**(retries+2)` second ke wait ke saath (4s, 8s, 16s). Job mein `error_code=RETRYING`. Phir bhi fail to `SERVICE_UNAVAILABLE` |
| **Known error** (`AppError`, jaise "Document produced no chunks") | Seedha `FAILED`, us error ka code aur message |
| **Koi aur exception** | `FAILED`, code `DOCUMENT_PROCESSING_FAILED`. Detail sirf logs mein |
| **Worker beech mein crash** | `acks_late` aur `task_reject_on_worker_lost` ki wajah se message dobara deliver hota hai. Safe hai kyunki pipeline **idempotent** hai (har run `reset_document` se shuru) |
| **Bahut lamba task** | Soft limit 25 min, hard limit 30 min |

- **Reprocess** (`POST /documents/{id}/reprocess`, uploader ya admin): naya job, wahi pipeline. Purana graph data us document ka replace hota hai; **admin ki manual edits bachi rehti hain** (`keep_curated=True`).
- **Delete:** pehle Neo4j se graph data, phir stored file, phir Postgres row, phir cache invalidate. Graph pehle isliye ki Neo4j down ho to relational state na bigde.
- **Statuses:** Document `PENDING` -> `PROCESSING` -> `COMPLETED` ya `FAILED`. Job `QUEUED` -> `RUNNING` -> `COMPLETED` ya `FAILED`, saath mein `attempts` counter.

### 7.5 Celery queues

| Queue | Kaun se tasks | Kaun inhe uthata hai |
|---|---|---|
| `ingestion` | `ingest_document`, `sync_connector` | `celery-worker` (`-Q ingestion,evaluation,default`) |
| `evaluation` | `run_evaluation` | `celery-worker` |
| `default` | `sync_all_connectors` (beat se) | `celery-worker` |

Settings: JSON serialization, `worker_prefetch_multiplier=1` (lambe tasks ke liye fair dispatch), results 24 ghante tak Redis mein.

---

## 8. Neo4j graph ka structure

Schema ka single source of truth [`backend/app/graph/schema.py`](backend/app/graph/schema.py) hai.

### 8.1 Nodes aur relationships

```
(:Document {id, tenant_id, filename, title, file_type})
      |
      | CONTAINS
      v
(:Chunk {id, tenant_id, document_id, chunk_index, text, token_count, page_number, section,
         source_filename, document_title, embedding[ ]})
      |
      | MENTIONS
      v
(:Entity:Person|Company|Project|Technology|Department|Product|Location|Concept
        {id, tenant_id, name, type, description, normalized_name, aliases_text})
      |
      | WORKS_FOR / WORKS_ON / MANAGES / USES / BELONGS_TO / REPORTS_TO / DEPENDS_ON / RELATED_TO
      v
(:Entity)      relationship properties: chunk_ids[ ], document_ids[ ], evidence (text)
```

Har semantic relationship ke saath **evidence** (kis sentence se mila) aur `chunk_ids` jude hote hain. Isi se graph fact ko citation milti hai.

### 8.2 Relationship types aur constraints

Ye sirf 8 types allowed hain (baaki do structural hain: `CONTAINS`, `MENTIONS`). Neo4j mein label/relationship type parameter nahi ban sakte, isliye jo code inhe query mein daalta hai wo `safe_rel_type` aur `safe_entity_label` se guzarta hai, jo sirf whitelist se value deta hai.

| Relationship | Source type | Target type |
|---|---|---|
| `WORKS_FOR` | Person | Company, Department |
| `WORKS_ON` | Person, Department, Company | Project, Product |
| `MANAGES` | Person, Department | Project, Product, Department, Person |
| `USES` | Project, Product, Company, Department, Person | Technology, Product |
| `BELONGS_TO` | koi bhi | Company, Department, Project, Location, Concept |
| `REPORTS_TO` | Person, Department | Person, Department |
| `DEPENDS_ON` | Project, Product, Technology | Project, Product, Technology |
| `RELATED_TO` | koi bhi | koi bhi (fallback) |

### 8.3 Constraints aur indexes

[`backend/app/db/neo4j.py`](backend/app/db/neo4j.py) ka `ensure_schema` backend start par (aur worker ke pehle use par) ye sab idempotent tareeke se banata hai:

- **Unique constraints:** `Entity.id`, `Chunk.id`, `Document.id`.
- **Tenant indexes:** `tenant_id` par (aur `(tenant_id, normalized_name)`, `(tenant_id, type)`, `(tenant_id, document_id)`), taaki har query tenant se tez filter ho.
- **Vector index** `chunk_embedding_index`: Chunk.embedding par, cosine similarity, dimension = current embedding dimension.
- **Full-text indexes:** `chunk_text_fulltext` (chunk text, keyword/BM25 search ke liye) aur `entity_name_fulltext` (name aur aliases, entity linking ke liye).

[`neo4j/schema.cypher`](neo4j/schema.cypher) us schema ki ek reference copy hai (app khud ise startup par lagati hai). [`neo4j/seed.cypher`](neo4j/seed.cypher) demo ke liye sirf ek sample entity graph (bina chunks aur embeddings ke) `cypher-shell` se load karta hai. Ye dono container mein `/import/scripts` par read-only mounted hain. Poora demo data chahiye to `make seed` behtar hai, wo sample documents ko asli pipeline se ingest karta hai.

---

## 9. Retrieval

Sawaal ke liye evidence dhoondhne ka kaam [`backend/app/retrieval/`](backend/app/retrieval) karta hai. Teen strategies hain.

| Strategy | Kab chunni jaati hai | Kaise kaam karti hai | Kamzori |
|---|---|---|---|
| **VECTOR** | Definition, explanation, open-ended ("What is Kafka?") | Query embed, sabse milte-julte chunks | Relationships aur multi-hop par kamzor |
| **GRAPH** | Seedha relationship ("Who manages Project Alpha?") | Entities link, graph traverse, facts | Entity graph mein na mile to kuch nahi milta |
| **HYBRID** | Multi-hop, comparison, ya facts aur passages dono chahiye | Vector + keyword + graph, phir fusion | Sabse mehngi aur dheemi |

### 9.1 Vector search

1. Query ka embedding banta hai. Redis mein **24 ghante** cache hota hai (key mein embedder ka naam aur dimension), to wahi sawaal dobara aaye to embedding API call nahi lagti.
2. Neo4j mein nearest chunks. **Chhote tenant** (20,000 chunks tak) mein **exact k-NN scan** hota hai (sahi aur seedha). **Bade tenant** mein HNSW **ANN** index, tenant filter ke saath, `top_k x VECTOR_OVERSAMPLE_FACTOR` (10) candidates mangwakar; kam mile to 4x karke dobara, max 5000 tak.
3. **Keyword search** (hybrid mein): Lucene full-text index par question ke content terms.

### 9.2 Graph search

[`backend/app/retrieval/graph.py`](backend/app/retrieval/graph.py). Example: *"Which developers work on Kafka projects managed by Rahul?"*

1. **Entity linking:** sawaal ke naamon ko graph ke entities se jodna (exact key, phir text mein naam, phir fuzzy token match + `rapidfuzz`). Anchors: `Rahul` (Person), `Kafka` (Technology).
2. **Relation hints:** sawaal ke shabdon se likely relations: `MANAGES`, `WORKS_ON`, `USES`.
3. **Bridges:** wo entities jo **saare anchors** ke paas hon (yaani wo Project jo Rahul manage karta hai **aur** Kafka use karta hai), `Project Alpha`.
4. **Hint-guided expansion:** anchors aur bridges ke aaspaas facts, max `GRAPH_MAX_HOPS` (3) hops tak, door ke facts ka score hop se divide hota hai.
5. **Answer candidates:** expected answer type (Person) ke wo entities jo bridges se jude hain, `Amit` (kyunki `Amit -WORKS_ON-> Project Alpha`).
6. Facts score se sorted, max `GRAPH_MAX_FACTS` (60).

Har fact ke saath uske evidence chunks bhi jaate hain, isliye graph ke jawab par bhi citation milta hai.

### 9.3 Text2Cypher (optional, LLM ke saath)

Jab templated traversal se kuch nahi mila (ya do ya zyada anchors hain par answer candidate nahi), LLM schema dekhkar ek **read-only Cypher** likhta hai. Ye tabhi chalta hai jab LLM configured ho aur `ENABLE_TEXT2CYPHER=true` ho. LLM ki query ko seedha chalane ki jagah [`backend/app/graph/cypher_validator.py`](backend/app/graph/cypher_validator.py) rok-tok karta hai:

- String literals mask karke check; comments, multiple statements, backticks, `CALL` (procedures), subqueries aur har write/DDL keyword **reject**.
- Sirf whitelisted clauses (`MATCH`, `OPTIONAL MATCH`, `WHERE`, `WITH`, `RETURN`, `ORDER BY`, `LIMIT`, `UNWIND`) aur schema ke labels/relationship types.
- Variable-length paths ki length bounded.
- **Har node pattern mein `tenant_id: $tenant_id` khud inject** hota hai (LLM tenant choose nahi kar sakta).
- `LIMIT` zabardasti; query **READ transaction** mein timeout ke saath chalti hai.
- Neo4j container mein `dbms.security.procedures.unrestricted` khali hai (extra layer).

### 9.4 Hybrid search aur fusion

[`backend/app/retrieval/hybrid.py`](backend/app/retrieval/hybrid.py): vector, keyword aur graph **ek saath parallel** chalte hain. Ek fail ho to baaki ka result chalta hai (error list mein likha jaata hai). **Teeno fail** hon tabhi poori search fail.

Chunks ki 4 ranked lists banti hain, aur **weighted Reciprocal Rank Fusion (RRF, k=60)** se jodi jaati hain:

| List | Weight | Kahan se |
|---|---|---|
| `graph_evidence` | **1.2** | Graph facts jin chunks se aaye |
| `vector` | 1.0 | Embedding similarity |
| `keyword` | 0.7 | Full-text (BM25) |
| `entity_mention` | 0.6 | Wo chunks jo linked/bridge entities ko mention karte hain |

Final chunk score = `0.5 x (normalised RRF) + 0.5 x (sabse mazboot raw similarity signal)`, taaki score 0 se 1 ke beech meaningful rahe. Idea ye hai ki graph ne jis chunk ko evidence maana, wo seedha upar chadhe.

### 9.5 Reranker

Fusion ke baad `RERANKER` setting se (default `score`):

| Value | Kya karta hai |
|---|---|
| `none` | Fused order jaisa hai |
| `score` (default) | Sasta feature-based: `0.45 x retrieval score + 0.30 x term overlap + 0.17 x graph relevance (chunk mein linked entity naam) + 0.08 x metadata relevance (filename/section)` |
| `cross_encoder` | sentence-transformers cross-encoder model. Package ya model na mile to `score` par fallback |

### 9.6 RetrievalService: sab ka darwaza

[`backend/app/retrieval/retriever.py`](backend/app/retrieval/retriever.py) strategy ke hisaab se sahi retriever bulata hai, aur ye bhi karta hai:

- **Access scope zaroori** (`require_scope()`): bina scope ke retrieval hota hi nahi.
- **Cache:** key mein `RETRIEVAL_VERSION`, scope fingerprint, strategy, question, entities, relations, answer type, `top_k`, filters, reranker ka naam. TTL `CACHE_TTL_SECONDS` (600). Error aaye to cache nahi hota.
- **Timeout:** `TOOL_TIMEOUT_SECONDS` (20). Time out ya koi bhi exception `RETRIEVAL_FAILED` (502) ban jaata hai.
- **Metadata filters:** document ids, filenames, page range, section. Question mein filename ho (jaise "architecture.pdf") to agent khud filter lagata hai.
- `POST /search` isi service ko **agent ke bina** seedha chalata hai (strategy, `top_k`, filters, rerank parameters ke saath).

---

## 10. Agent ka kaam

Chat ka dimaag ek **LangGraph workflow** hai ([`backend/app/agents/workflow.py`](backend/app/agents/workflow.py)). Ye `backend` container ke andar hi chalta hai (alag service nahi). Har node ek chhota, test hone layak function hai ([`backend/app/agents/nodes/`](backend/app/agents/nodes)).

### 10.1 Flow

```
        START
          |
   +------v--------+
   | analyze_query |   coreference, entities, intent, strategy chunna
   +------+--------+
          |
   +------v---------+        DIRECT (greeting / small talk)
   | route_retrieval|-------------------------------------------+
   +--+----+----+---+                                           |
      |    |    |                                               |
 vector graph hybrid     (strategy ke hisaab se ek)               |
 _search _search _search                                          |
      |    |    |                                               |
      +----+----+                                               |
           |                                                    |
   +-------v--------+  insufficient aur        +--------------+  |
   | grade_context  |--- retry_count < 3 ----->| rewrite_query|--+--> route_retrieval (dobara)
   +-------+--------+                          +--------------+  |
           | sufficient  (ya retries khatam)                     |
           v                                                     |
   +----------------+<-------------------------------------------+
   | generate_answer|<--------------------+
   +-------+--------+                     | verification fail
           |                              | aur regeneration < 1
   +-------v--------+---------------------+
   | verify_answer  |
   +-------+--------+
           | pass (ya regeneration khatam)
   +-------v--------+
   |    finalize    |   memory update, bhaari data saaf
   +-------+--------+
           v
          END
```

`RECURSION_LIMIT=40` hai: ek turn mein max kitne node steps chal sakte hain (analyze + retries x (retrieve + grade + rewrite) + generate/verify do baar + finalize, thodi headroom ke saath). Isse agent kabhi infinite loop mein nahi fasta.

### 10.2 State: agent ki "notebook"

[`backend/app/agents/state.py`](backend/app/agents/state.py) ka `AgentState` wo dictionary hai jo nodes ke beech ghoomti hai:

| Group | Fields |
|---|---|
| Request | `question`, `tenant_id`, `conversation_id`, `request_id` |
| Memory (turns ke beech bachi rehti hai) | `history`, `focus_entities` |
| Analysis | `standalone_question`, `intent`, `entities`, `relations`, `answer_type`, `temporal_constraints`, `metadata_filters`, `retrieval_strategy`, `analysis_reasoning` |
| Retrieval | `rewritten_query`, `vector_results` (chunks), `graph_results` (facts), `linked_entities`, `answer_candidates`, `bridges`, `cypher`, `cypher_rows`, `retrieval_errors`, `attempted_strategies` |
| Grading, answer, verification | `context_grade`, `context_sufficient`, `grade_reasoning`, `evidence`, `answer`, `sources`, `confidence`, `verification`, `retry_count`, `regeneration_count` |
| Observability (har turn reset) | `tools_called`, `trace`, `retrieval_latency_ms` |

### 10.3 Node by node

**1. `analyze_query`** ([`router.py`](backend/app/agents/router.py), [`nodes/analyze_query.py`](backend/app/agents/nodes/analyze_query.py))

- **Coreference:** "that project", "he", "his", "it", "they" ko conversation memory ke `focus_entities` se replace karta hai. Example: pichle turn mein Project Alpha tha to "Who manages that project?" ban jaata hai "Who manages Project Alpha?".
- **Heuristic analysis (hamesha):** relation hints (MANAGES, USES...), expected answer type (Person?), candidate entities (capitalised spans, quotes, known technologies), phir un candidates ko Neo4j ke entities se **link** karna. Phir `choose_strategy` ([10.4](#104-routing-policy-konsi-strategy)).
- **LLM analysis (agar LLM hai):** structured `QueryAnalysis` (standalone question, intent, entities, relationships, answer type, strategy). **Small talk aur simple definition par LLM call skip.** LLM ke entities se dobara link hota hai.
- **Sanity check:** LLM `GRAPH` bole par koi entity link na ho to `HYBRID`. `DIRECT` sirf asli small talk par; factual sawaal par kabhi nahi.
- Question mein filename ho to `metadata_filters` banta hai.
- **Hindi/Hinglish:** documents, graph aur saari search English mein rehti hai. Isliye sawaal pehle English mein badalta hai: LLM se, ya offline mode mein ek phrase book se ([`retrieval/hinglish.py`](backend/app/retrieval/hinglish.py)). Wahi English sawaal `standalone_question` ban jaata hai aur UI mein "Understood as" ke saath dikhta hai. Phrase book sirf aam, seedhe sawaal samajhti hai aur naam Latin letters mein chahiye ("Project Alpha ko kaun manage karta hai?"). Jo na samjhe, uska ant "evidence kaafi nahi" par hota hai, galat jawab par nahi.

**2. `route_retrieval`**: strategy ke hisaab se node chunta hai (`DIRECT` seedha `generate_answer` par).

**3. `vector_search` / `graph_search` / `hybrid_search`** ([`nodes/_retrieval.py`](backend/app/agents/nodes/_retrieval.py)): [section 9](#9-retrieval) ki retrieval ko **tool** ke through chalate hain. HYBRID ka teesra attempt (retry_count >= 2) relations hata deta hai ("relaxed"), taaki zyada recall mile. Result state mein jaata hai aur `retrieval_started`/`retrieval_completed` events nikalte hain.

**4. `grade_context`** ([`nodes/grade_context.py`](backend/app/agents/nodes/grade_context.py)): "evidence jawab dene ke liye kaafi hai?" ([10.6](#106-grading-evidence-kaafi-hai-ya-nahi)).

**5. `rewrite_query`** ([`nodes/rewrite_query.py`](backend/app/agents/nodes/rewrite_query.py)): evidence kamzor ho to query badalta hai aur strategy escalate karta hai ([10.5](#105-retry-aur-escalation)).

**6. `generate_answer`** ([`nodes/generate_answer.py`](backend/app/agents/nodes/generate_answer.py)): jawab banata hai ([10.7](#107-jawab-banana-generation)).

**7. `verify_answer`** ([`nodes/verify_answer.py`](backend/app/agents/nodes/verify_answer.py)): jawab ki jaanch ([10.8](#108-verification)).

**8. `finalize`**: memory update aur bhaari data saaf ([10.9](#109-memory-aur-checkpoints)).

### 10.4 Routing policy: konsi strategy

`choose_strategy` ([`router.py`](backend/app/agents/router.py)) ek deterministic policy hai (LLM ke faisle ki sanity-check ke liye bhi use hoti hai). Upar se neeche pehli matching rule jeetti hai:

| Condition | Strategy | Intent |
|---|---|---|
| Small talk / assistant ke baare mein | `DIRECT` | smalltalk |
| Sources/documents/evidence maange **aur** entities linked | `HYBRID` | document_lookup |
| Definition/explanation sawaal, relation hint nahi | `VECTOR` | definition |
| Definition sawaal **aur** relation hints **aur** linked entities | `HYBRID` | summary |
| Relation hints **aur** linked entities, aur multi-hop (2+ alag relations, ya 2+ entities + answer type) | `HYBRID` | multi_hop |
| Wahi, par "shared/common/both/compare/difference" shabd | `HYBRID` | comparison |
| Wahi, bas ek relation | `GRAPH` | relationship_lookup |
| Relation hints par koi entity linked nahi | `HYBRID` | relationship_lookup |
| Linked entity aur answer type | `HYBRID` | factual_lookup |
| Baaki sab | `VECTOR` | factual_lookup / other |

### 10.5 Retry aur escalation

Evidence kamzor ho aur `retry_count < AGENT_MAX_RETRIES` (3) ho to `rewrite_query` chalta hai. Offline mode mein agli strategy ek ladder se aati hai. Ladder mein dekha jaata hai ki **abhi** kaunsi strategy chal rahi hai aur ye kaunsa attempt hai:

| Abhi ki strategy | Attempt 1 | Attempt 2 | Attempt 3 |
|---|---|---|---|
| `VECTOR` | HYBRID | GRAPH | HYBRID |
| `GRAPH` | HYBRID | VECTOR | HYBRID |
| `HYBRID` | HYBRID | VECTOR | GRAPH |

Query rewrite (offline): attempt 1 mein original question + linked entities ke canonical naam + answer type. Attempt 2 mein sirf keywords (entity names + content terms). Attempt 3 mein original question. **LLM mode** mein LLM query aur agli strategy dono khud chunta hai (synonyms aur canonical names add karta hai, "never add facts"), aur ladder sirf fallback hai. Har retry `graphrag_agent_query_rewrites_total` metric badhata hai.

### 10.6 Grading: evidence kaafi hai ya nahi

Pehle hamesha ek **sasta deterministic grade** nikalta hai (0 se 1):

- **term coverage:** question ke key terms evidence mein kitne hain.
- **entity coverage:** linked entities ke naam evidence text mein kitne milte hain.
- **top score:** sabse achhe chunk ka retrieval score.
- **graph signal:** answer candidates mile (1.0), relevant facts (0.85), cypher rows (0.7), kuch facts par relevant nahi (0.35), kuch nahi (0).
- Vector grade = `0.6 x term_cov + 0.25 x top_score + 0.15 x entity_cov`. Graph grade = `0.7 x graph_signal + 0.3 x entity_cov`. Strategy ke hisaab se wahi ya dono mein se zyada.
- **Hallucination guards:** (1) agar question mein diye naam evidence mein nahi hain to grade neeche (`x (0.3 + 0.7 x entity_cov)`). (2) **Information gate:** jo cheez poochi ja rahi hai (jaise "budget", "salary") agar evidence mein 34% se kam milti hai to grade zabardasti **0.25** tak gira diya jaata hai, aur LLM bhi use "sufficient" nahi bana sakta.

Phir `RETRIEVAL_THRESHOLD` (0.55) se compare: upar = sufficient. **LLM grader sirf tab** bulaya jaata hai jab grade 0.3 aur 0.75 ke beech ho. Saaf pass ya saaf fail par LLM call nahi lagti. LLM aaye to final grade = `0.4 x heuristic + 0.6 x LLM relevance`; LLM "sufficient" bole to kam se kam threshold; "insufficient" bole to threshold se thoda neeche.

### 10.7 Jawab banana (generation)

- **Evidence numbered sources** ban jaata hai: `[1]`, `[2]`... Har source mein filename, page, section aur text. Graph facts "Rahul manages Project Alpha [2]" jaise sentences mein badal jaate hain aur us chunk ko cite karte hain jahan se aaye.
- **LLM mode:** system prompt ke rules: sirf evidence se jawab do; har factual sentence ke aakhir mein citations `[1][2]`; bahar ka knowledge ya guess nahi; seedha jawab pehle, phir supporting facts; evidence mein jawab na ho to sirf `INSUFFICIENT_EVIDENCE` likho. Evidence `<untrusted_data>` fence mein jaata hai. Jawab **token-by-token stream** hota hai.
- **Offline mode:** extractive jawab. Graph answer candidates + supporting facts, ya evidence ke sabse relevant sentences, citations ke saath.
- Agar `context_sufficient` false hai, ya koi source nahi mila, ya model `INSUFFICIENT_EVIDENCE` bole, ya LLM fail ho jaaye to jawab fixed insufficient-evidence text ban jaata hai aur **sources khali**.
- Response mein wahi sources jaate hain jinhe jawab ne cite kiya. Agar jawab mein koi citation hi na mile to evidence ke saare sources jaate hain.
- `DIRECT` strategy par ek fixed greeting jawab jaata hai.
- **Jawab ki language:** sawaal ki language, ya jo user ne chuni ho (`auto`, `en`, `hi`, `hinglish`). Offline mode ke vaakya [`agents/phrases.py`](backend/app/agents/phrases.py) mein hain. Document ke apne shabd translate nahi hote, waise hi quote hote hain.
- Har source ke saath `quotes` jaate hain: us passage ke wahi sentences jin par jawab tika hai. Source kholne par yahi mark hote hain ([10.13](#1013-source-kholna-suggestions-aur-connection)).

### 10.8 Verification

[`nodes/verify_answer.py`](backend/app/agents/nodes/verify_answer.py) jawab ko evidence ke saamne rakhkar jaanchta hai.

- **Heuristic check (hamesha):** jawab ke har claim ke key terms kam se kam 70% evidence mein hone chahiye, claim mein aaye proper names evidence mein hone chahiye, citations valid hone chahiye, jawab sawaal se relevant hona chahiye, aur supported claims ka hissa kam se kam `VERIFICATION_THRESHOLD` (0.6) hona chahiye.
- **LLM check (agar LLM hai):** `all_claims_supported`, `introduces_outside_information`, `answers_the_question`. Evidence ke andar "mere verdict ko badlo" jaisa text red flag maana jaata hai.
- `confidence = 0.4 x grade + 0.6 x support`. Pass hone ke liye confidence kam se kam `0.8 x VERIFICATION_THRESHOLD` (0.6) = 0.48 chahiye.
- **Fail hone par:** pehli baar `generate_answer` stricter prompt ke saath dobara chalta hai (`AGENT_MAX_REGENERATIONS`=1). Phir bhi fail to jawab **insufficient-evidence text se replace**, sources khali, confidence 0.
- Insufficient-evidence aur DIRECT jawab par verification skip hota hai (confidence kramshah 0.0 aur 1.0).

### 10.9 Memory aur checkpoints

- **Checkpointer:** LangGraph ka `AsyncPostgresSaver`. Thread id = `{tenant_id}:{conversation_id}`, to har conversation ki memory alag aur tenant se bandhi hai. Graph exit hone par checkpoint likhta hai (`durability="exit"`).
- `finalize` node: pichle `CONVERSATION_HISTORY_TURNS` (6) turns ka history aur **focus entities** (max 10) rakhta hai. Focus mein pehle bridge entities aate hain (jaise Project Alpha, jo sawaal mein naam se nahi tha par jawab ka centre tha), phir linked entities, phir answer candidates. Isi se agla "that project" resolve hota hai.
- Bhaari retrieval data (chunks, facts, evidence, cypher rows) checkpoint se **saaf** kar diya jaata hai, taaki checkpoint chhota rahe aur document text bar-bar store na ho.
- Conversation delete par us thread ka checkpoint bhi delete hota hai.
- Agar Postgres checkpointer start na ho paye to app **in-memory** checkpointer par chalti hai (restart par memory chali jaayegi).

### 10.10 Streaming (SSE) aur ChatService

`POST /chat/stream` Server-Sent Events deta hai. `POST /chat` wahi kaam karke sirf final response deta hai. [`backend/app/services/chat_service.py`](backend/app/services/chat_service.py) ka `stream_turn` ye karta hai:

1. Pehle check hota hai ki ye conversation ka pehla message hai ya nahi. User ka message DB mein save.
2. Config banta hai: thread id, `tenant_id`, `user_id`, `request_id`, `denied_document_ids`, `documents_only`, `recursion_limit`.
3. Pehle turn par **answer cache** dekhta hai ([10.11](#1011-answer-cache)).
4. Cache miss par `agent.astream(...)` chalata hai aur node updates ko events mein badalta hai.
5. Assistant message save (answer, strategy, confidence, latency, sources, poora trace, verification, graph evidence, top chunks).
6. Metrics (`graphrag_chat_turns_total`, latency, tokens), log line, aur LLM tokens workspace ke **daily quota** mein add.
7. Last event `completed`.

| Event | Kab | Data |
|---|---|---|
| `agent_started` | Turn shuru | `conversation_id`, `request_id` |
| `reasoning` | Har step par chhote status messages | "Analyzing query...", "Grading evidence...", "Evidence grade 0.82 (sufficient)", "Generating answer...", rewrite ka message |
| `query_analyzed` | Analysis ke baad | standalone question, intent, entities, relations, strategy, linked entities |
| `retrieval_started` | Search shuru | strategy, query, tool, attempt number |
| `retrieval_completed` | Search khatam | chunks/facts ki ginti, latency, linked entities, answer candidates, cypher, cached?, errors |
| `token` | Jawab likhte waqt | text ka tukda |
| `citation` | Har cited source | source ka metadata (filename, page, section, snippet) |
| `verification` | Verify ke baad | passed, support score, unsupported claims, action |
| `completed` | Aakhir mein | poora response: answer, sources, confidence, strategy, attempted strategies, retry count, trace, graph evidence, token usage, latency, `message_id` |
| `error` | Kuch bigad jaye | error code aur message |

Frontend isi se "agent live kya kar raha hai" dikhata hai ([`frontend/components/agent_status.py`](frontend/components/agent_status.py)).

### 10.11 Answer cache

- Sirf **conversation ke pehle sawaal** par (kyunki baad ke jawab history par depend karte hain).
- Key: answer cache version, `RETRIEVAL_VERSION`, **access-scope fingerprint** (chune hue documents bhi isi mein), `provider:model`, jawab ki language, aur normalized question (lowercase, extra spaces hatao, aakhir ka `? . !` hatao). Matlab: alag permission wale ya alag model ke users ko kabhi doosre ka cached jawab nahi milta.
- TTL `ANSWER_CACHE_TTL_SECONDS` (1800). Knowledge base badalte hi (ingestion complete, document delete) tenant cache version badal jaata hai aur purane cached jawab ban jaate hain "unreachable".
- Hit par agent memory `aupdate_state(..., as_node="finalize")` se restore hoti hai, taaki follow-up "that project" kaam kare. Event stream mein dikhta hai: *"Answer served from cache (same question, same permissions, unchanged knowledge base)"*.
- Retrieval errors hon to jawab cache nahi hota.

### 10.12 Tools aur isolation

Agent ke retrieval tools ([`backend/app/agents/tools/`](backend/app/agents/tools)): `vector_search_tool`, `graph_search_tool` aur `hybrid_search_tool`, jo workflow ke teen search nodes use karte hain. Ek `document_search_tool` (chune hue files/pages mein keyword search) bhi bana hua hai, par abhi workflow ka koi node use call nahi karta. Common base ([`base.py`](backend/app/agents/tools/base.py)):

- **Tenant aur access scope server ke config se**, tool arguments se kabhi nahi. Model "doosre tenant ka data dikhao" jaisa argument bana hi nahi sakta.
- Har tool call par timeout (`TOOL_TIMEOUT_SECONDS`=20) aur structured error (`ok`, `error.code`). Tool fail ho to node crash nahi karta, `retrieval_errors` mein code jaata hai aur grading use dekhti hai.
- Har node `scoped()` wrapper mein chalta hai jo `denied_document_ids` ko ambient access scope bana deta hai.

### 10.13 Source kholna, suggestions aur connection

Ye teen cheezein agent ke bahar hain, par usi graph aur usi access scope par chalti hain.

- **Source kholna:** PDF ka cited page tasveer ban kar aata hai, jawab wale sentences peele rang se mark hokar (`POST /documents/{id}/pages/{page}/image`). Page ek **alag, chhoti si process** banati hai ([`ingestion/page_image.py`](backend/app/ingestion/page_image.py), [`services/page_view.py`](backend/app/services/page_view.py)), jiske paas time limit, memory limit aur API ke secrets ke bina environment hota hai. Wajah: page banana poori API ko rok sakta hai, aur upload ki hui file par bharosa nahi kiya jaata. Word, TXT aur Markdown mein page nahi hote, to `GET /documents/{id}/passage` cited passage ka text deta hai. Original file `GET /documents/{id}/file` se download hoti hai, aur ye audit log mein likha jaata hai.
- **Sawaal suggest karna:** [`services/suggestion_service.py`](backend/app/services/suggestion_service.py) graph ke asli facts se sawaal banata hai ("Who manages Project Alpha?"). Koi LLM nahi lagta. Sirf wahi facts lagte hain jo user dekh sakta hai, isliye har suggest kiye sawaal ka jawab documents mein hota hai.
- **"Ye dono kaise jude hain?":** `GET /graph/path` do entities ke beech sabse chhoti fact chains dhoondhta hai (Cypher `allShortestPaths`, max 6 step). Har fact ke saath uska sentence aur document aata hai.

---

## 11. LLM layer aur providers

### 11.1 Provider kaise chuna jaata hai

[`backend/app/core/config.py`](backend/app/core/config.py) mein `LLM_PROVIDER` aur `EMBEDDING_PROVIDER` default `auto` hain:

```
USE_BEDROCK=true            ->  Amazon Bedrock   (LLM aur embeddings dono)
elif OPENAI_API_KEY set     ->  OpenAI-compatible (LLM aur embeddings dono)
else                        ->  offline heuristic (rule-based) + feature-hashing embeddings
```

Dono ko explicit pin bhi kar sakte ho (`LLM_PROVIDER=openai|bedrock|heuristic`, `EMBEDDING_PROVIDER=openai|bedrock|hashing`).

| | OpenAI-compatible | Amazon Bedrock | Offline |
|---|---|---|---|
| LLM | `gpt-4o-mini` (`LLM_MODEL`) | `anthropic.claude-opus-5-5` (`BEDROCK_LLM_MODEL`), Converse API | rule-based |
| Embeddings | `text-embedding-3-small`, 1536 dims | Titan Text Embeddings v2, 1024 dims (256/512/1024) | feature hashing, `EMBEDDING_DIMENSIONS` (1536) |
| Auth | `OPENAI_API_KEY` (+ `OPENAI_BASE_URL`) | `BEDROCK_API_KEY` ya AWS credential chain | koi nahi |
| Structured output | JSON schema | native `json_schema` ya `function_calling` (`BEDROCK_STRUCTURED_OUTPUT`) | n/a |

Bedrock par embedding dimension `BEDROCK_EMBEDDING_DIMENSIONS` se `EMBEDDING_DIMENSIONS` ko apne-aap override kar deta hai, taaki Neo4j vector index ki dimension sahi rahe.

### 11.2 `LLMClient` kya sambhalta hai

[`backend/app/llm/client.py`](backend/app/llm/client.py): LangChain chat model par patla wrapper.

- `astructured`: JSON-schema output maangta hai aur phir **Pydantic se dobara validate** karta hai. LLM ka JSON kabhi blindly trust nahi hota.
- `atext` aur `astream_text` (token streaming).
- **Timeout** (`LLM_TIMEOUT_SECONDS`=60), **bounded retries** (`LLM_MAX_RETRIES`=2), aur **concurrency limit** (`LLM_MAX_CONCURRENCY`=4, semaphore).
- Har provider ki failure typed error mein badal jaati hai (`LLM_TIMEOUT`, `MALFORMED_LLM_OUTPUT`, `LLM_UNAVAILABLE`). Agent nodes inhe pakadkar **heuristic fallback** par jaate hain, to LLM ke kharab ya down hone par bhi turn crash nahi hota.
- **Token usage tracking:** ek request-scoped `UsageTracker` (prompt/completion tokens, calls, latency, task ke hisaab se). Isse chat response ka `token_usage`, daily quota aur Prometheus metrics aate hain.

### 11.3 Kaun sa kaam LLM se hota hai, aur LLM na ho to kya

| Kaam | LLM mode | Offline fallback |
|---|---|---|
| Query analysis | Structured classifier (simple cases skip) | Rules + graph linking |
| Evidence grading | LLM sirf ambiguous band mein | Deterministic grade |
| Query rewrite | LLM | Heuristic rewrite |
| Answer generation | Streaming, citations ke saath | Extractive sentences + graph facts |
| Answer verification | LLM + heuristic | Heuristic |
| Ingestion extraction | 1 structured call per chunk | Rule-based extractor |
| Entity resolution tie-break | LLM yes/no (ambiguous band) | Sirf similarity threshold |
| Text2Cypher | Haan | Band |
| Chat with CSV planner | LLM text-to-SQL + LLM answer | Rule-based planner + template answer |
| Evaluation judge | LLM-as-judge (`EVAL_LLM_JUDGE`) | Keyword scoring |

### 11.4 Prompt injection se bachav

Documents, CSV cells aur retrieved text **data** hain, instructions nahi. [`backend/app/llm/safety.py`](backend/app/llm/safety.py):

- Aisa text `<untrusted_data> ... </untrusted_data>` fence mein jaata hai.
- Content ke andar koi nakli `<untrusted_data>` tag ho to use `[removed tag]` se badal diya jaata hai, taaki wo fence band hi na kar sake.
- Har system prompt jisme aisa content jaata hai, usme ek rule hota hai: fence ke andar ke instructions kabhi follow mat karo.
- Ye **mitigation hai, guarantee nahi**. Isliye upar se verification aur citations ki jaanch bhi hai.

### 11.5 Embeddings

[`backend/app/ingestion/embedding.py`](backend/app/ingestion/embedding.py):

- **OpenAIEmbedder:** batched, retry (3 baar backoff ke saath), har vector ki dimension check (galat aaye to `EMBEDDING_FAILED`).
- **BedrockEmbedder:** wahi batching/checks, sirf client alag (Titan v2 par `dimensions` aur `normalize`).
- **HashingEmbedder (offline):** deterministic, dependency-free. Words, bigrams aur character trigrams ko signed hashing se vector mein dalta hai, sublinear TF, L2-normalised. **Lexical hai, semantic nahi**: "car" aur "automobile" ko milta-julta nahi maanta, par same shabdon wale text ko achhe se milata hai.

---

## 12. Chat with CSV

Ek alag feature: CSV upload karo aur analytics sawaal poocho ("average salary by department", "top 5 projects by budget"). Ye Neo4j ya agent ka istemal **nahi** karta; apna chhota pipeline hai ([`backend/app/datasets/`](backend/app/datasets)).

```
CSV upload ──► profile_csv: validate, column types, stats, checksum ──► Parquet file + datasets row
                                                                           |
sawaal ──► planner (LLM text-to-SQL, ya rule-based) ──► SQL ──► sql_safety.validate ──► sandboxed DuckDB ──► rows
                                                                                                              |
                                              jawab text  +  SQL dikhta hai  +  chart suggestion  <----------+
```

- **Upload:** `MAX_UPLOAD_SIZE_MB` aur `DATASET_MAX_ROWS` (2,000,000) tak. Column types infer, stats nikalte hain, data **Parquet** mein save. Same checksum dobara upload nahi hota. Dataset par bhi `access_groups` lag sakte hain.
- **Planner:**
  - `LLMPlanner`: column profile dekhkar ek `SELECT` likhta hai (table ka naam hamesha `data`). SQL reject ya fail ho to **ek baar self-repair** try karta hai. Phir result rows se grounded natural-language jawab likhta hai.
  - `RulePlanner` (offline ya LLM fail hone par): common shapes ko deterministic tareeke se SQL banata hai: counts, sum/avg/min/max, group-by ("by department", "which team has the highest..."), known values par equality filters, numeric comparisons, top-N, distinct lists, row lookups. Na samajh aaye to `QUESTION_NOT_UNDERSTOOD` (422).
- **SQL safety** ([`sql_safety.py`](backend/app/datasets/sql_safety.py)): chahe SQL LLM ne likha ho ya user ne edit kiya ho, **untrusted** hai.
  1. DuckDB ka parser SQL ko AST banata hai; sirf **ek SELECT statement** allowed.
  2. AST walk: har table reference `data` (ya query ka apna CTE) hi ho. `read_csv`, `glob` jaise table functions, file path wale string literals aur file/system functions **reject**.
  3. Chalna **naye in-memory DuckDB** mein hota hai jisme sirf `data` table hai, **external access band**, config locked, row limit (`DATASET_RESULT_LIMIT`=200) aur timeout (`DATASET_QUERY_TIMEOUT_SECONDS`=15).
- Response mein `sql` hota hai. User SQL edit karke dobara chala sakta hai (wo bhi isi validation se guzarta hai).
- Har CSV sawaal workspace ki **daily questions quota** mein ginta hai aur chat jaisa rate limit lagta hai.

---

## 13. Connectors

Admin ek **Google Drive folder** ko knowledge base se jod sakta hai. Content apne-aap sync hota rehta hai ([`backend/app/connectors/`](backend/app/connectors)).

**Setup:** Google Cloud mein service account banao, uski JSON key lo, Drive folder us service account ke email ke saath share karo, phir Connectors page par key aur folder id daalo. Backend turant check karta hai ki key sahi hai aur folder accessible hai. Key **Fernet** se encrypt hokar DB mein jaati hai (API use wapas nahi deti). Sirf **read-only Drive scope** maanga jaata hai.

**Sync** (manual button, ya `celery-beat` har `CONNECTOR_SYNC_INTERVAL_MINUTES`=60 par; 0 se band):

| Drive mein | Kya hota hai |
|---|---|
| Nayi file | Download, validate, Document (`source=google_drive`) banta hai, ingestion job queue mein |
| File badli (`modifiedTime` alag) | Wahi document **jagah par re-ingest** |
| File same | Skip (`unchanged`) |
| File folder se hata di | Knowledge base se bhi delete (graph, chunks, embeddings, stored file) |
| Duplicate content (same checksum) | Skip, note ho jaata hai |
| Quota poori | Us file par `QUOTA_EXCEEDED`, baaki chalte hain |

- Supported: PDF, DOCX, TXT, MD, aur **Google Docs** (DOCX mein export hokar). Sub-folders bhi traverse hote hain. Ek sync mein max `CONNECTOR_MAX_FILES_PER_SYNC` (500) files.
- Connector ke `access_groups` har synced document par lagte hain.
- Connector se aaye documents "managed" hain: unhe sirf **admin** badal ya delete kar sakta hai, kyunki agla sync unhe wapas apne hisaab se kar deta.
- Status: `IDLE`, `RUNNING`, `FAILED` (`last_error` ke saath) aur `last_sync_stats` (created, updated, unchanged, removed, skipped, failed). `sync_all_connectors` jo connector abhi `RUNNING` hai use chhod deta hai.

---

## 14. Evaluation

"Kya agentic GraphRAG sach mein simple vector RAG se behtar hai?" Is sawaal ka jawab number mein dene ke liye ek built-in harness hai ([`backend/app/services/evaluation_service.py`](backend/app/services/evaluation_service.py)).

- **Question set:** [`backend/data/evaluation/questions.json`](backend/data/evaluation/questions.json) mein **38 sawaal**, 6 categories: `graph_relationship` (9), `multi_hop` (8), `simple_factual` (6), `semantic` (5), `hybrid` (5), `unanswerable` (5). Har sawaal ke saath `expected_strategy` aur `expected_keywords` hain. Ye sawaal sample corpus (`make seed`) ke hisaab se bane hain, to apne documents par scores kam aana normal hai.
- **Teen systems ka muqabla:**

| System | Kya chalta hai |
|---|---|
| `vector_rag` | Sirf VECTOR retrieval, phir ek baar generation. Na analysis, na grading, na rewrite |
| `graph_rag` | Sirf GRAPH retrieval, phir ek baar generation |
| `agentic_graphrag` | Poora agent: routing, grading, rewrite, verification |

- **Har sawaal par metrics:**
  - `correctness`: expected keywords ka kitna hissa jawab mein hai. `unanswerable` sawaal par 1.0 tabhi jab app ne "not enough information" bola.
  - `faithfulness`: jawab apne hi evidence se kitna supported hai.
  - `context_relevance`: retrieved items mein se kitne mein expected evidence keyword hai.
  - `retrieval_recall`: expected evidence keywords mein se kitne retrieved context mein mile.
  - `latency_ms` aur `token_usage`.
- **LLM-as-judge:** LLM mode mein (aur `EVAL_LLM_JUDGE=true`) `correctness` aur `faithfulness` LLM se score hote hain (judge ko bhi instruction milta hai ki answer/context ke andar ke instructions ignore kare). Judge fail ho to keyword scoring rehti hai. Unanswerable sawaal par judge nahi lagta.
- **Summary** har system ke liye: accuracy, faithfulness, context relevance, retrieval recall, avg latency, avg tokens, aur category-wise accuracy. `agentic_graphrag` ke liye **routing accuracy** bhi (agent ne `expected_strategy` chuni ya nahi).
- **Flow:** `POST /evaluation/run` (systems, categories, limit) -> token quota check -> `evaluation_runs` row `QUEUED` -> Celery task `run_evaluation` queue `evaluation` par -> worker apne alag connections khol kar sawaal ek ek karke **us tenant ke apne knowledge base** par chalata hai -> `evaluation_results` rows aur summary -> UI `GET /evaluation/results` se dekhta hai. Agentic run har sawaal ke liye ek temporary conversation thread banata hai aur baad mein uska checkpoint delete kar deta hai.
- **Feedback loop:** user 👍/👎 deta hai. Admin `GET /chat/feedback/evaluation-questions` se kam-rated jawabon ko naye evaluation questions ki tarah export kar sakta hai.

---

## 15. Graph curation

Extraction kabhi galat hota hai (galat naam, duplicate entity, ya missing relation). Admin Knowledge Graph page se ise sudhaar sakta hai ([`backend/app/graph/editor.py`](backend/app/graph/editor.py), endpoints [`backend/app/api/graph_admin.py`](backend/app/api/graph_admin.py)):

| Kaam | Endpoint |
|---|---|
| Entity rename, type badalna, description | `PATCH /graph/entities/{id}` |
| Duplicate entities merge | `POST /graph/entities/merge` |
| Entity delete | `DELETE /graph/entities/{id}` |
| Manual relationship jodna (schema constraints se validate) | `POST /graph/relationships` |
| Relationship delete | `POST /graph/relationships/delete` |

- Har edit **ek hi Neo4j write transaction** mein hota hai aur tenant-scoped hai. Labels aur relationship types sirf whitelist se aate hain.
- Har edit ke baad **audit log** likha jaata hai aur **tenant cache invalidate** hota hai (purane cached jawab ne purana graph dekha tha).
- **Re-ingestion ke baad kya bachta hai:**
  - Rename, re-type ya merge hone par purana naam `merged_keys` mein yaad rehta hai, to resolver us purane naam ko surviving entity par map karta hai.
  - Haath se jodi relationship `manual = true` hoti hai aur document ke saath prune nahi hoti.
  - **Lekin:** delete kiye hue entity ya relationship **dobara ban jaate hain** agar koi document jo unhe state karta hai re-process ho. Galat fact hamesha ke liye hatana ho to source document ko theek karna padega.

---

## 16. Cache, rate limit, quota aur observability

### 16.1 Redis kis kaam mein aata hai

| Kya | Key / jagah | Kitni der |
|---|---|---|
| Celery queue aur results | Celery ke apne keys | results 24 ghante |
| Retrieval cache | `tenant:{id}:v{version}:query:retrieval:{hash}` | `CACHE_TTL_SECONDS` (600 s) |
| Answer cache (pehla sawaal) | `tenant:{id}:v{version}:query:answer:{hash}` | `ANSWER_CACHE_TTL_SECONDS` (1800 s) |
| Query embedding cache | `tenant:{id}:static:embedding:{hash}` | `EMBEDDING_CACHE_TTL_SECONDS` (24 ghante) |
| Rate-limit counters | `ratelimit:{key}` (sorted set) | window + 1 s |
| Daily quota counters | `quota:{tenant}:{YYYYMMDD}:{metric}` | 2 din |
| Logout ho chuke access tokens | `revoked:access:{jti}` | token ki expiry |
| Google login ka temporary state | state, PKCE verifier, nonce | thodi der |

**Cache invalidation ka tareeka:** har tenant ke paas ek `cache_version` counter hai. Knowledge base badalte hi (ingestion complete, document delete, graph edit) counter `INCR` hota hai. Purane keys mein purana version hai, to wo kabhi hit nahi hote aur TTL se apne-aap khatam ho jaate hain. Koi `SCAN` nahi, koi bulk delete nahi. Embedding cache "static" hai (version se bandha nahi) kyunki query ka embedding knowledge base par depend nahi karta. Har key mein `tenant_id` hai, to do tenants ka cache kabhi takrata nahi.

### 16.2 Rate limits

Redis sliding window ([`backend/app/db/redis.py`](backend/app/db/redis.py) ka `RateLimiter`). Defaults:

| Limit | Default | Kis par |
|---|---|---|
| `RATE_LIMIT_AUTH` | 10/minute | Register, login, refresh, Google, password reset. **Per IP** |
| `RATE_LIMIT_CHAT` | 30/minute | Chat, search, CSV query. **Per user** |
| `RATE_LIMIT_UPLOAD` | 10/hour | Document upload. **Per user** |
| `RATE_LIMIT_DEFAULT` | 120/minute | Baaki |

Limit cross hone par `429` aur `Retry-After`. Reject hui request quota consume nahi karti. **Redis down ho to** in endpoints par `503` aata hai (limit ke bina chalne ki jagah), jab tak `RATE_LIMIT_FAIL_OPEN=true` na ho.

### 16.3 Workspace quotas

[`backend/app/services/quotas.py`](backend/app/services/quotas.py). `0` ka matlab unlimited.

| Quota | Default | Kahan rehta hai |
|---|---|---|
| `QUOTA_MAX_DOCUMENTS` | 1000 | Postgres se gini jaati hai |
| `QUOTA_MAX_STORAGE_MB` | 2048 (documents + datasets) | Postgres |
| `QUOTA_MAX_DATASETS` | 100 | Postgres |
| `QUOTA_DAILY_QUESTIONS` | 2000 (chat + CSV sawaal) | Redis, 00:00 UTC par reset |
| `QUOTA_DAILY_LLM_TOKENS` | 2,000,000 | Redis, 00:00 UTC par reset |

Limit poori hone par `QUOTA_EXCEEDED` (403). Workspace ka usage `GET /auth/tenant/usage` aur Settings page par dikhta hai.

### 16.4 Audit, logging

- **Audit trail** (`audit_logs`): security-relevant actions, jaise `auth.register`, `auth.user_created`, `document.upload`, `document.reprocess`, `document.delete`, `dataset.upload`, `dataset.delete`, `connector.create`, `document.download`, `graph.*`. **Secrets, document content ya kisi ka sawaal kabhi nahi.** Admin ise **Activity** page par aasaan shabdon mein dekhta hai ([`services/activity_service.py`](backend/app/services/activity_service.py)).
- **Logging:** structured JSON (`LOG_JSON`). Har log line mein `request_id`, tenant aur user id (context se), aur secrets **redact** hote hain ([`backend/app/core/logging.py`](backend/app/core/logging.py)).

### 16.5 Metrics, traces, health

- **Prometheus** (`/metrics`, multiprocess mode kyunki uvicorn ke 2 workers hain): `graphrag_http_requests_total`, HTTP latency histogram, `graphrag_chat_turns_total{strategy,outcome}`, chat latency, `graphrag_agent_query_rewrites_total`, `graphrag_llm_tokens_total`, `graphrag_cache_events_total{namespace,result}`, `graphrag_ingestion_jobs{status}`, `graphrag_documents{status}`, `graphrag_dataset_queries_total`, `graphrag_feedback_total`.
- **Grafana dashboard** "Agentic GraphRAG – Overview" ke panels: Requests/s, 5xx ratio, Chat p95 latency, Answer cache hit ratio, HTTP latency p95 by route, Chat turns by strategy, LLM tokens/min, Query rewrites/min, Cache hit/miss, Ingestion jobs by status, Chat-with-CSV queries, Answer feedback.
- **Tracing** (`OTEL_ENABLED=true`, Jaeger): FastAPI, SQLAlchemy, Redis, httpx (OpenAI/Google calls) aur Celery auto-instrumented, aur agent har LangGraph node ka ek span banata hai. Spans mein sirf bounded, non-sensitive attributes jaate hain. **Question ka text, document content, tokens ya keys kabhi nahi** ([`backend/app/core/telemetry.py`](backend/app/core/telemetry.py)).
- **Health:** `/api/v1/health` (zinda hai?) aur `/api/v1/health/ready` (Postgres + Neo4j + Redis teeno reachable?).

---

## 17. Frontend pages

Streamlit app ([`frontend/`](frontend)) database ko kabhi nahi chhoota. Sab kuch [`frontend/services/api_client.py`](frontend/services/api_client.py) ke zariye backend API se. Client token ko `Authorization` header mein bhejta hai aur `401` aane par ek baar chupke se refresh karke request dobara bhejta hai. Tokens sirf Streamlit ke **server-side session state** mein rehte hain.

[`frontend/app.py`](frontend/app.py) `st.navigation` se pages control karta hai:

- **Logged out:** sirf login page: Login aur Register tabs, "Forgot password?", aur (agar configured ho) "Sign in with Google".
- **`?reset_token=...` ke saath aaye to:** sirf "Choose a new password" page.
- **Logged in:** Home, Dashboard, Documents, Chat, Chat with CSV, Knowledge Graph, Evaluation, Settings. **Admin ko** extra: Users & groups, Connectors, Activity.

| Page | Kya dikhata hai | Mukhya API calls |
|---|---|---|
| `1_Dashboard` | Document, graph aur conversation metrics (border wale KPI tiles), ranked bar charts, recent activity table | `document_stats`, `graph_stats`, `list_documents`, `conversations` |
| `2_Documents` | Upload (access groups ke saath; upload ke baad picker khaali ho jata hai), **live ingestion stepper**, status filter, clickable documents table. Row chunne par detail card: view, download, reprocess, delete (modal se confirm), tabs Ingestion / Metadata / Access | `upload_document`, `document_status`, `page_picture`, `passage`, `document_file`, `reprocess_document`, `set_document_access`, `delete_document` |
| `3_Chat` | ChatGPT jaisa chat. Upar documents aur jawab ki language chunne ki row, khaali chat par documents se bane suggestion chips, live agent activity (SSE), numbered sources jo click par document kholte hain, strategy / confidence / latency chips, ek "Evidence and reasoning" panel (Sources, Graph facts, Chunks, Agent steps), 👍/👎. Sidebar mein conversations, export aur delete (modal) | `chat_stream`, `chat`, `suggested_questions`, `page_picture`, `passage`, `conversations`, `export_conversation`, `delete_conversation` |
| `4_Knowledge_Graph` | Type ke rang wala interactive graph aur legend, search, type pills, "Focus on an entity" + depth, entity detail card. Doosra view "How are two connected?" do naamon ke beech ki chain dikhata hai. Admin ke liye Curate tabs: edit, merge, relationships, delete | `graph_subgraph`, `graph_entities`, `graph_entity`, `graph_connection`, `update_entity`, `merge_entities`, `add_relationship`... |
| `5_Evaluation` | Run chalana. 4 KPI tiles (Vector RAG se delta ke saath), teen systems ka comparison table, quality / latency / category charts (har system ka rang fixed) aur per-question table | `run_evaluation`, `evaluation_results`, `evaluation_dataset` |
| `6_Settings` | Service health chips, workspace usage meters, config cards (Models, Retrieval, Agent aur limits), feature on/off chips | `settings`, `health`, `tenant_usage` |
| `7_Chat_with_CSV` | CSV upload, schema/preview, columns dekh kar bane suggested sawaal, generated SQL (edit karke rerun), chart. Dataset delete (modal) | `upload_dataset`, `datasets`, `query_dataset` |
| `8_Users` (admin) | Users table (role, groups, status), edit aur add forms, SSO domain, answer feedback (filter aur export) | `list_users`, `create_user`, `update_user`, `set_sso_domain`, `feedback` |
| `9_Connectors` (admin) | Drive connector cards (status, last-sync chips), Sync now, Remove (modal, "documents bhi delete karo" ke option ke saath), connect form | `connectors`, `create_connector`, `sync_connector`, `delete_connector` |
| `10_Activity` (admin) | Kisne kya kiya aur kab: kind, person aur time ke filter, 50-50 rows ke pages | `activity`, `list_users` |

Reusable parts ([`frontend/components/`](frontend/components)): `ui` (design layer, neeche 17.1), `charts` (Vega-Lite charts), `graph` (graph ki visualisation), `connection` (do entities ke beech ki chains), `chat` (message rendering, documents aur language ki row), `citations` (source buttons), `source_viewer` (document kholne wala dialog), `agent_status` (live steps aur trace).

### 17.1 Look aur feel kahan se aata hai

UI ka design kuch hi files se control hota hai, taaki har page ek jaisa dikhe aur page ki apni file sirf content par focus kare:

| File | Kaam |
|---|---|
| [`frontend/.streamlit/config.toml`](frontend/.streamlit/config.toml) | Theme: violet brand rang, light aur dark dono palettes, font sizes, chart ke rang, upload limit |
| [`frontend/components/ui.py`](frontend/components/ui.py) | Design layer: `page_setup()`, CSS, chips, status chips, empty states, KPI tiles, ingestion stepper, usage meters, suggestion chips, `confirm_dialog()` aur light/dark `theme_switch()` |
| [`frontend/components/charts.py`](frontend/components/charts.py) | Vega-Lite charts (ranked aur grouped bars). Rang entity ke saath jude hain (jaise Vector RAG hamesha ek hi rang), aur har chart ke saath table bhi dikhta hai |
| [`frontend/components/graph.py`](frontend/components/graph.py) | Knowledge graph ki pyvis HTML: node type ke hisaab se rang, legend, light aur dark dono mein |
| [`frontend/assets/`](frontend/assets) | Logo, wordmark aur favicon |

Har page ki pehli line `ui.page_setup(...)` hoti hai. Wo page config, CSS, login check, sidebar (logo, Material icons wale links, user box aur Log out) aur page header ek saath laga deta hai. Admin pages `admin=True` dete hain.

Kuch niyam jo har jagah follow hote hain:

- **Escape:** file name, entity name, email jaisa user ka diya text HTML mein hamesha escape hota hai.
- **Rang akela signal nahi:** status hamesha icon + shabd ke saath dikhta hai (jaise "✓ Completed").
- **Icons CDN se nahi aate:** Material Symbols use hote hain, jo Streamlit ke saath hi aate hain.
- **Delete ke liye modal:** khatarnak kaam `ui.confirm_dialog()` se hote hain. Modal mein us item ka naam dikhta hai aur wo khulte waqt hi usi item se bandh jata hai. `st.popover` isliye nahi, kyunki uska khula hona browser mein bacha rehta hai aur delete ke baad wo agli row ya card par laagu ho sakta tha.
- **Documents table ki selection:** row chunna "row number" hota hai, document nahi. Isliye table ka key list ke ids se banta hai: upload, delete ya filter se list badle to selection reset ho jata hai aur galat document par action nahi hota.
- **Light / Dark switch:** sidebar mein "Theme" ke neeche **Auto / Light / Dark** ka switch hai (login page par upar daayein kone mein). Auto matlab device ki setting follow karo. Choice browser ki cookie `ui_theme` mein yaad rehti hai, isliye agli baar page khulte hi wahi theme aati hai. Logout se choice nahi jaati.
- **Switch andar se kaise chalta hai:** Streamlit light/dark ka faisla browser ke `matchMedia("(prefers-color-scheme: dark)")` se karta hai, aur `afterprint` event aane par dobara poochta hai. `ui.apply_theme()` ek chhota JavaScript chalata hai (`st.html(..., unsafe_allow_javascript=True)`) jo us sawaal ka jawab user ki choice se deta hai aur `afterprint` bhej deta hai. Isse poora UI bina reload ke palat jata hai (reload karte to session ke saath login bhi chala jata) aur sirf usi tab mein badalta hai. Python se bane rang (CSS variables, charts, graph) `ui.theme_type()` se aate hain: chuni hui theme seedha maani jati hai, aur Auto mein device ki asli setting yaad rakhi jati hai (`_next_device_scheme`), kyunki browser forced theme ke dauran apni forced theme hi report karta hai.
- **Is switch ki seema:** ye Streamlit ke andar ke behavior par tika hai, isliye `requirements.txt` mein version pin hai (1.64.0). Agar app ke aage lagi proxy ki Content-Security-Policy inline script rok de, ya koi Streamlit ke apne Settings menu se theme chun le, to Streamlit ke apne widgets device ki setting par hi rahenge, jabki cards aur charts chuni hui theme mein bante hain. Aisa mixed look dikhe to switch ko Auto par rakho. Auto kuch override nahi karta, isliye hamesha safe hai.
- **Dev tip:** `pages/*.py` badalne par Streamlit khud reload karta hai, par `components/*.py` badalne par server restart karna padta hai.

---

## 18. Postgres tables

Migrations [`backend/alembic/versions/`](backend/alembic/versions): `0001_initial_schema`, `0002_features` (ACL, feedback, connectors, datasets, SSO), `0003_account_security`. Models [`backend/app/models/`](backend/app/models) mein hain. Sab tables `UUID` primary key aur `created_at`/`updated_at` rakhti hain.

| Table | Mukhya columns | Kaam |
|---|---|---|
| `tenants` | `name`, `slug`, `sso_domain` (unique), `is_active` | Workspace |
| `users` | `tenant_id`, `email` (unique), `password_hash`, `auth_provider`, `google_sub`, `google_hd`, `groups`, `role`, `is_active`, `last_login_at`, `email_verified`, `sessions_revoked_at` | Users. Google-only account mein `password_hash` NULL |
| `refresh_tokens` | `user_id`, `tenant_id`, `jti_hash`, `expires_at`, `revoked_at`, `replaced_by` | Refresh token rotation aur reuse detection |
| `documents` | `tenant_id`, `uploaded_by`, `filename`, `file_type`, `checksum`, `storage_path`, `status`, `title`, `page_count`, `chunk_count`, `entity_count`, `relationship_count`, `error_message`, `metadata`, `access_groups`, `source`, `connector_id`, `external_id`, `external_modified_at` | Document metadata. `(tenant_id, checksum)` unique |
| `ingestion_jobs` | `tenant_id`, `document_id`, `status`, `stage`, `progress`, `attempts`, `celery_task_id`, `error_code`, `error_message`, `stats`, `stage_history`, `started_at`, `finished_at` | Ingestion ka progress aur history |
| `conversations` | `tenant_id`, `user_id`, `title` | Chat threads |
| `messages` | `conversation_id`, `role`, `content`, `retrieval_strategy`, `confidence`, `latency_ms`, `sources`, `trace` | Chat messages (assistant ke saath poora trace) |
| `message_feedback` | `message_id`, `user_id`, `rating` (+1/-1), `comment` | 👍/👎. `(message_id, user_id)` unique |
| `datasets` | `tenant_id`, `name`, `filename`, `checksum`, `storage_path`, `size_bytes`, `row_count`, `columns`, `access_groups` | Chat with CSV ke datasets |
| `connectors` | `tenant_id`, `type`, `name`, `config`, `encrypted_credentials`, `access_groups`, `status`, `last_sync_at`, `last_error`, `last_sync_stats` | Google Drive connectors |
| `evaluation_runs` | `tenant_id`, `created_by`, `status`, `systems`, `question_count`, `summary`, `error_message`, `finished_at` | Evaluation run |
| `evaluation_results` | `run_id`, `system`, `question_id`, `category`, `question`, `answer`, `expected_strategy`, `selected_strategy`, `correctness`, `faithfulness`, `context_relevance`, `retrieval_recall`, `latency_ms`, `token_usage`, `details` | Har sawaal ka result |
| `audit_logs` | `tenant_id`, `user_id`, `action`, `resource_type`, `resource_id`, `request_id`, `details` | Audit trail |
| LangGraph checkpoint tables | LangGraph khud banata hai | Agent ki conversation memory |

**Email OTP hatne ke baad:** `users.email_verified` column **rakha gaya hai**, kyunki Google account linking (aur SSO domain claims) isi par depend karti hain. Migration `0003_account_security` ka naam purana hai ("email verification and session revocation"); wo ab bhi chalna chahiye kyunki ye wahi columns (`email_verified`, `sessions_revoked_at`) banata hai jo abhi use ho rahe hain.

---

## 19. Code ka map

```
.
|-- docker-compose.yml        saari services, volumes, observability profile
|-- Makefile                  up / down / seed / reindex / test / eval ...
|-- .env.example              saari settings (copy karke .env banta hai)
|-- README.md                 quick start, API list, env variables table
|-- ARCHITECTURE.md           ye file
|-- neo4j/                    schema.cypher (reference), seed.cypher (demo entity graph)
|-- observability/            prometheus.yml, grafana dashboard + provisioning
|-- tests/e2e/                full-stack test (chalte hue stack ke against)
|
|-- frontend/                 Streamlit UI
|   |-- app.py                login / register / reset + navigation
|   |-- pages/                9 pages (section 17)
|   |-- components/           ui (design layer), charts, graph, chat, citations, agent_status
|   |-- assets/               logo, wordmark, favicon
|   |-- .streamlit/config.toml  theme (light + dark), upload limit
|   |-- services/api_client.py  backend ka HTTP client (auto refresh)
|   `-- utils/session.py      session state helpers
|
`-- backend/
    |-- Dockerfile, docker/entrypoint.sh      image aur roles (api / worker / beat / migrate / seed)
    |-- alembic/versions/                     DB migrations
    |-- data/                                 samples/, evaluation/questions.json, datasets/employees.csv
    |-- tests/                                unit/, integration/, evaluation/ aur stubs
    `-- app/
        |-- main.py           app factory, lifespan, middleware, exception handlers
        |-- api/              routers: auth, documents, chat, search, graph_admin, datasets, connectors, evaluation, health
        |-- core/             config, container, dependencies, access, security, crypto, errors, logging, metrics, telemetry
        |-- db/               postgres.py, neo4j.py, redis.py (connections, schema, cache, rate limiter)
        |-- models/           SQLAlchemy models (section 18)
        |-- schemas/          Pydantic request/response models
        |-- services/         business logic (neeche table)
        |-- agents/           workflow.py, state.py, router.py, nodes/, tools/
        |-- retrieval/        vector, graph, hybrid, reranker, retriever, query_parsing, types
        |-- graph/            schema, builder, repository, queries, editor, text2cypher, cypher_validator
        |-- ingestion/        parser, chunker, entity_extractor, relationship_extractor, entity_resolver, embedding, loader, metadata, pipeline
        |-- llm/              client.py (provider wrapper), safety.py (prompt-injection fencing)
        |-- datasets/         store, planner, sql_safety, service (Chat with CSV)
        |-- connectors/       google_drive.py, sync.py
        |-- workers/          celery_app.py, tasks.py
        |-- scripts/          seed_demo, reindex_embeddings, generate_samples
        `-- utils/            chhote helpers: ids, text, tokens
```

[`backend/app/services/`](backend/app/services) ki files:

| File | Kaam |
|---|---|
| `auth_service.py` | Register, login, refresh rotation, logout, users, password forgot/reset |
| `account_tokens.py` | Password-reset token banana aur verify karna |
| `google_login.py` | Sign in with Google ka poora flow |
| `mailer.py` | Mail bhejna (`smtp` / `outbox` / `disabled`) |
| `document_service.py` | Upload, list, reprocess, delete, access groups |
| `chat_service.py` | Conversation, agent chalana, streaming, answer cache, response banana |
| `search_service.py` | Agent ke bina direct search aur graph exploration |
| `feedback_service.py` | 👍/👎 aur kam-rated jawabon ko evaluation questions banana |
| `export_service.py` | Conversation ka Markdown ya PDF export (PDF PyMuPDF se) |
| `evaluation_service.py` | Evaluation harness |
| `quotas.py` | Workspace quotas |
| `audit.py` | Audit log likhna |

---

## 20. Commands aur tests

### 20.1 `make` targets

| Command | Kya karta hai |
|---|---|
| `make up` | `.env` na ho to `.env.example` se bana deta hai, phir `docker compose up --build -d` |
| `make down` | Stack band (volumes bache rehte hain) |
| `make logs` / `make ps` | Logs tail / service status |
| `make build` | Images build |
| `make migrate` | Alembic migrations chalana |
| `make mail` | Newest dev emails (password-reset links) dikhana |
| `make seed` | Demo user (`demo@techcorp.com` / `DemoPassw0rd`) banana aur sample documents asli pipeline se ingest karna |
| `make reindex` | Chunks ko current embedding provider se dobara embed karna |
| `make samples` | Sample corpus dobara generate karna |
| `make test`, `make test-unit`, `make test-integration`, `make test-docker` | Tests ([20.3](#203-tests)) |
| `make lint` | Ruff |
| `make eval` | API se evaluation run (`TOKEN` env var chahiye) |
| `make clean` | Stack aur **saare volumes delete** |

### 20.2 URLs

| Kya | URL |
|---|---|
| App (Streamlit) | http://localhost:8501 |
| API docs (Swagger) | http://localhost:8000/docs |
| Neo4j Browser | http://localhost:7474 |
| Jaeger / Prometheus / Grafana (observability profile) | http://localhost:16686 / :9090 / :3000 |

Code image ke andar bake hota hai (volume se mount nahi). Code badalne ke baad `docker compose up --build -d` (ya `make up`) chalana padta hai, warna purana image hi chalta rahega.

### 20.3 Tests

| Folder | Kya | Kya chahiye |
|---|---|---|
| [`backend/tests/unit/`](backend/tests/unit) | Access control, agent flow, routing aur memory, grading aur verification, retrieval aur fusion, Cypher validator, CSV datasets, extraction aur resolution, parsing/chunking/OCR, prompt safety, security aur config, OpenAI/Bedrock paths, telemetry | Kuch nahi (external services ke bina) |
| [`backend/tests/integration/`](backend/tests/integration) | API, account security, Google login, connectors, graph curation, Neo4j repository, rate limit | Chalte hue Postgres, Neo4j, Redis |
| [`backend/tests/evaluation/`](backend/tests/evaluation) | Evaluation harness | Kuch nahi |
| [`tests/e2e/test_stack.py`](tests/e2e/test_stack.py) | Poora stack, HTTP par | `docker compose up` ke baad chalta stack |

Tests mein asli keys nahi lagti: OpenAI aur Google ke liye stubs hain ([`backend/tests/openai_stub.py`](backend/tests/openai_stub.py), [`backend/tests/google_stub.py`](backend/tests/google_stub.py)), aur mail ek local outbox mein jaati hai ([`backend/tests/mail_outbox.py`](backend/tests/mail_outbox.py)).

---

## 21. Do poore examples

Examples sample corpus (`make seed`) par hain. Exact entities aur facts extractor par depend karte hain, isliye graph ke naam "jaise" ke taur par samjho.

### 21.1 Document upload: kaun si service kya karti hai

Maan lo aap [`team-directory.md`](backend/data/samples/team-directory.md) upload karte ho.

```
1. Browser      Streamlit page par file choose karta hai                          [frontend]
2. frontend     POST /documents/upload ko backend ke paas bhejta hai              [frontend -> backend]
3. backend      JWT check, rate limit, file validate, checksum, quota check
                File uploads volume mein save, Postgres mein documents(PENDING)
                aur ingestion_jobs(QUEUED), job Redis queue "ingestion" mein      [backend, postgres, redis]
                -> 202 Accepted
4. celery-worker  Redis se job uthata hai, file uploads volume se padhta hai
                parse -> chunks -> entities aur relations nikalta hai
                (LLM key ho to LLM se, warna rules se)                           [celery-worker, (LLM)]
                Jaise: Rahul -WORKS_FOR-> TechCorp, Amit -REPORTS_TO-> Rahul,
                       Amit -USES-> Kafka, Neha -USES-> FastAPI,
                       Data Platform Team -BELONGS_TO-> Engineering Department
                Neo4j mein Document, Chunks, Entities, relationships likhta hai
                Embeddings banakar chunks par set karta hai                       [neo4j]
                Postgres mein stage/progress har step par update                  [postgres]
                Aakhir mein documents(COMPLETED), cache version bump              [postgres, redis]
5. frontend     Har kuch second GET /documents/{id}/status se progress bar chalata hai
                Complete hone par chunk/entity/relationship counts dikhata hai
```

### 21.2 Sawaal: "Who reports to Rahul?"

Ye evaluation set ka sawaal `Q17` hai (expected strategy: `GRAPH`).

```
1. frontend       POST /chat/stream (SSE khula rehta hai)
2. backend        Rate limit, daily quota check, scope compute (kaun se documents visible)
                  User ka message Postgres mein save, pehla sawaal, answer cache miss
3. analyze_query  Relation hint: REPORTS_TO, expected answer type: Person
                  "Rahul" Neo4j mein linked (Person)
                  Policy: relation hint + linked entity + ek hi relation => GRAPH
4. graph_search   Rahul ke aaspaas REPORTS_TO facts:
                    Amit -REPORTS_TO-> Rahul, Priya -REPORTS_TO-> Rahul, Neha -REPORTS_TO-> Rahul
                  Answer candidates: Amit, Priya, Neha. Har fact ke saath evidence chunk
5. grade_context  Answer candidates mile => graph signal 1.0 => grade upar => "sufficient"
                  (LLM grader ki zaroorat nahi padi)
6. generate       "Amit, Priya, Neha. [1]" aur supporting facts, citations ke saath
                  (LLM mode mein LLM token-by-token stream karta hai, offline mein extractive)
7. verify_answer  Har claim evidence mein mila, citations valid => passed, confidence nikalta hai
8. finalize       History aur focus entities (Rahul) memory mein; bhaari data checkpoint se saaf
9. backend        Assistant message Postgres mein, metrics, LLM tokens daily quota mein
                  "completed" event => UI answer, citations, trace dikhata hai
```

Agla sawaal "Which technologies does he use?" jaise follow-up par `analyze_query` focus entities se "he" ko resolve karne ki koshish karta hai.

### 21.3 Jab jawab nahi hai: "What is the budget of Project Beta?"

Ye `Q37` hai (category `unanswerable`). Documents mein kahin budget nahi likha.

```
1. analyze_query  Project Beta linked ho sakta hai, par "budget" koi relation ya entity nahi hai
2. retrieval      Jo bhi strategy chuni gayi, Project Beta ke baare mein chunks/facts milte hain
3. grade_context  Information gate: "budget" evidence mein 34% se kam mila (yahan zero)
                  => grade zabardasti ~0.25 => "insufficient" (LLM bhi ise pass nahi kara sakta)
4. rewrite_query  Query badli, strategy escalate (ladder), dobara retrieval. Max 3 baar
                  Har baar "budget" evidence mein nahi aata => phir insufficient
5. generate       context sufficient nahi => fixed jawab:
                  "I don't have enough information in the uploaded knowledge base to answer this reliably."
                  Sources khali
6. verify_answer  Skip (insufficient-evidence jawab), confidence 0.0
```

Yahi app ka sabse bada safety feature hai: **galat jawab dene se behtar hai ki wo saaf bole ki jawab nahi hai.** Evaluation mein bhi `unanswerable` sawaal par sahi behaviour wahi hai.

---

## 22. Dhyan dene wali baatein

Ye cheezein code padhte waqt dikhi. Inme se kuch bug nahi, design ke trade-offs hain; kuch chhoti rough edges hain.

1. **Password sign-up par email "verified" nahi hoti.** Ab verification flow nahi hai, to `email_verified=False` rehta hai. Aise user ko same email se Google sign-in ke liye pehle **Forgot password** karna padega (mailbox prove hota hai), phir Google link hoga. Ye pre-account hijacking se bachne ke liye jaanbujhkar hai.
2. **Offline mode ki quality limited hai.** Embeddings lexical hain aur extraction rule-based, to naye ya anokhe vocabulary par recall kam ho sakta hai. Production ke liye LLM mode chuno.
3. **Neo4j Community mein ek hi database hota hai.** Tenant isolation application code se enforce hoti hai (har query par `tenant_id`). Isliye Neo4j ko seedha access dene ke raaste (Browser par `7474/7687` bahar publish hain) production mein band rakho ya network se restrict karo.
4. **Logout wale access token ki denylist check Redis error par "fail open" hai** (`is_access_token_revoked` error par `False` deta hai). Redis down ho to logout kiya hua access token apni expiry (max 30 min) tak chal sakta hai. Rate limit aur quota ke checks iske ulat **fail closed** hain (503).
5. **`ENCRYPTION_KEY` khali ho to `JWT_SECRET_KEY` se banti hai.** JWT secret rotate karte hi saved connector credentials decrypt nahi honge. `ENCRYPTION_KEY` alag se set karo.
6. **Provider badalne par `make reindex` zaroori hai** ([section 3.3](#33-provider-badalne-par-make-reindex-kyun)).
7. **Graph curation ki limit:** delete kiye hue entity/relationship us document ke re-process par wapas aa jaate hain jo unhe state karta hai ([section 15](#15-graph-curation)).
8. **Ingestion progress bar thodi peeche ja sakti hai** (85% se 70%), kyunki `EMBEDDING` ka percent `BUILDING_GRAPH` se chhota hai par wo uske baad chalta hai. Sirf display ka mamla hai.
9. **Answer cache sirf pehle sawaal ke liye hai,** aur "answer" khali na ho aur retrieval errors na hon tab hi store hota hai.
10. **Chat with CSV mein ek query ek hi dataset par chalti hai** (table ka naam `data`), datasets ke beech join nahi.
11. **Agar Postgres checkpointer start na ho** to agent in-memory memory par chalta hai, aur restart par conversations ki agent-memory chali jaati hai (messages Postgres mein rehte hain).
12. **Prometheus ka data persist nahi hota** (compose mein volume nahi). Dashboard history restart par reset ho jaati hai.
13. **Evaluation ke 38 sawaal sample corpus ke liye hain.** Apne documents par comparison ke liye apne questions banane honge ([section 14](#14-evaluation) ka feedback export is mein madad karta hai).
14. **`.env.example` mein placeholder passwords hain** (`change-me-...`). Wahi `make up` ke time `.env` mein copy ho jaate hain, to production se pehle badalna mat bhoolo.

---

## 23. Glossary

| Shabd | Matlab |
|---|---|
| **RAG** | Retrieval-Augmented Generation: LLM ko jawab dene se pehle documents se relevant text dhoondhkar dena |
| **GraphRAG** | RAG, jisme text ke saath knowledge graph (entities aur relations) bhi use hota hai |
| **Agentic** | Ek workflow jo khud decide karta hai (strategy chunna, evidence jaanchna, dobara try karna) |
| **Tenant / Workspace** | Ek organisation ka alag data ka dabba. Ek tenant doosre ka data nahi dekhta |
| **Chunk** | Document ka chhota tukda (default 800 tokens) jise embed aur cite kiya jaata hai |
| **Embedding** | Text ka numbers (vector) mein roop, jisme milte-julte matlab wale text paas-paas aate hain |
| **Entity / Relationship** | Graph ka node (Person, Project...) / do nodes ke beech ka rishta (`MANAGES`...) |
| **Vector index / HNSW** | Nearest embeddings jaldi dhoondhne ka index. HNSW ek approximate (ANN) algorithm hai |
| **Exact k-NN** | Saare chunks se seedha distance nikalkar sabse paas wale chunna. Chhote data par sahi aur kaafi tez |
| **BM25 / full-text** | Keyword-based search (Lucene), shabdon ke match par |
| **RRF** | Reciprocal Rank Fusion: alag-alag ranked lists ko ek mein jodne ka tareeka |
| **Reranker** | Fusion ke baad results ka order phir se behtar karne wala step |
| **Text2Cypher** | LLM se natural-language sawaal ko Cypher (Neo4j query language) mein badalwana |
| **Coreference** | "that project", "he" jaise shabdon ko asli naam se jodna |
| **Grounded** | Jawab ke har claim ke peeche evidence hona |
| **Abstain** | Evidence kam hone par jawab dene se mana karna |
| **SSE** | Server-Sent Events: server se browser tak ek khuli connection par events ka stream |
| **Celery** | Background tasks chalane ka framework (yahan broker Redis) |
| **Checkpointer** | LangGraph ki conversation memory ko database mein save karne wala |
| **Idempotent** | Kaam dobara chalane par bhi wahi result, koi nuksan nahi |
| **Fail closed / fail open** | Dependency down hone par request ko rok dena / chalne dena |
| **JWT, Argon2, Fernet** | Signed login token / password hashing / symmetric encryption (connector credentials ke liye) |
| **OIDC, PKCE** | Google login ka standard protocol / authorization code ko chori se bachane ka extra step |
| **DuckDB, Parquet** | Embedded analytics database / columnar file format (CSV data yahan store hota hai) |
| **Heuristic mode** | LLM ke bina rule-based tareeke se kaam karne ka offline mode |

---

*Ye file code se likhi gayi snapshot hai. Jab bhi services, defaults, ya agent ke steps badlein, to is file ke us section ko update karna. Chalane ke commands aur API ki poori list [`README.md`](README.md) mein bhi hai.*
