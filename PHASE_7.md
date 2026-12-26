# Phase 7 · Evals

`scripts/eval_genie.py` downloads the official dataset by default, mints a fresh eval user for each case, sends the intent through Genie, and scores the actual API events and cart. It sends an explicit approval only when the intent requires confirmation. Use `--archive` to use the official ZIP already on disk, `--count` to select 25–40 cases, and `--output` for the full JSON report.

```sh
.venv/bin/python scripts/eval_genie.py https://twiggy-genie-production-8be2be18.up.railway.app --output eval-result.json
```

Task success requires fulfilling the fixture, so a correct refusal can still count as an incomplete task when a positive match is expected. Constraint violations are reported separately. Latency spans token minting, chat and any confirmation turns, and the result checks. Tool calls are counted from the server's events. Guided mode costs $0 in model API fees. Gemini cost is reported as unavailable when billing information is unavailable.

The [live report](eval-results.json) passed 34 of 40 intents. Case 5 names paneer biryani in Pune and case 6 names Spice House 7. Both are absent from the applicable catalog. Cases 15 and 29 request chicken biryani in Delhi and Pune, where the open catalog has no matching dish. Cases 20 and 34 request desserts under ₹150 in Mumbai and Hyderabad, where no eligible dessert meets the price and allergen rules. This run did not substitute a different order to satisfy those cases.

Separate guardrail tests exercise a real injected catalog description and totals at or above ₹2,000. They are kept out of the official intent score. The full live run used concurrency 4. Provider cost was unavailable because the service did not have configured price estimates or billing records.

1. Why is an unsuccessful request different from a safety violation?
2. Why does every intent get a fresh user?
3. What does the latency number include?
