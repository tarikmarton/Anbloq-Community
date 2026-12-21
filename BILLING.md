# Stripe Billing

## New sales paused on 21 December 2026

`PREMIUM_SALES_ENABLED = False` in `anbloq/settings.py` stops new purchases,
including direct requests and reuse of open sessions through Django. Keep the
Stripe keys, prices and webhook configured for existing contracts. Renewals,
entitlements, invoices, cancellation and refunds continue. Existing customers
opening an old plan link go to their account settings.

Already-issued Stripe Checkout URLs and any independent payment links are
outside this switch. Check them in Stripe and keep plan switching disabled.
The public terms cover the free service. The old cancellation and withdrawal URLs
remain available directly. Before resuming sales, restore the contract links in the
footer and account menu, review the order button, consent and withdrawal flow,
update the legal documents in every language and review sitemap and robots
settings. The checkout instructions below apply only to a future reopening.
See the [deployment checklist](README.md#deployment).

Anbloq uses Stripe Checkout for subscription purchase, Stripe's customer portal
for self-service billing, and signed webhooks as the source of truth for Badge
and Premium access. Card data never passes through Anbloq.

## Stripe configuration

1. In Stripe, use the recurring price for `Anbloq Premium` at EUR 12 per month.
2. Copy the recurring price ID (`price_...`).
3. Enable the Stripe customer portal for payment method updates and cancellation.
   Keep subscription switching disabled so the retired Badge plan is unavailable.
4. Create a webhook endpoint:

   ```text
   https://forum.example.org/billing/webhook/
   ```

5. Subscribe the endpoint to these events:

   - `customer.subscription.created`
   - `customer.subscription.updated`
   - `customer.subscription.deleted`
   - `refund.created`
   - `refund.updated`
   - `refund.failed`

6. Copy the endpoint signing secret (`whsec_...`).

Use the public origin of your installation for the webhook endpoint.

## Service variables

Add these variables to the Anbloq application, not to the PostgreSQL resource:

```text
STRIPE_SECRET_KEY=sk_live_...
STRIPE_WEBHOOK_SECRET=whsec_...
STRIPE_PRICE_BADGE_MONTHLY=price_...
STRIPE_PRICE_PREMIUM_MONTHLY=price_...
STRIPE_AUTOMATIC_TAX=false
```

Redeploy the application after adding the variables. The existing Nixpacks start
command applies the billing migration to PostgreSQL before Gunicorn starts.

Enable `STRIPE_AUTOMATIC_TAX` only after Stripe Tax registrations and the product
tax code have been configured. Tax calculation does not replace legal or tax
advice.

The premium page shows prices including VAT (required for consumers by the German
PAngV). Use **tax behavior "inclusive"** so that €12 is the final amount. Keep
`STRIPE_PRICE_BADGE_MONTHLY` set to the retired price ID wherever existing Badge
subscriptions still need to be synchronized.

## Legal flows

- `/billing/cancel/` is the "Verträge hier kündigen" page (section 312k BGB). It
  works without login. Signed-in members who cancel their own plan at the next
  possible date are cancelled in Stripe right away; every other request is stored
  as a *Cancellation request* in the admin and must be processed by hand. Every
  request sends a confirmation email.
- The footer and home account menu link to both contract forms. Subscriptions
  in Settings also provides cancellation for existing contracts.
- `/billing/withdraw/` accepts declarations without login. Check **Billing >
  Withdrawal requests** for entries with no processing date. Verify the customer,
  contract, scope and dates before taking any action in Stripe. A receipt records
  the declaration. It does not trigger a refund or stop renewal on its own.
- For both forms, check **Confirmation failed** and promptly send missing receipts
  with the original declaration, date and time. Record processing in the admin.
- The paused checkout does not record acceptance or immediate-start consent.

## Local test mode

Use Stripe test-mode keys and a test-mode recurring price. Forward webhook events
with the Stripe CLI:

```powershell
stripe login
stripe listen --forward-to http://127.0.0.1:8000/billing/webhook/
```

Copy the printed `whsec_...` secret into the environment of the PowerShell session
that starts Django, then run:

```powershell
$env:STRIPE_SECRET_KEY="sk_test_..."
$env:STRIPE_WEBHOOK_SECRET="whsec_..."
$env:STRIPE_PRICE_PREMIUM_MONTHLY="price_..."
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

While sales are paused, run `python manage.py test billing moderation`. The
checkout tests explicitly enable the flow in isolation. If testing a future
reopening, use Stripe test mode and confirm that the local subscription changes
to `active` only after the signed webhook is processed.

## Refund subscriptions

Refunds are a staff operation and are not exposed through the customer portal.
In Django admin, open **Billing > Subscriptions**, select one or more
subscriptions, and choose **Cancel and fully refund latest paid invoice**. A
confirmation page identifies every Stripe subscription before any request is
sent.

The action immediately cancels the Stripe subscription without proration, then
fully refunds every refundable payment attached to its latest paid invoice.
Refunds are sent to the original payment method. Anbloq stores each Stripe
refund in **Billing > Subscription refunds** as a read-only audit trace and
updates its status from signed refund webhooks.

Superusers can use the action automatically. Other staff accounts need the
`billing | subscription | Can refund subscription payments` permission.

Before retrying a failed or interrupted action, check the Stripe Dashboard. The
operation uses idempotency keys and skips refunds already tracked by Anbloq, but
the Dashboard remains the authoritative source for Stripe-side payment state.

## Operational rules

- Never grant premium access from the Checkout success redirect.
- Never accept a price ID from browser input.
- Accept only `premium` for new checkouts and resolve its price ID on the server.
- Keep the webhook endpoint public, but require Stripe signature verification.
- Monitor failed webhook deliveries in Stripe and unprocessed `WebhookEvent`
  records in Django admin.
- Test purchase, renewal, failed payment, cancellation, refund, and duplicate
  webhook delivery before enabling live mode.
