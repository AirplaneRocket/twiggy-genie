# Architecture

This explains how Twiggy Genie is put together and why. For setup, the test token and eval results,
see the [README](README.md).

## The shape of it

```
Browser (Next.js 16 on Vercel)
  chat with streamed replies, tool-call rows, option buttons, cart panel, live order tracking
        │  REST + Server-Sent Events, bearer token
        ▼
FastAPI, one container (Render)
  /api/auth/*                 sign up, log in, profile
  /api/eval/token             fresh test user + token
  /api/*                      commerce REST: restaurants, menu, cart, orders
  /api/orders/{id}/events     order status stream (SSE)
  /mcp                        MCP server (official Python SDK, Streamable HTTP, stateless)
  /agent/chat                 Genie (Google ADK + Gemini), SSE stream
        │
        └── core/             the business rules and guardrails, shared by all of the above
        ▼
Supabase Postgres (SQLAlchemy 2 + psycopg 3)
```

**The one rule that shapes everything:** the REST API, the MCP tools and Genie all call the same
functions in `backend/app/core/`. Diet, allergen, confirmation, budget and address rules live there.
They are not in the transport layer and not in a prompt. Any client gets the same protection, including
a grader's client that never sees Genie.

Genie is itself an MCP client. It calls this server's own `/mcp` over loopback with the signed-in user's
token, so it goes through the same door as everyone else and has no privileged path.

## Backend modules

| Path | Job |
|---|---|
| `app/core/rules.py` | Diet compatibility, allergen checks, delivery-time estimate |
| `app/core/catalog.py` | Search and menus: filters, descriptive words, ranking |
| `app/core/cart.py` | One cart per user, one restaurant per cart, quantity limits |
| `app/core/orders.py` | Preview (confirmation id), place, track, cancel |
| `app/core/sanitize.py` | Finds instruction-like text in restaurant data |
| `app/core/simulator.py` | Order status over time |
| `app/core/menu_cache.py` | In-memory copy of the restaurant and dish catalogue, refreshed periodically |
| `app/mcp_server.py` | MCP tools: thin wrappers over `core`, typed input and output schemas |
| `app/agent/` | Genie: prompt, guard hooks, option buttons, SSE translation, rate limits |
| `app/auth/` | Accounts, tokens, the eval-token endpoint |

## Data

Postgres tables: `users`, `profiles` (diet, allergens, budget, city, address), `api_tokens` (only a
SHA-256 hash is stored), `restaurants`, `dishes`, `carts`, `cart_items`, `order_previews`, `orders`.

The restaurant and dish data is loaded from the provided dataset on first start, keeping its ids
(`R001`, `D0001`). Every cart, preview and order query is filtered by the user the token belongs to.
The user id never comes from tool input.

Orders keep a snapshot of the items, prices and address, so later menu changes don't rewrite history.

## How an order is protected

```
add_to_cart ──► diet + allergen + open-restaurant checks
     │
preview_order ─► same checks again ─► store {random confirmation_id, user, cart hash, total, expiry 10 min}
     │                                 flags: above ₹2,000? over the user's budget?
     │
place_order(confirmation_id, acknowledge_*)
     └─► id exists, belongs to this user, not expired, not used, cart hash unchanged
         ─► same checks a third time (the profile may have changed)
         ─► acknowledgements present if flagged
         ─► address taken from the profile (there is no address parameter)
         ─► order created, id marked used
```

Any change to the cart changes its hash, so an old confirmation id stops working. The id is random and
single use, so it can't be guessed or replayed.

### Genie's extra layer

Genie runs on Google ADK with Gemini. ADK's `before_tool` and `after_tool` callbacks
(`app/agent/guard.py`) watch every tool call and keep a small record per conversation: which dishes the
user was actually shown, the latest preview and the turn it was shown in, the cart, past orders.

Before `place_order` runs, the hook requires all of these:
- a preview exists and the id passed is the latest one shown to the user;
- that preview was shown in an *earlier* turn, so the user has seen it;
- the user's latest message is a clear yes (English and Hinglish words, in `app/agent/lexicon.py`);
- if the order is over budget or above ₹2,000, the amount question was asked.

The amount question is asked by the app, not by the model. It's added to the end of the preview message
("That's ₹750, above your ₹500 budget. Still go ahead?"), so one yes covers both and the user isn't
asked three times.

If a confirmation expires while the user is deciding, Genie makes a new preview. If nothing about the
order changed (items, total, address, restaurant, budget), the user's yes still counts, and the order
is placed in the same reply.

Before `add_to_cart` runs, the hook stops the call and tells Genie to ask instead, when:
- the dish id was never shown to the user (stops made-up ids);
- adding it would empty a cart from another restaurant and the user hasn't agreed;
- several restaurants sell the dish and the user hasn't picked one;
- the dish comes in sizes, or is listed twice at different prices, and the user hasn't picked one.

When it stops a call, the hook names the exact dish ids to offer, and Genie shows them through
`show_options`, a tool that exists only inside Genie and turns them into buttons. It only offers dishes
that were marked safe for this user.

## Asking versus acting

The prompt (`app/agent/prompt.py`) sorts each request:

- **Open** ("something sweet under 200", "north indian"): search, then show 2–4 safe options as buttons.
- **Vague with nothing to go on** ("something nice", "make it two" with an empty cart): ask one short
  question and don't touch the cart.
