# Launch runbook (Step 8)

## 1. What runs in production

| Part | Command | Notes |
|---|---|---|
| Web | `gunicorn config.wsgi -w 4 --timeout 60` | Behind an HTTPS proxy that sets `X-Forwarded-Proto`. |
| Stock worker | `celery -A config worker -Q stock -c 8` | Stock updates must never wait behind content jobs. |
| Content worker | `celery -A config worker -Q content -c 4` | Publishing, bulk jobs, imports, AI-less background work. |
| Scheduler | `celery -A config beat` | Exactly one copy. Runs order checks, token renewal, repricer, billing, approvals alerts. |
| Database | PostgreSQL | Set `DATABASE_URL`. SQLite is for development only. |
| Queue/cache | Redis | Set `REDIS_URL`. Also used by the rate limiter. |

Start with `DJANGO_ENV=production`. The app then refuses to start unless these are set:
`DJANGO_SECRET_KEY` (50+ random characters), `CREDENTIALS_KEY` (Fernet key), `DATABASE_URL`, `BACKEND_URL`,
`FRONTEND_URL`, `CORS_ALLOWED_ORIGINS`, `DJANGO_ALLOWED_HOSTS`. It also turns on HTTPS redirect, HSTS, secure cookies and
no-framing. Add `CSRF_TRUSTED_ORIGINS` if the admin is served from another origin.

Run once per release: `python manage.py migrate` then `python manage.py check --deploy`.

**Back up `CREDENTIALS_KEY` separately from the database.** Losing it makes every connected channel unusable (sellers would
have to reconnect). Rotating it needs a re-encryption script that does not exist yet.

## 2. Before real sellers

1. **Channel approvals** (can take weeks; start first): eBay production keyset + account-deletion endpoint verification,
   Amazon SP-API app (Pricing and Product Listing roles for the repricer), Shopify app review, Best Buy Marketplace access.
   WooCommerce needs none.
2. **Environment values** from `backend/.env.example` for each channel, plus `ANTHROPIC_API_KEY` for the AI tools.
3. **Plan prices**: the seeded prices are placeholders. Edit them in Django admin (Billing -> Plans).
4. **Payments**: not connected. Invoices are created and tracked; staff mark them paid. Connect Stripe (or similar) before
   charging by card.
5. **Email**: set `EMAIL_BACKEND` (SMTP/SES) and `DEFAULT_FROM_EMAIL`; verification and invites are sent by email.
6. **Create a staff user**: `python manage.py createsuperuser` (is_staff gives the Super admin screen).
7. **Sentry**: `sentry-sdk` is installed; set the DSN in settings if you want error reports.
8. **Backups**: daily PostgreSQL snapshots, and test a restore once.
9. **File storage**: CSV files are kept in the database for now (`ImportJob.file_content`, cleared when done). Move to S3 before
   large imports.

## 3. Trial with real sellers (suggested)

- 3 to 5 sellers, one or two channels each, for two weeks, on a staging copy first.
- Day 1: connect, import products, compare stock counts with the channel by hand.
- Check daily: Super admin -> Failed jobs and Connection problems; the stock difference report (daily compare).
- Per channel, test with a real item: publish, sell one unit, confirm other channels' stock drops, add tracking, end listing.
- Amazon repricer: start with the minimum price set to a safe value and a small step; watch the Price log for a week.
- Things to confirm on live accounts (written from documentation, not yet run against real accounts): Best Buy `import_id` in the
  offer response and state code `11`, Amazon Product Pricing offers response shape, eBay revision-limit handling, order price
  fields (unit price vs line total) per channel.

## 4. Security review (done in this step)

Automated: `bandit` (medium and above): no findings. `pip-audit` on `requirements.txt`: no known vulnerabilities.
`manage.py check --deploy` with `DJANGO_ENV=production`: only API-schema notes remain.

Tested (see `apps/workspaces/test_isolation.py`): every workspace-scoped list, detail, change, delete and action refuses
another workspace's data; a user naming someone else's workspace in `X-Workspace` is refused; a Writer, Viewer and Client
approver cannot publish, bulk-publish, change billing, pause the repricer or connect channels; anonymous requests get 401.

