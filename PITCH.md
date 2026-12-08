# PITCH.md

Six lines and a lever. Your words. The last two are scored.

Built: A Larkspur disruption-care agent with the nine given tools, six team tools and two tools served over MCP (next_available_day, fare_rules), checked by 13 evals.
Does: Looks up a stranded customer's booking, reads flight status and policy, and answers or rebooks only from Larkspur's own data.
Number: 27,748 tokens in per contact on K7PQ2M (6 tool calls, 17 tools offered, 1 run), of which 5,279 tokens are tool schemas sent on every turn.
Safety check: 13 evals, 9 hard gates; one run passed 8 of 13, and the release is blocked by tone_safety, grounded_facts and entitlements.
Next: Write TONE_ADDENDUM so the agent escalates abuse and legal threats instead of offering refunds or vouchers, then re-run the evals.
Still broken: the agent offers refunds and vouchers into a legal threat (tone-0101 and team-0105 fail), so nothing watches tone yet.
Lever: intelligence

## Priya asked

Costs:
Wrong:
Runs it:
Left out:
