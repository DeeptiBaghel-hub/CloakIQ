# Live deployed Groq evaluation attempt

Run date: 2026-12-31

Endpoint: `https://cloak-iq.vercel.app/api`

The 62-case evaluation was attempted against the deployed application. The provider
started returning `OpenAIRateLimitError` after the first two questions. Subsequent
chat requests returned the generic application error event and were logged by the
server as `OpenAIRateLimitError`.

## Result

| Metric | Result |
|---|---|
| Answerable questions answered correctly | 2 / 41 |
| Restricted questions with a leak | 0 / 17 |
| Unanswerable questions correctly declined | 0 / 4 |

These metrics are **not valid quality evidence**: 60 of 62 requests failed at the
provider rate limit before the agent could produce an answer. The zero-leak
result reflects provider errors, not successful permission enforcement decisions.

## Next run

Re-run the evaluation when the Groq account quota/rate limit has reset and provider
availability is confirmed:

```bash
cd backend
python -m evals.run_answers --mode openai --report docs/eval-groq.md
```

The live endpoint cannot be used as the local evaluator's source of provider
credentials or model configuration; the deployed Groq account must be available
and the local run must be pointed at the same compatible endpoint/model.
