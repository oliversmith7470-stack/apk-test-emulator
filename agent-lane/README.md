# Agent lane pilot (staging, $0, no secrets)

Boss-approved GitHub Actions lane pilot for the intelligence-core agent
ecosystem. 8 matrix jobs x 2 bounded worker subprocesses = 16 designed
simultaneous workers (plus 4 local = 20), proven from per-task pid and
start/end timestamps in the uploaded result bundles — not from matrix size.

Safety: deterministic safe tools only (calc, text_stats, hash_text,
checklist). Critical actions (send/publish/spend/charge/live_trade/download/
delete/pay/deploy) are DENIED at shard build and again in the worker.
No secrets in this repo; shard hashes are integrity checks, not auth.
Results are untrusted until the local independent verifier recomputes them.
Formal proof remains 0/20; this is staging execution evidence only.
