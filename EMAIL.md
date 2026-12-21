# Transactional email

Anbloq sends account confirmations and password resets through Resend's HTTPS API.
No SMTP service or extra worker is needed. Both emails include HTML and plain text,
follow the interface language, and use the same sender.

## Deployment

In the web service's environment variables (for example Railway → service → Variables), set:

```dotenv
RESEND_API_KEY=your-real-resend-key
DEFAULT_FROM_EMAIL=Anbloq <noreply@forum.example.org>
ANBLOQ_SITE_URL=https://forum.example.org
ANBLOQ_REQUIRE_EMAIL_VERIFICATION=true
PASSWORD_RESET_TIMEOUT=3600
```

Use a sender on the exact domain verified in Resend. If you verified a subdomain,
use that subdomain in `DEFAULT_FROM_EMAIL`. Create a separate Resend API key with
sending permission restricted to that domain; full account access is unnecessary.
Keep the key in the hosting secret settings, outside Git and chat messages.
Restart/redeploy the web service after setting the variables.

In local development, verification turns on when a nonempty `RESEND_API_KEY` is
configured; `ANBLOQ_REQUIRE_EMAIL_VERIFICATION` overrides that local default.
Production always requires confirmation before publishing, voting or new uploads.
With no API key, local development prints mail to the console; this is not delivery.
Production never logs confirmation/reset links as a delivery fallback. Without
Resend configuration, unverified accounts cannot publish.

Set `ANBLOQ_SITE_URL` to your own HTTPS origin. Account mail, OAuth
callbacks and Stripe return links use this setting.
`.env.example` is a reference; Django does not automatically load `.env` files.

New password-based registrations receive a confirmation email. Unconfirmed accounts
can log in and read, but publishing requires confirmation. Confirmation links expire
after three days and become invalid after use or an email-address change. Google and
GitHub accounts with verified provider identities keep their existing behavior.
The confirmation notice offers a rate-limited resend action.

The login page links to password recovery. Password reset links expire after one hour,
work once, and use Django's signed tokens and password validation. Requests for unknown
addresses show the same confirmation page without sending an email.

## Verify the deployment

1. Register a new account with an inbox you control and follow its confirmation link.
2. Log out, select “Forgot your password?”, and complete the password reset.
3. Check the delivery status in Resend → Emails; check spam if delivery succeeds but
   the message is missing. Keep click tracking off for authentication emails.
4. Run `python manage.py check` in the deployed service to detect missing mail settings.

The local regression suite mocks Resend; it never sends real messages:

```powershell
python manage.py test accounts.test_email_verification
```
