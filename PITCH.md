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

Costs: $0.0303 model cost per contact (down from $0.1056), about $9,300 a year at roughly 307,000 contacts, against about $2,118,000 for people on the same contacts. That is model cost only, not loaded: hosting, monitoring and the human escalations are not in it.
Wrong: When it is wrong it answers confidently with the wrong or incomplete detail, and in our evals it did so on legal threats (it offers a voucher or refund path), short-delay entitlements and group bookings; 6 of 13 evals passed and the release is blocked. Until those are fixed, abusive or legal contacts should go straight to a person.
Runs it: Larkspur's own team has to own it: the tools, the two MCP tools, the 13 evals (re-run before every change) and the API key. Our eval cases and the bench before/after files are the handover, and a regression shows up as a failing hard gate.
Left out: We did not fix tone and legal-threat handling, because that is a separate goal from cost, and we did not benchmark the shorter-answer rule on its own, so most of the saving is caching and the brevity rule may drop details customers are owed.
