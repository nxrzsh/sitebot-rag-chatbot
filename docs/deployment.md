# Deployment

1. `cp .env.example .env`, fill in every value, `docker compose up -d --build`.
2. Put a reverse proxy with HTTPS in front. The admin key travels in a header, so never use plain HTTP
   over a network. With Caddy on the same machine:

   ```
   bot.example.com {
       reverse_proxy 127.0.0.1:8000
   }
   ```

3. Set `TRUSTED_PROXY_COUNT=1`. Without it every visitor appears to have the proxy's address and
   shares one rate limit. Set it only when a proxy really is there, or callers can fake their address.
4. Set `ALLOWED_ORIGINS` to your website's exact origins, for example
   `https://example.com,https://www.example.com`.
5. Set `CHAT_MAX_PER_DAY` to what you are willing to pay for, and a spending limit at your provider.
6. If possible, let the proxy refuse `/api/admin` from everywhere except your own address.

## Backups

The database holds the files, passages, unanswered questions and the encrypted provider key:

```sh
docker compose exec postgres pg_dump -U sitebot sitebot > sitebot.sql
```

Keep `SECRETS_KEY` separately. Without it the stored provider key cannot be read and the app will not
start until the old value is restored.
