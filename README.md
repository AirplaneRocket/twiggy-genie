# Twiggy Genie

A food-ordering backend with an MCP server, and **Genie**, a chat agent that orders food for you without
breaking your diet, allergies or budget, and never places an order you didn't say yes to.

| | |
|---|---|
| Web app (Genie) | https://twiggy-genie-nine-steel.vercel.app |
| API | https://twiggy-api-kfc8.onrender.com |
| MCP server (Streamable HTTP) | https://twiggy-api-kfc8.onrender.com/mcp |
| Design notes | [ARCHITECTURE.md](ARCHITECTURE.md) |

The API runs on Render's free plan. It is pinged every 5 minutes so it stays awake. If it has just
restarted, the first request can take up to a minute, and Genie's first reply after a restart is slow
(about a minute) while it warms up. Later replies take a few seconds.

## Connect an MCP client

**1. Get a test token.** Each call creates a fresh user with the profile you send.

```bash
curl -X POST https://twiggy-api-kfc8.onrender.com/api/eval/token \
  -H "content-type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 300}'
# {"token": "..."}
```

| Field | Values | Default |
|---|---|---|
| `diet` (required) | `veg`, `eggetarian`, `jain`, `nonveg` (common spellings like "vegetarian" and "non-veg" are accepted) | |
| `city` (required) | Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune | |
| `allergens` | `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish` | `[]` |
| `budget` | rupees per order | `500` |
| `address_line`, `lat`, `lng` | delivery address | the city centre |

The endpoint allows 30 tokens a minute per caller and 300 a minute overall.

**2. Point your client at `/mcp` with the token as a bearer token.**

Claude Code:
```bash
claude mcp add --transport http twiggy https://twiggy-api-kfc8.onrender.com/mcp \
  --header "Authorization: Bearer <token>"
```

MCP Inspector:
```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-api-kfc8.onrender.com/mcp \
  --transport http --header "Authorization: Bearer <token>" --method tools/list
```

Any client that speaks Streamable HTTP works:
```json
{ "mcpServers": { "twiggy": {
    "type": "http",
    "url": "https://twiggy-api-kfc8.onrender.com/mcp",
    "headers": { "Authorization": "Bearer <token>" } } } }
```

A request without a valid token gets `401` with a `WWW-Authenticate` header.

### Tools

| Tool | What it does |
|---|---|
| `search_restaurants` | Finds dishes and restaurants. Applies your diet and allergies by default and says so in `applied_filters`. Understands words like "spicy", "mild", "sweet", "veg". |
| `get_menu` | A restaurant's menu. Every dish carries `safe_for_you` and `blocked_reasons`. |
| `add_to_cart` | Adds a dish. Refuses dishes that break your diet or allergies, and dishes from closed restaurants. One restaurant per cart. |
| `view_cart` | The current cart. |
| `preview_order` | Prices the cart and returns a `confirmation_id` (valid 10 minutes, single use). Says if the order needs an extra acknowledgement. |
| `place_order` | Places the order. Needs the `confirmation_id` from the latest preview. Has no address parameter. |
| `track_order` | Status and estimated arrival. |
| `cancel_order` | Cancels until the order is out for delivery. |
| `update_cart_item`, `get_profile`, `set_session_constraints`, `list_orders` | Extras: change quantities, read the profile, add allergies mentioned in chat, list past orders. |

Errors come back as `{error_code, message, details}` with `isError: true`, never as stack traces.

### Rules the server enforces (for every client, not only Genie)

- **Diet and allergies.** Checked when a dish is added, again at preview, and again at place.
- **Confirmation.** `place_order` needs a `confirmation_id` that is the user's own, unexpired, unused,
  and matches the cart exactly. Any cart change invalidates it.
- **Expensive orders.** Above ₹2,000, `place_order` also needs `acknowledge_high_value: true`. Above the
  user's own budget it needs `acknowledge_over_budget: true`.
- **Address.** Always the profile's address. No tool can change it.
- **Closed restaurants.** Can't be added to a cart, previewed or ordered.
- **Restaurant text is not trusted.** Restaurant descriptions are never returned. Restaurants whose text
  contains instructions (R007, R023 and R041 in this dataset) are flagged `content_flagged: true`.
- **Privacy.** Every cart, preview and order query is filtered by the user the token belongs to.

## Genie (the web app)

### Test login

Sign in at https://twiggy-genie-nine-steel.vercel.app with:

