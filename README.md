# ProcureFlow

[![CI](https://github.com/Kumkum15/procureflow/actions/workflows/ci.yml/badge.svg)](https://github.com/Kumkum15/procureflow/actions/workflows/ci.yml)

An AI agent for purchase approvals. An employee types what they need in plain words. The agent
extracts the details, the app compares suppliers and checks budget and policy, and a manager
decides. Only a manager's approval creates a purchase order (PO). Finance then matches the
supplier's invoice against that PO.

**The main idea:** the language model reads and writes text, and nothing else. Totals, supplier
scores, budget checks and invoice matching are plain Python, and the agent has no code that can
approve a request or create a PO.

![A manager reviewing a recommendation, its risks and the supplier scores](docs/images/manager-approval.png)

## How it works

```mermaid
flowchart LR
    user["Browser<br/>Jinja2 + HTMX"] -->|"HTML or JSON"| api["FastAPI<br/>login, roles, rules"]
    api -->|"queue a job, return 202"| redis[("Redis<br/>queue, cache, rate limits")]
    redis --> worker["arq worker<br/>LangGraph agent"]
    worker -->|"extract, explain"| llm["LLM<br/>OpenAI or mock"]
    worker --> db[("PostgreSQL<br/>app data, paused runs")]
    api -->|"approval and PO in one transaction"| db
```

The agent runs these steps. It stops at the two "wait" steps, for days if needed, and its state is
kept in PostgreSQL.

```mermaid
flowchart TD
    extract["extract (LLM)"] -->|"details missing"| ask["ask one question"]
    ask --> answer{{"wait for the answer"}}
    answer --> extract
    extract -->|"details complete"| analyse["analyse (Python)<br/>score suppliers, check budget and policy"]
    analyse --> explain["explain (LLM)"]
    explain --> save["save recommendation"]
    save --> manager{{"wait for the manager"}}
    manager --> finish["finish"]
    extract -.->|"unusable answer"| fail["fail with a clear message"]
    analyse -.->|"no suitable supplier"| fail
    explain -.->|"unusable answer"| fail
```

## Run it

You need Docker with Docker Compose, and Git. You do not need Python or an API key.

**1. Get the code**

```
git clone https://github.com/Kumkum15/procureflow.git
cd procureflow
```

**2. Create `.env` with random secrets**

Windows PowerShell:

```powershell
$text = Get-Content .env.example -Raw
foreach ($name in 'POSTGRES_PASSWORD', 'JWT_SECRET') {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secret = -join ($bytes | ForEach-Object { $_.ToString('x2') })
    $text = $text.Replace("$name=change-me", "$name=$secret")
}
[IO.File]::WriteAllText("$PWD\.env", $text)
```

macOS or Linux:

```bash
for name in POSTGRES_PASSWORD JWT_SECRET; do
  echo "s/^$name=change-me/$name=$(openssl rand -hex 32)/"
done | sed -f /dev/stdin .env.example > .env
```

**3. Start it**

```
docker compose up -d --wait
```

The first start takes a few minutes. When the command finishes, open <http://localhost:8000>. The API documentation is at
<http://localhost:8000/docs>.

To stop, run `docker compose down`. Your data is kept.

### Demo logins

The password for every account is `ProcureDemo!2026`.

| Email | Role | Department |
|---|---|---|
| `employee@procureflow.example` | Employee | Engineering |
| `manager@procureflow.example` | Manager | Engineering |
| `manager2@procureflow.example` | Manager | Engineering |
| `ops.employee@procureflow.example` | Employee | Operations |
| `ops.manager@procureflow.example` | Manager | Operations |
| `finance@procureflow.example` | Finance | Finance |
| `admin@procureflow.example` | Admin | Finance |

### Try this

1. As `employee`, submit `20 laptops under ₹60,000 each, needed in 2 weeks`.
2. As `manager`, open the request, read the scores and risks, and approve it.
3. As `finance`, open the new PO and enter an invoice with a quantity of 21.
4. As `admin`, open the audit log.

### Use OpenAI instead of the mock

By default a rule-based mock stands in for the language model. It is free and always gives the same
answer. To use OpenAI, set these in `.env` and run `docker compose up -d` again:

```
LLM_PROVIDER=openai
OPENAI_API_KEY=your-key
```

A request normally makes two API calls, or three if the agent asks a question.

## Tests

```
docker compose run --rm test
```

The tests use a real PostgreSQL and Redis, always use the mock, and need no key. They cover:

- **Approvals:** two at the same moment, double approval, self-approval and the exact budget limit
- **Agent:** invalid model output, prompt injection, a worker stopped mid-run, and a restart while
  waiting for a manager
- **Invoices:** every kind of mismatch, and duplicates entered at the same moment
- **Access:** every non-public endpoint needs a login, and every change needs a CSRF token

GitHub Actions runs the same tests on every push.

## Design decisions

| Decision | Reason |
|---|---|
| Approval happens in the API, outside the agent | One transaction locks the request, then the budget, and saves the decision, reservation, PO and audit entry together. The agent resumes only after that commit. |
| Row locks, backed by database constraints | Two approvals cannot spend the same budget. Even with a bug, a `CHECK` blocks overspending and a unique key blocks a second PO. |
| Status rules live in the model | Every assignment to `request.status` is checked, so no service can skip the state machine by accident. |
| Jobs only say "move request 5 forward" | The worker reads the database to decide what to do, so a repeated or late job does no harm. A check every minute finds lost jobs. |
| Model output is untrusted | It must match a strict Pydantic schema. The app retries once, then fails with a clear message. |
| Python picks the supplier before the model sees supplier notes | A prompt injection in those notes cannot change the choice. |
| Money is stored as whole paise | Floats cannot hold every decimal amount exactly. |
| Cache keys contain a version number | Changing a quote raises the version, so old entries are never read again. The agent always reads current data from PostgreSQL. |
| HTMX instead of React | The pages are forms and tables. There is one codebase, and permission rules stay on the server. |

Supplier scores weight price at 50%, delivery at 30% and rating at 20%. Purchase limits are in
[`app/domain/policy.py`](app/domain/policy.py).

## Performance

With the supplier cache on, the supplier list served about 29% more requests per second, with about
31% lower p95 latency. This was measured with k6 on one laptop.
[Method, numbers and limits](docs/benchmark.md)

## Known limits

- A second invoice for the same PO with a different number is not flagged as double billing.
- Logging out clears the cookie, but a stolen token works until it expires, after 30 minutes at most.
- A database trigger protects the audit log from the app, but not from a database superuser. The
  demo setup connects as one, so production would need a separate, limited database user.
- The app checks that an explanation names the chosen supplier. It cannot catch every misleading
  sentence, so managers also see the calculated scores.
- If Redis is down, login works without rate limits.
- Budget stays reserved after approval. Cancelling a PO is not supported.
- Each request covers one type of item, and each PO expects one invoice. Amounts are in rupees,
  without GST.
- Users and budgets come from the seed data. Quotes can be edited only through the API.

## Project structure

```
app/domain/     business rules in plain Python, with no database or model access
app/services/   database transactions and permission scoping
app/agent/      LangGraph graph, prompts, output checks and model providers
app/api/        JSON endpoints
app/web/        HTML pages
app/worker.py   background jobs
alembic/        database migrations
k6/             load tests
```

Good places to start reading: [`app/services/approvals.py`](app/services/approvals.py),
[`app/agent/graph.py`](app/agent/graph.py) and
[`tests/test_approvals.py`](tests/test_approvals.py).

## License

[Apache 2.0](LICENSE)
