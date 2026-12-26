# twiggy-genie

Twiggy Genie exposes a food-ordering API and eight MCP tools on one Railway deployment. [Live service](https://twiggy-genie-production-8be2be18.up.railway.app/)

## MCP test token

Send a JSON profile to `POST /api/eval/token`. The response contains one `token` for a fresh isolated user.

```sh
curl --fail --silent --show-error \
  https://twiggy-genie-production-8be2be18.up.railway.app/api/eval/token \
  -H 'Content-Type: application/json' \
  --data '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Connect to `https://twiggy-genie-production-8be2be18.up.railway.app/mcp` using Streamable HTTP. Send `Authorization: Bearer <token>` with each request. See [Phase 4](PHASE_4.md) for Inspector commands and [Phase 2](PHASE_2.md) for local setup.