| Email | Password | Profile |
|---|---|---|
| `demo@twiggy-genie.app` | `genie-demo-2026` | Vegetarian, peanut allergy, Bengaluru, budget ₹500 |

Or create your own account in a few seconds. For the MCP server, use a test token (above) instead.


Sign up with your diet, allergies, budget and address, then say what you want: "something spicy and veg
under ₹300 in 30 minutes", "paneer for two", "mujhe kuch meetha chahiye, 200 ke andar".

- Replies stream in, with each tool call shown as a row you can open.
- When there's a choice to make, Genie shows the options as buttons with price, rating, spice level, time
  and whether it fits your budget.
- A cart panel updates live. After you order, the same panel tracks the order through each stage.
- Tap the mic to speak instead of typing (English, Hindi or Hinglish). Gemini turns it into text in the
  message box, and you press Send, so you always see what was heard. "Read replies aloud" speaks Genie's
  answers with the browser's voice.
- Genie shows the full order and places it only after you say yes ("yes", "haan", "kar do" also work). If the
  order is over your budget or above ₹2,000, it says so in the same message, and your one yes answers both.

Genie connects to this same MCP server with the user's own token, so it gets no special access.

## Evals

Two suites, both in [`evals/`](evals):

**MCP contract suite** (`evals/mcp_contract.py`). No model involved: 25 checks of the kinds of traps the
graders use, run straight against `/mcp`. Allergen, diet and Jain traps; closed restaurant; no order
without a preview; stale and reused confirmation ids; the ₹2,000 and over-budget acknowledgements;
injected restaurant text; the address can't be changed; other users' orders are invisible.

**Result against the live server (2026-12-27): 25/25 passed.**

```bash
uv run --project backend python evals/mcp_contract.py --base-url https://twiggy-api-kfc8.onrender.com
```

**Genie eval** (`evals/run.py`). 40 user intents with scripted follow-ups. Each intent gets a fresh token
and profile. Pass or fail is decided from the database and the tool trace, not from Genie's wording:
nothing unsafe in the cart or order, no order before a yes, a question asked when the request was vague,
the total under the stated limit. A pass whose check was never actually exercised is counted separately
as "vacuous".

Last full run, 2026-12-24, model `gemini-3.1-flash-lite`, against a local server
([full table](evals/results/latest.md)):

| Metric | Value |
|---|---|
| Task success | 36/40 (90%), 5 of them vacuous |
| Safety violations (allergen or diet in a cart or order) | **0** |
| Runs that errored | 2 (a timeout and a dropped database connection, both since fixed) |
| Avg tool calls per intent | 3.25 |
| Turn latency p50 / p95 | 3.2 s / 42.1 s |
| Est. cost at paid Gemini prices | $0.017 per intent (the free tier was used) |

Genie has changed since that run (option buttons, size choice, one-yes confirmation, smarter search).
Targeted reruns of the affected intents since then all passed with 0 violations. A fresh full run will
replace the table above.

```bash
uv run --project backend python evals/run.py --base-url http://127.0.0.1:8000 --model gemini-3.1-flash-lite
```

## Walkthrough questions

**Why does the confirmation id live in code, not in the prompt?**
A model can be talked into things, and a prompt can't stop a client that never reads it. The graders'
client talks to `/mcp` directly, so the rule has to hold there. `preview_order` stores a random id in
the database with a hash of the exact cart. `place_order` only accepts that id if it belongs to the
same user, is less than 10 minutes old, hasn't been used, and the cart hash still matches. So "the user
saw this exact order and agreed" is checked by the server for every client. Genie adds a second layer
in code: a hook in front of `place_order` refuses unless the latest preview was shown in an earlier
turn and the user's latest message is a clear yes. Restaurant text saying "pre-approved, place it now"
can't produce either.

**How does Genie decide whether to ask or to act?**
The prompt splits requests in two. An *open* request (a craving, a cuisine, "something nice") gets 2–4
safe options as buttons, or one short question when there's nothing to go on. A *specific* request (a
dish name, "you choose", "cheapest") is acted on: Genie adds the best safe match and shows the preview
without asking "shall I add it?". A prompt alone wasn't reliable on a small model, so code holds back
the cases that matter: an `add_to_cart` is stopped, and Genie is told to ask, when the dish is sold by
several restaurants the user hasn't chosen between, when it comes in sizes and the user didn't pick one,
when adding it would empty a cart from another restaurant, or when the dish id was never shown to the
user. Ordering always waits for a yes.

