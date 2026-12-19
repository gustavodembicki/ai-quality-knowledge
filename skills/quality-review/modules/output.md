# Output

## Rule

Write one comment: the standard body of a pull request comment, or your reply when the review runs locally; never inline comments on lines. The report is as long as its findings need, and a short review gets the same care as a long one: every finding is complete, and none is merged away to save space. Keep each finding's visible part to a linked headline and a fix, with its reasoning in `<details>` right under it. Never put the verdict, a finding's headline, or what was not checked inside `<details>`.

## Voice

- Write in the requester's language.
- Plain words, no agent jargon: no stages, modules, cycles, or contracts unless the reader uses those words.
- Say what breaks and when: "returns an empty list when the cache is cold", not "potential issue with caching".
- Talk about the code, not its author. No filler praise, no stacked hedges.

## Verdict

The first line is one of:

- **Approve**: nothing that must be fixed; anything left is optional.
- **Approve with notes**: nothing that must be fixed, but MEDIUM findings worth doing soon.
- **Request changes**: at least one finding at or above the profile's `fix_threshold` (BLOCKER or HIGH by default).

Follow it with a colon and the reason in one line. The second line is **Confidence:** high, medium, or low, and what it rests on: how much of the diff you read and which checks ran with their result.

## Sections

In this order:

- **Summary**: the summary stage's note.
- **Intent**: the intent stage's result: the intent and its source, the expected outcome, and whether it was delivered.
- **Pros** and **Cons**: at most three each, concrete and about this change. When there is nothing worth saying, write "None worth noting" rather than inventing one.
- **Findings**: every finding, numbered, intent findings first, then by level from BLOCKER to LOW. The verdict counts the ones at or above `fix_threshold`. With no findings, write "None", and let the confidence line say what supports that. Each finding is:
  - a headline: `#### N. **LEVEL** · [location](link): what goes wrong, in one sentence`;
  - **Fix:** the change that resolves it, in one line;
  - a collapsed `<details>` with **How it was found:**, **Why it is a problem:**, and **Side effects:** (what else it breaks or who it reaches), then the evidence stage's **Reproduce:**, **Observed:**, and **Reach:** when the finding has them.
- **Not checked:** one line on what this review could not verify (tests not run, parts not read, a profile or model that could not be applied), or "nothing".
- **Context** (collapsed): pre-existing problems found on the way, and the profile sources.

## Links

- Link every finding to the exact place. On GitHub, use a permalink to the reviewed commit: `https://github.com/<owner>/<repo>/blob/<sha>/<path>#L<line>`, or `#L<start>-L<end>` for a range, with `<sha>` from `git rev-parse HEAD` on the reviewed head and the repository from `git remote get-url origin`. Use the commit, never a branch name: a branch moves and the link would drift.
- An intent finding links to where the intent should be: the pull request (`/pull/<n>`) or the commit (`/commit/<sha>`).
- On another host, use its equivalent permalink. With no host, write `path:line` as the location, without a link.

## Skeleton

Every comment follows [`report-skeleton.md`](../report-skeleton.md), so reviews read alike from one person to the next, while each stays written for its reader.

### Fixed

- One comment, never inline.
- The skeleton's sections, in its order. A section with nothing to say says so ("None", "None worth noting", "nothing"); it never disappears.
- Each finding: a linked headline and its fix visible, its reasoning collapsed under it.
- The verdict, every headline, and **Not checked** stay outside `<details>`.

### Yours

The wording, tone, and emphasis; how much each section and finding says; the language of the headings; and any section the requester asks for, placed before **Not checked**. The requester's instructions on all of this win. The fixed parts change only when the requester explicitly asks for another format; then say so in **Context**.

## Example

````markdown
**Verdict: Request changes**: stacked coupons can make the total negative, and nothing says how stacking should work.
**Confidence:** high: read the whole diff (2 files, +13/−4); the 3 project tests pass; both code findings reproduced.

**Summary**
Adds `apply_discounts` so several percentage coupons apply to one order; `apply_discount` now delegates to it. Risk area: the amount charged.

**Intent**
- **Intent:** let customers stack coupons (commit message; no pull request description).
- **Expected outcome:** not stated: whether 60% + 60% adds up, is capped, or compounds.
- **Delivered:** cannot be judged until the outcome is stated; see finding 1.

**Pros**
- Each coupon is validated before it is applied.
- `apply_discount` keeps its signature and reuses the new function.

**Cons**
- Money moved from integer arithmetic to floats.

**Findings**

#### 1. **HIGH** · [commit 37c1c3a](https://github.com/example/shop/commit/37c1c3a): nothing says how stacked coupons combine.
**Fix:** state in the pull request whether coupons add up (capped at 100%) or apply one after another.

<details><summary>Details</summary>

**How it was found:** the commit message is the only source of intent, and it names the feature but not its result.
**Why it is a problem:** finding 2 is a bug under "add up" and impossible under "compound"; the review cannot tell which.
**Side effects:** tests cannot pin the rule, so the next change to it can silently flip it.

</details>

#### 2. **HIGH** · [discount.py:11](https://github.com/example/shop/blob/37c1c3a/discount.py#L11): coupons adding up to more than 100% make the total negative.
**Fix:** reject, or cap at 100%, a combined discount over 100%.

<details><summary>Details</summary>

**How it was found:** each coupon is checked to be 0 to 100, but the total uses their sum.
**Why it is a problem:** the order is charged a negative amount.
**Side effects:** a payment flow that accepts it would credit the customer; revenue reports go negative.
**Reproduce:** `PYTHONPATH=<project> python3 stacking.py`

```python
from discount import apply_discounts

print(apply_discounts(1000, [60, 60]))
```

**Observed:** before, no stacking (`ImportError`); after, `-200`.
**Reach:** edge case: two or more coupons over 100% combined.

</details>

#### 3. **HIGH** · [discount.py:11](https://github.com/example/shop/blob/37c1c3a/discount.py#L11): a single discount now charges one cent less on many totals.
**Fix:** go back to integer arithmetic: `total - total * percent // 100`.

<details><summary>Details</summary>

**How it was found:** the base subtracted an integer discount; the change rounds a float product.
**Why it is a problem:** existing callers of `apply_discount` get different amounts with no change on their side.
**Side effects:** totals stop matching invoices produced before the change.
**Reproduce:** `PYTHONPATH=<project> python3 rounding.py`, printing `apply_discount(total, 10)` for 999, 1005, and 1999.
**Observed:** 900 → 899, 905 → 904, 1800 → 1799.
**Reach:** common path: any total whose discount is not a whole number of cents.

</details>

#### 4. **LOW** · [discount.py:6](https://github.com/example/shop/blob/37c1c3a/discount.py#L6): `ps` does not say what it holds.
**Fix:** rename it to `percents`.

<details><summary>Details</summary>

**How it was found:** reading the new signature.
**Why it is a problem:** readers must open the body to learn it is a list of percentages.
**Side effects:** none.

</details>

**Not checked:** behavior in the real checkout; tests use plain values.

<details><summary>Context</summary>

No pre-existing problems found. Profile: the skill defaults.

</details>
````
