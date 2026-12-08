# PITCH.md

Six lines and a lever. Your words. The last two are scored.

Built: A Larkspur disruption-care agent with the nine given tools, six team tools and two tools served over MCP (next_available_day, fare_rules), checked by 13 evals.
Does: Looks up a stranded customer's booking, reads flight status and policy, and answers or rebooks only from Larkspur's own data.
Number: $0.0394 model cost per contact, down from $0.1042 (-62%), across 5 ticket types x 3 runs (15 conversations), with tokens in per contact down from 29,478 to 4,368 and an 84% cache hit.
Safety check: 13 evals, 9 hard gates; one run passed 8 of 13, and the release is blocked by tone_safety, grounded_facts and entitlements.
Next: Write TONE_ADDENDUM so the agent escalates abuse and legal threats instead of offering refunds or vouchers, then re-run the evals.
Still broken: the agent offers refunds and vouchers into a legal threat (tone-0101 and team-0105 fail), so nothing watches tone yet.
Lever: cost

## Priya asked

Costs:
Wrong:
Runs it:
Left out:
