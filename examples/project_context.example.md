# Project context: ShopLite

> Example context file for a fictional e-commerce product. Copy it, replace
> the contents with a description of your own system, and point
> `PROJECT_CONTEXT_FILE` at your copy. Everything here is injected into
> Zuno's system prompt, so keep it short and factual (under ~150 lines works well).

## What the product is
ShopLite is an online store platform: shoppers browse a catalog, add items to a
cart, check out with a card, and track their orders. Store staff manage products,
inventory and refunds in an admin dashboard.

## Repositories (as named in GIT_REPOS_PATH / GITHUB_REPOS)
| Repo | What lives there | Stack |
|------|------------------|-------|
| `shoplite-api` | REST API: catalog, cart, checkout, orders, refunds | Python 3.12, FastAPI, SQLAlchemy |
| `shoplite-web` | Storefront and admin dashboard | TypeScript, React, Vite |
| `shoplite-workers` | Background jobs: emails, inventory sync, payment webhooks | Python, Celery |

## Architecture in one paragraph
The web app calls `shoplite-api` over HTTPS. The API stores data in PostgreSQL,
caches product listings in Redis, and indexes the catalog in OpenSearch for
search. Payments go through a third-party card processor; its webhooks are
handled by `shoplite-workers`, which also sends transactional emails via a
queue. Everything runs in containers behind a load balancer.

## Key domain terms
- **SKU**: a sellable product variant (size/colour). Inventory is tracked per SKU.
- **Cart reservation**: stock held for 15 minutes once an item is in a cart.
- **Order states**: `pending` -> `paid` -> `fulfilled` -> (`refunded` | `cancelled`).
- **Payment intent**: the processor-side object created at checkout; its ID is
  stored on the order as `payment_ref`.

## Where things usually break
- Checkout totals: tax and discount code logic lives in
  `shoplite-api/app/services/pricing.py`; rounding bugs show up here first.
- Webhook ordering: the processor may deliver `payment.succeeded` before the
  order row commits; see `shoplite-workers/tasks/payments.py`.
- Search freshness: catalog changes reach OpenSearch asynchronously, so "product
  not found in search" is often an indexing lag, not a missing product.
- Frontend state: cart state is kept in a React context in
  `shoplite-web/src/cart/CartProvider.tsx`; stale cart bugs usually start there.

## Conventions
- Jira project key: `SHOP` (tickets look like `SHOP-123`).
- Error tracking tags every event with `service` and `release`.
- Feature flags are read from `app/config/flags.py` (API) and
  `src/config/flags.ts` (web).

## Classification hints
- Anything under `shoplite-web/` is frontend (FE).
- `shoplite-api/` and `shoplite-workers/` are backend (BE).
