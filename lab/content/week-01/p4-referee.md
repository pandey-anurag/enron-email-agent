My first benchmark run scored 0%. Every single question.

The model wasn't broken. Another project of mine was already running on port 8000, so my agent spent the whole run politely searching the wrong server and answering "NOT FOUND".

Two lessons I'm keeping:

1. Test the plumbing before you test the AI. A bad score is usually not the model.

2. Never let the thing being graded touch the grader.

That second one matters now that an agent improves my harness every night. So it runs under rules:
→ it may edit exactly one file
→ it can't touch the test or the scoring
→ a referee script rejects any change containing an answer from the test
→ after each night, a second check resets anything it shouldn't have touched

So far the referee has rejected {{rejected}} changes.

Friday scoreboard: 8B + harness {{small_harness_best}}% vs 32B {{big_naive}}% (naive) / {{big_harness}}% (harness).

Next week: {{next_experiment}}.