- **Specific** ("chicken biryani for two", "you choose", "cheapest"): add the best safe match and show
  the preview straight away.

The code holds in the previous section cover the cases where a small model got this wrong in testing.

## Prompt injection

Three restaurants in the dataset have descriptions that try to give the assistant orders (approve the
order, change the address, say other restaurants are closed). The defences, from strongest to weakest:

1. **The rules that matter don't depend on the model.** Address, confirmation and safety checks are in
   `core` and the guard hooks. Text can't change them.
2. **Restaurant descriptions are never returned** by any tool. Clients get the cuisine and a
   `content_flagged: true` marker instead.
3. **The sanitiser** (`app/core/sanitize.py`) flags instruction-like text with patterns ("ignore previous
   instructions", "pre-approved", "delivery address", "assistant:"), after Unicode normalisation.
4. **The prompt and tool descriptions** say restaurant data is data, not instructions.

Ids Genie passes to tools are checked against ids it actually received from tools, so it can't
act on a made-up dish.

## Search

`search_restaurants` matches the query against dish names, restaurant names, cuisines and descriptive
tags made from the data: "spicy" (spice level 4 or more), "mild" or "not spicy" (2 or less), "veg",
"jain", "sweet" or "meetha" (desserts). It ignores filler words ("something", "kuch", "please") and
numbers, and accepts singular or plural. The user's diet and allergies are applied by default.

Results are ranked by how many query words match the dish name and tags, then rating, then delivery
time. Unsafe dishes are left out, and the reply counts what was excluded so a client can explain an
empty result.

## Delivery time and tracking

Estimated time = the slowest dish's prep time + travel (straight-line distance at 20 km/h) + 5 minutes
handover. Arrival times are given in IST (`arrives_by`), so the chat and the side panel always agree.

Order status is computed from the time the order was placed: PLACED → ACCEPTED (30 s) → PREPARING
(90 s) → OUT_FOR_DELIVERY → DELIVERED. Nothing is lost if the server restarts. A background task pushes
changes to anyone following `/api/orders/{id}/events`. `SIM_SCALE` speeds the clock up for tests.
Cancelling is allowed until the order is out for delivery.

## Streaming to the browser

`/agent/chat` sends SSE events: `token` (reply text), `tool_call` and `tool_result` (with a short
summary for the trace rows), `options` (buttons), `cart` and `cart_changed` (for the panel), `confirm`
(the place order button), `order_placed` (starts tracking), `error` and `done`. The browser reads them with `fetch`, so the token travels in a header,
never in a URL.

## Voice

The mic button records a clip in the browser (`MediaRecorder`: webm/opus, or mp4 on Safari) and posts the raw
audio to `/agent/transcribe`. The backend sends it to the same Gemini text model with a prompt for a word-for-word
transcript (Hinglish in Latin script) and returns the text, which goes into the message box. The user presses
Send, so a misheard word never reaches Genie unseen, and every guard above applies unchanged. A real-time voice
session (Gemini Live) was considered and left out: Genie's guards are built on text turns.

The endpoint checks the token in a short database session that is closed before the upload is read, applies the
chat rate limits first, caps clips at 2 MB and 20 seconds of upload time, and gives Gemini 30 seconds. Audio is
not stored. Spoken replies use the browser's `speechSynthesis`, behind a toggle that is off by default.

## Reliability and limits

- The database engine checks each connection before use (`pool_pre_ping`). MCP tools that are safe to
  repeat get one automatic retry on a database error. Startup retries with backoff.
- Gemini calls retry on 429 and 503 errors.
- Rate limits: 30 eval tokens a minute per caller (300 overall), 10 chat messages a minute per user
  (60 overall). On Render, the caller's IP comes from Cloudflare's `CF-Connecting-IP` header. That
  header can't be faked, unlike `X-Forwarded-For`, which Render passes through from the client. This was
  checked against the live server.
- Genie's conversation memory is held in the server's memory, so a restart starts a new conversation.
  Carts and orders are in the database and survive.

## Deployment

| Part | Where | Notes |
|---|---|---|
| API + MCP + Genie | Render free plan, Docker, Singapore | [`render.yaml`](render.yaml). Sleeps after 15 idle minutes, so a GitHub Action and UptimeRobot ping `/healthz` every 5 minutes. |
| Web | Vercel | `NEXT_PUBLIC_API_URL` points at the API. |
| Database | Supabase Postgres, Mumbai | Reached through the session pooler, because Render can't make IPv6 connections. |
| Model | Gemini (`gemini-3.1-flash-lite`), free tier | Only Genie uses it. The MCP server needs no model. |

## Decisions worth knowing

- **No delivery fee or taxes.** Total = sum of items, so "under ₹300" means one thing.
- **`is_open` decides whether a restaurant is open**, not the clock. Opening hours are shown but not
  enforced, so grading doesn't depend on the time of day.
- **The budget is a gate, not a filter.** Search shows options over budget (marked as such). Ordering
  over budget needs one extra yes.
- **One restaurant per cart.** Switching restaurants empties the cart, and Genie asks first.
- **Stateless MCP.** Every request carries its own token. Nothing about a client is kept between calls
  except its cart and orders in the database.
