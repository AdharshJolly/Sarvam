# Putting Sarvam online

One container serves the API and the page. The database and the stored texts are in the `/data` volume.

## What changes with `SARVAM_ENV=production`

The container always uses it, even when `.env` says otherwise. All three settings can be set explicitly in `.env`.

| Setting | Online | On your own computer |
| --- | --- | --- |
| `SARVAM_REQUIRE_SIGN_IN` | on: every review belongs to the account that started it, and only it can read it | off |
| `SARVAM_REGISTRATION_OPEN` | off: nobody can create an account | on |
| `SARVAM_NEW_USER_QUOTA_USD` | 1.00 per account | no limit |

Sign-in and registration attempts are limited per address, the API docs pages are off, and request
bodies are limited to 1 MB (25 MB for an uploaded paper).

## Steps

1. Copy `.env.example` to `.env` on the server and fill in the model and search keys. Set the prices (`SARVAM_LLM_PRICE_FAST`, `SARVAM_LLM_PRICE_STRONG`): without them the cost is unknown and a spending limit cannot work.
2. Start it: `docker compose up -d --build`. It listens on `127.0.0.1:8000` only.
3. Make the first administrator: `docker compose exec sarvam python -m backend.admin.seed --email you@example.org`. The password is shown once.
4. Put a reverse proxy with HTTPS in front, for example Caddy with `sarvam.example.org { reverse_proxy 127.0.0.1:8000 }`. Do not serve it over plain HTTP: passwords and session tokens would be readable on the way.
5. To let people in, set `SARVAM_REGISTRATION_OPEN=1` for as long as needed and restart.

## Good to know

- **One process only.** Running reviews and the limits on attempts are kept in memory. Do not start several workers or copies on one database.
- **Addresses behind a proxy.** The limits per address need the visitor's address. Set `FORWARDED_ALLOW_IPS` to the address the proxy connects from, and make sure the proxy replaces `X-Forwarded-For` rather than passing on what a visitor sent. Without it all visitors share one limit.
- **Restarts.** A review that was running is marked failed. A finished one that was reading added papers goes back to its last finished version.
- **Backup.** Copy the `/data` volume while the container is stopped.
- **An older volume** was written by root. Once: `docker compose run --rm --user root sarvam chown -R sarvam /data`.
- **What leaves the server.** Search terms go to the scholarly indexes and the search provider. Text of papers, uploaded ones included, goes to the model provider. Uploaded PDF files are not kept, only their text.