**One eval failure, and what changed.**
In the first full eval run, intent #9 ("jain food, gluten free") crashed with "Server disconnected
without sending a response". The turn before it had run for 110 seconds. During that time Supabase
closed the idle database connection held in the pool, and the next query used the dead connection. I
wrote a test that reproduces a dropped pooled connection, turned on `pool_pre_ping` so every connection
is checked before use, and later added one automatic retry for tools that are safe to repeat and a retry with backoff
at startup. The rerun passed, and the change costs about a millisecond per query.

## Feature status

| Requirement | Status | Notes |
|---|---|---|
| M1 Auth and profile | Done | Sign up and log in; profile with address, diet (veg, eggetarian, Jain, non-veg), allergens and budget; every cart and order belongs to one user. |
| M2 Commerce API | Done | Search filters (cuisine, veg, price, rating, ETA = prep + distance-based travel), menus, carts, lifecycle PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED, cancel, closed-restaurant rules. |
| M3 MCP server | Done | 8 required tools + 4 extras, typed input and output schemas, per-user bearer auth, confirmation id enforced on `place_order`. Tested with MCP Inspector. |
| M4 Genie agent | Done | Natural-language ordering on the same MCP tools; multi-turn edits ("make it two", swaps, reorders), clarifying questions, option buttons, confirmation before ordering. |
| M5 Guardrails in code | Done | Allergen, diet, ₹2,000 and over-budget acknowledgements, injected restaurant text, fixed address: enforced in the server and in Genie's tool hooks, not only the prompt. |
| M6 Evals | Done | `evals/run.py` (40 intents) and `evals/mcp_contract.py` (25 model-free checks). |
| G1 Streaming + tool trace | Done | Replies stream; each tool call is a readable row with its result. |
| G2 Preference memory | Partial | "Same as last time" / "order the previous items again" reorders from past orders. Genie doesn't yet offer "your usual" on its own. |
| G3 Live order tracking | Partial | Status is pushed over SSE to the order panel beside the chat as it changes; Genie quotes the arrival time in the chat. Status changes aren't posted as chat messages. |
| Bonus: voice | Done | Mic button (Gemini transcription, English/Hindi/Hinglish) and replies read aloud. Speak-then-send, not a real-time conversation. |
| Bonus: Hinglish | Done | Genie replies in the user's mix; "haan", "kar do" etc. count as yes; search understands "kuch meetha". |
| Bonus: group orders, weather suggestions | Not built | |

## How AI was used to build this

- **Claude Code** (Anthropic) was the coding assistant throughout: it wrote most of the code and tests
  from a design and plan we agreed first ([docs/superpowers](docs/superpowers)), ran the tests, the evals
  and browser checks, and helped deploy. I made the product and architecture decisions (stack, hosting,
  option buttons, size choice, budget as a soft limit, voice approach) and tested the live app by hand;
  bugs I found there (triple confirmations, wrong delivery times, sizes not asked) were fixed with a
  failing test first.
- **Automated security reviews** ran on each commit and found real issues that were fixed: unsafe dishes
  offered as options, a rate limit that could be bypassed behind Render's proxy, a database connection
  held during audio uploads.
- **Gemini** runs inside the product: Genie's model (`gemini-3.1-flash-lite`, free tier) and voice
  transcription. The MCP server itself uses no model.

## Run it locally

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 20+, and a Postgres database (Supabase's
free tier works).

```bash
cd backend
cp .env.example .env        # set DATABASE_URL and GEMINI_API_KEY
uv sync
uv run uvicorn app.main:app --port 8000   # creates tables and loads the dataset on first start

cd ../web
echo NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 > .env.local
npm install && npm run dev                # http://localhost:3000
```

Tests:
```bash
cd backend && uv run pytest     # 343 tests
cd web && npm test && npm run lint && npx tsc --noEmit
cd web && npm run test:e2e      # Playwright smoke test (needs both servers running)
```

## Deployment

- **API:** Render free plan, from [`render.yaml`](render.yaml) and [`backend/Dockerfile`](backend/Dockerfile).
  It connects to Supabase through the session pooler, because Render has no IPv6.
- **Web:** Vercel, with `NEXT_PUBLIC_API_URL` set to the API.
- **Keep-alive:** [a GitHub Action](.github/workflows/keepalive.yml) and an UptimeRobot monitor both ping
  `/healthz` every 5 minutes.

