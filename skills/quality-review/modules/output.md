# Output

## Rule

Write for a person who reads the report once, often someone else's code: lead with the verdict, keep the visible part to at most 15 lines, and move detail into `<details>` instead of dropping it. Never put BLOCKER or HIGH findings, or what you could not check, inside `<details>`: the finding line stays visible, and its evidence follows it, collapsed.

## Voice

- Write in the requester's language.
- Plain words, no agent jargon: no stages, modules, cycles, or contracts unless the reader uses those words.
- Say what breaks and when: "returns an empty list when the cache is cold", not "potential issue with caching".
- Talk about the code, not its author. No filler praise, no stacked hedges.

## Verdict

The first line is one of:

- **Approve**: no BLOCKER or HIGH; anything left is optional.
- **Approve with notes**: nothing that must be fixed, but MEDIUM findings worth doing soon.
- **Request changes**: at least one finding at or above the profile's `fix_threshold` (BLOCKER or HIGH by default), or the change does not do what its intent says.

Follow it with a dash and the reason in one line. The second line is **Confidence:** high, medium, or low, and what it rests on: how much of the diff you read and which checks ran with their result.

## Sections

- **Pros** and **Cons**: at most three each, concrete and about this change. When there is nothing worth saying, write "None worth noting" rather than inventing one.
- **Must fix**: every finding at or above the profile's `fix_threshold` (BLOCKER and HIGH by default), one line each: level, `file:line`, what goes wrong and when, and the fix in a few words. Under each line, the evidence stage's record in a collapsed block titled with whether it reproduced and its reach. Omit the section when it is empty.
- **Not checked:** one line on what this review could not verify (tests not run, parts not read, a profile or model that could not be applied), or "nothing".
- **Other findings** (collapsed): MEDIUM, then LOW, one line each in the same form, with their evidence when they have it. The summary title counts them.
- **Summary and context** (collapsed): the summary stage's note, pre-existing problems, and the profile sources.

## Template

````markdown
**Verdict: Request changes**: `fetch_page` retries forever when the server keeps failing.
**Confidence:** high: read the whole diff; `pytest tests/client` ran, 42 passed.

**Pros**
- Pagination now follows the `next` link instead of guessing page numbers.
- Each new branch has a test.

**Cons**
- Retry logic is copied into two clients rather than shared.

**Must fix**
- **HIGH** `client.py:88`: on repeated 5xx responses `fetch_page` never stops retrying; cap the attempts.

<details><summary>Evidence: reproduced, common path</summary>

**How it was found:** read the retry loop in `fetch_page`; the 5xx branch never counts attempts.
**Reproduce:** `python3 repro.py`, with a fake server that always answers 503:

```python
from client import fetch_page
from tests.fakes import failing_server

with failing_server(status=503) as url:
    fetch_page(url, timeout=1)
```

**Observed:** base raises `RetryError` after 3 attempts; the change is still retrying after 60 s and 1,200 requests.
**Reach:** common path: any outage longer than one request.

</details>

**Not checked:** behavior against the real API; tests use a fake server.

<details><summary>Other findings (1 MEDIUM, 1 LOW)</summary>

- **MEDIUM** `client.py:120`: a page with no `next` key and no items raises `KeyError`; treat it as the last page.
- **LOW** `client.py:40`: `res` reads better as `response`.

</details>

<details><summary>Summary and context</summary>

The summary note, any pre-existing problems found on the way, and the profile sources.

</details>
````
