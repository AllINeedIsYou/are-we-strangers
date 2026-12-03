# Cloud deployment

One free Render Docker web service serves the frontend, API, WebSocket and Telegram webhook at the same HTTPS origin. Neon stores the database and private media independently of Render's temporary filesystem. Local development keeps using `backend/.env` and local media.

Start command: `python -m deploy.run`. It applies existing Alembic migrations using `DATABASE_URL_UNPOOLED`, then starts one Uvicorn worker on `0.0.0.0:$PORT`. The app uses the pooled `DATABASE_URL`. Keep one worker: live chat connections and Telegram conversation state currently live in memory.

Required production settings:

- `DATABASE_URL`, `DATABASE_URL_UNPOOLED`: Neon pooled and direct PostgreSQL connection strings.
- `COOKIE_SECURE=true`.
- `PUBLIC_BASE_URL`: optional override of Render's `RENDER_EXTERNAL_URL`; HTTPS origin only.
- `AWS_MEDIA_BACKEND=s3`, `AWS_MEDIA_BUCKET`, `AWS_ENDPOINT_URL_S3`, `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`: private Neon bucket and branch-scoped storage credential. `AWS_MEDIA_CONCURRENCY=1` limits processing on the free instance.
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`, `TELEGRAM_WEBHOOK_ENABLED=true`, `TELEGRAM_WEBHOOK_SECRET`: at least 32 random URL-safe characters. The webhook replaces polling for this bot. Stop the local polling process before enabling it. Telegram dialogue state can expire on a restart; reopen the verification link to retry.
- `WEB_PUSH_PUBLIC_KEY`, `WEB_PUSH_PRIVATE_KEY`, `WEB_PUSH_SUBJECT`: server push configuration.
- `MAIL_PROVIDER=brevo`, `BREVO_API_KEY`, `MAIL_FROM_EMAIL`, `MAIL_FROM_NAME`: transactional email over HTTPS. The sender email must be verified in Brevo; keep the API key restricted to transactional sending. If the Brevo account has an IP allowlist, allow the service's outbound IPs before enabling mail. `MAIL_PROVIDER=disabled` explicitly disables email actions; local development keeps using SMTP by default. Free Render blocks SMTP.

Secrets belong in Render environment variables. `.deploy/` is ignored by Git and Docker and may contain a private local backup; never commit it. The Docker context also excludes local `.env`, media, and development dependencies.

Verify `/healthz`, `/`, `/verify-email`, `/reset-password`, unauthenticated API rejection, the JavaScript/CSS assets and WebSocket upgrade after Render reports `live`. `/api/*` and `/__dev__/*` must never fall back to the SPA. Files continue to pass through existing authenticated attachment routes, including range requests for playback; the bucket stays private.

The cloud database starts empty by user choice. Existing local accounts and files are not migrated. Free tiers have storage/compute/traffic limits; sleeping Render instances need time to wake up. This deployment makes no changes to the other services in the workspace.
