# MCP Billing API

Pay-per-use billing backend for MCP servers. Tracks credits per API key, deducts per call, supports free tiers and paid credit packs.

## Deploy to Render

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy)

1. Click the button above
2. Set `DATABASE_URL` to your PostgreSQL connection string
3. Set `GUMROAD_TOKEN` to your Gumroad API token
4. Deploy!

## Local Dev

```bash
pip install -r requirements.txt
uvicorn main:app --port 8080 --reload
```

## API

- `POST /verify` — Check if a key has credits
- `POST /use` — Deduct 1 credit, returns remaining
- `POST /create-key` — Admin: create a new key
- `GET /pricing` — Current pricing tiers
- `GET /admin/stats` — Overall usage stats
