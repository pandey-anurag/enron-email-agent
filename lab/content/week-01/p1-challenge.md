I'm making an 8B model race a model 4x its size. Same laptop. No cloud.

The test: 21 hard questions over 6,000 real Enron emails. Each answer needs facts from 2–3 different emails.

Day 0 scoreboard (share of required facts found):

Big model (32.8B), naive search: {{big_naive}}%
Big model (32.8B), our harness: {{big_harness}}%
Small model (8B), naive search: {{small_naive}}%
Small model (8B), our harness: {{small_harness_baseline}}%

{{baseline_takeaway}}

Now the fun part. Every night, an agent edits the small model's harness — its prompts, its search, its steps — runs all 21 questions again, and keeps the change only if the score goes up.

It's been running for {{nights}} nights. Current best: {{small_harness_best}}%.

Can a better harness close a 4x size gap? I'll post the score every day this week.

What would you bet: does the 8B catch the 32B by Friday?

#OpenSourceAI #LLM #AIEngineering
