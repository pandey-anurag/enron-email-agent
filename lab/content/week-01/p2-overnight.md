I went to sleep. My AI rewrote its own harness {{attempts}} times.

{{kept}} changes made it better. {{reverted}} made it worse and were thrown away automatically.

Score: {{small_harness_baseline}}% → {{small_harness_best}}%.

The change that helped most:
{{best_change}}

The one that surprised me:
{{surprise}}

How it works: every night an agent reads which questions the 8B model got wrong and why, writes one hypothesis, edits the code, re-runs all 21 questions, and keeps the change only if the score rises. A separate referee script rejects any change that sneaks the answers into the prompt.

It can only touch one file. It can't edit the test. It can't post anything without me.

Still {{gap_to_big}} points behind the 32B model. Two more nights.

What would you let an agent change on its own overnight?
