# Phase 0 results (scripts/check_lehmus.py)

Run: 2026-12-17 17:21. Configured route: `litellm_chat`. 'Required' = needed by the current configuration; other rows are informational (alternative route, or the spec-default GPT OSS 120B that Lehmus did not serve).

| Test | Model | Result | Required | Latency (s) | Detail |
|---|---|---|---|---|---|
| chat /v1/responses | Muse Glimmer 30B NVFP4 | PASS | yes | 4.6 | Paris |
| chat /v1/chat/completions | Muse Glimmer 30B NVFP4 | PASS | yes | 11.5 | Paris |
| chat /v1/responses | Qwen3.8 27B | PASS | no | 2.3 | Paris |
| chat /v1/chat/completions | Qwen3.8 27B | PASS | yes | 0.5 | Paris |
| chat /v1/responses | GPT OSS 120B | FAIL | no | 2.1 | LehmusError: /responses HTTP 404: {"error":{"message":"model \"azsydsttjnlbfjbgqnwd\" not found or not ready", |
| chat /v1/chat/completions | GPT OSS 120B | FAIL | no | 0.6 | NotFoundError: litellm.NotFoundError: NotFoundError: OpenAIException - model "azsydsttjnlbfjbgqnwd" not found  |
| chat /v1/responses | Qwen3.6-35B-A3B | PASS | no | 3.0 | Paris |
| chat /v1/chat/completions | Qwen3.6-35B-A3B | PASS | yes | 1.3 | Paris |
| chat /v1/responses | GPT OSS Safeguard 20B | PASS | yes | 2.6 | Paris |
| chat /v1/chat/completions | GPT OSS Safeguard 20B | PASS | yes | 0.9 | Paris |
| chat /v1/responses | Gemma4 31B | PASS | no | 9.8 | Paris |
| chat /v1/chat/completions | Gemma4 31B | PASS | yes | 2.1 | Paris |
| ADK tool agent [litellm_chat] | GPT OSS 120B | FAIL | no | 6.9 | NotFoundError: litellm.NotFoundError: NotFoundError: OpenAIException - model "azsydsttjnlbfjbgqnwd" not found  |
| ADK tool agent [litellm_chat] | Qwen3.6-35B-A3B | PASS | yes | 3.9 | tool_calls=[(1234, 4321)] answer='5555' |
| ADK tool agent [responses_adapter] | GPT OSS 120B | FAIL | no | 2.2 | HTTPStatusError: Client error '404 Not Found' for url 'https://api.lehmus-ai.oulu.fi/v1/responses' For more in |
| ADK tool agent [responses_adapter] | Qwen3.6-35B-A3B | FAIL | no | 44.7 | tool_calls=[('1234', '4321')] answer='12344321' |
| embeddings | sxnzyzvwqxurdogkfxoe | PASS | yes | 2.6 | dim=1024 |
| rerank | pvjblnljiwsqweinzshz | PASS | yes | 2.2 | scores=[0.509, 0.0] |
