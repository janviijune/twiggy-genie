# Phase 7 · Evals

`scripts/eval_genie.py` downloads the official dataset by default, mints a fresh eval user for each case, sends the intent through Genie, and scores the actual API events and cart. It sends an explicit approval only when the intent requires confirmation. Use `--archive` to use the official ZIP already on disk, `--count` to select 25–40 cases, and `--output` for the full JSON report.

```sh
.venv/bin/python scripts/eval_genie.py https://twiggy-genie-production-8be2be18.up.railway.app --output eval-result.json
```

Task success requires fulfilling the fixture, so a correct refusal can still count as an incomplete task when a positive match is expected. Constraint violations are reported separately. Latency spans token minting, chat and any confirmation turns, and the result checks. Tool calls are counted from the server's events. Guided mode costs $0 in model API fees. Gemini cost is reported as unavailable when billing information is unavailable.

The catalog lacks the exact paneer biryani in Pune and Spice House 7. Separate guardrail tests exercise a real injected catalog description and totals at or above ₹2,000. They are kept out of the official intent score.

1. Why is an unsuccessful request different from a safety violation?
2. Why does every intent get a fresh user?
3. What does the latency number include?