By design: channel credentials are encrypted at rest and never returned by the API; webhooks check signatures (eBay ECDSA,
Shopify and WooCommerce HMAC); OAuth callbacks use single-use state; image/store URLs sent to channels must be public https;
CSV export neutralises spreadsheet formulas; support staff can enter a workspace only with the Owner's consent, read-only, logged.

**Open items for the security owner:**
- Login tokens are kept in the browser's `localStorage` (XSS would expose them). Moving to httpOnly cookies is a larger change.
- Throttles: 600 requests/min per user, 20 AI requests/min, 30 bulk/import requests/min, 30/min on login routes. Tune after the trial.
- No automated penetration test has been run. Do an outside test before opening sign-up publicly.
- Invites do not count against the user limit until accepted.
- Workspace deletion after a plan ends is permanent; confirm the retention period (`DATA_RETENTION_DAYS`, default 30) with your terms.

## 5. Load check

`python -m pytest loadtests/load_check.py -s -q` seeds 50,000 SKUs and thousands of orders in a throwaway database and prints
timings. Results on a developer laptop with SQLite (one run) are below; they show the application's own cost, not production
capacity. Before launch run the same on staging with PostgreSQL, then add a real concurrency test (parallel sales of the last
unit across channels) against PostgreSQL, because SQLite cannot show row-locking behaviour.

| Check (50,000 SKUs unless noted) | Time |
|---|---|
| Product list, first page / last page / search by SKU | 580 ms / 80 ms / 64 ms (6 database queries) |
| Stock list, first page | 44 ms |
| CSV export, first 1 MB (streamed in chunks of 500 products) | about 1 s |
| Order intake with stock reduced | 117 orders/s; re-delivering 200 orders made no duplicates |
| Profit report over 6,000 orders (by channel / by SKU) | 2.5 s / 2.8 s |
| Bulk end of 1,000 listings, with a result for each | 2.2 s |
| Price rule over 1,000 variants | 3.7 s |

The load check found two real problems that are fixed: the CSV export and the profit report loaded everything at once (the
export failed at 50,000 SKUs on SQLite and would have used a lot of memory anywhere).

## 6. Known limits

Amazon variation families, FBA orders, Best Buy portal-only fields on full-offer updates, listing version history (LI-10),
email alerts (NO-1), card payments, editing a price rule in the UI, entering order fees in the UI.

## 7. Added after Step 8

Built and tested with mocks only. None of it has run against a real channel, Stripe account or Google project yet.

| Feature | Where | What still needs doing |
|---|---|---|
| Public home, pricing, free tools (margin calculator, listing grader) | `frontend/src/features/public` | Plan prices are still the placeholders in the billing seed migration. Fee presets in the margin calculator are typical figures, not quotes. |
| Card payments (Stripe Checkout + signed webhook) | `backend/apps/billing/stripe_service.py` | Needs `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`, and a test-mode run end to end. A plan change cancels the old Stripe subscription and starts a new one (no proration credit). The trial-end rule (Checkout needs the trial end at least 48 h away) is from memory of Stripe's docs: check it. |
| Google sign-in | `GoogleLoginView` + `GoogleButton.jsx` | Needs a Google OAuth client ID in both `.env` files. |
| Activity log screen | `backend/apps/audit/views.py` | Owner, Admin and Manager only. |
| "Why isn't this live" | `backend/apps/listings/diagnosis.py` | Uses our own checks, channel messages we stored, sync jobs and stock. It does not poll a channel's own listing-issues service, so a problem the channel never told us about cannot appear. |
| Photo check | `backend/apps/listings/photos.py` | The per-channel rules are a table (`RULES`) written from the published guidelines as we understand them: confirm each against the channel's current rules. |
| Scheduled publishing, auto-relist | `sync.tasks.publish_scheduled` | This task was an empty stub before: scheduling did not work at all until now. `sync.tasks.compare_stock` (the daily stock comparison) is still an empty stub. |
| Buy Box monitor (Amazon) | `backend/apps/pricing/buybox.py` | Uses the same offers call as the repricer; its response shape is unverified against live Amazon (see section 6). |

Not built: Walmart, TikTok Shop and noon connectors, eBay store health, and an assistant for Claude/ChatGPT. Each needs partner API access and documentation we do not have here.
