# Report skeleton

The shape every review comment follows; [`modules/output.md`](modules/output.md) says which parts are fixed and which are yours. Replace each `{...}`; repeat the finding block once per finding; keep the order.

````markdown
**Verdict: {Approve | Approve with notes | Request changes}**: {the reason, in one line}
**Confidence:** {high | medium | low}: {what it rests on: what you read, what ran, and the result}

**Summary**
{the summary stage's note}

**Intent**
- **Intent:** {what the change is for} ({where it is stated})
- **Expected outcome:** {what should be observably true, or "not stated"}
- **Delivered:** {yes | no | cannot be judged}: {why}

**Pros**
- {at most three, or "None worth noting"}

**Cons**
- {at most three, or "None worth noting"}

**Findings**

#### {N}. **{BLOCKER | HIGH | MEDIUM | LOW}** · [{path:line or where the intent should be}]({permalink}): {what goes wrong, in one sentence}
**Fix:** {the change that resolves it, in one line}

<details><summary>Details</summary>

**How it was found:** {what you read or ran}
**Why it is a problem:** {the consequence}
**Side effects:** {what else it breaks or who it reaches, or "none"}
**Reproduce:** {command and runnable block, when the finding has one}
**Observed:** {before and after, or expected against actual}
**Reach:** {common path | edge case | extreme edge}: {the input that triggers it}

</details>

**Not checked:** {what this review could not verify, or "nothing"}

<details><summary>Context</summary>

{pre-existing problems found on the way; profile sources}

</details>
````
