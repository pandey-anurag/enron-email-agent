# Experiment backlog

Each experiment is a "what happens if we combine X and Y?" question with a scoreboard,
an open loop (readers come back to see who wins), and a lesson a buyer cares about.
All run locally on the M5 Pro with public data. The operator proposes the next one each
Sunday; the human picks.

| # | Hook (the post's first line) | Combination | Scoreboard | Buyer lesson |
|---|---|---|---|---|
| 002 | "5 small AIs argued until they agreed. They beat the big one." | 5 x 8B voting/debating vs 1 x 32B | Accuracy, cost, latency | Small models are cheaper to run in-house and can be good enough together |
| 003 | "I let a 32B model grade an 8B model's homework" | Small model answers, big model checks and sends back | Accuracy, % answers caught wrong | A checker layer catches errors before staff see them |
| 004 | "I tried to make my AI leak customer data. Here's what got through." | Guardrail layer vs a red-team prompt set (German names, IBANs) | Leaks blocked / attempted | PII guardrails are measurable, not a promise |
| 005 | "A new open model came out on Monday. By Tuesday we knew if it was worth switching." | Drop-in model swap + the same eval | Score delta, time to decision | Your eval suite is what makes you model-independent |
| 006 | "Can a model that fits on a phone run a real business process?" | 1–3B model + the full harness | Score vs 8B and 32B | How small can on-prem hardware be |
| 007 | "Same AI, same question, 30 runs. How often did it change its answer?" | Repeatability test at temperature 0 and 0.7 | Answer stability % | Auditors ask for consistency, not just accuracy |
| 008 | "The AI wrote its own test. Then it failed it." | Model generates new eval questions from the corpus, then answers them | Held-out score vs original | Guards against overfitting to your own benchmark |

Rules for a good hook: a number in the first line, a rivalry or a risk, a result nobody can
guess in advance, and a daily update that changes.
