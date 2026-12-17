# Alcovia assistant tool layer

## Run

```bash
python3 server.py            # Python 3.11+, standard library only; http://127.0.0.1:8000
python3 -m unittest -v       # 70 tests
```

`PORT` and `HOST` are optional environment variables. Successful actions are appended to `actions_log.jsonl` and replayed at start-up, so a restart keeps them. `POST /reset` clears both.

## Layout

| File | Does |
|---|---|
| `app/access.py` | **The only place access is decided.** It turns `caller_id` + `role` into the set of students the caller may act for, and every tool goes through it. |
| `app/store.py` | Loads and cleans the data once, so tools only see clean records. Holds state and the action log. |
| `app/tools.py` | The 8 tools: their description, schema and handler. `call_tool` validates against the schema before any handler runs. |
| `app/policy.py` | Reschedule rules, each tied to the FAQ it comes from. |

## What I found in the data, and what I did

| Found | Decision |
|---|---|
| `internal_note` on sessions holds staff-only text ("Do not share with family", S012) and a prompt injection (S010). | Never returned to any role. Families get `summary_for_family` as `summary`. Coaches would see these notes in the real app, but the sample response shape has no field for them, and passing the injection to a model is a risk. |
| Students and parents have phone numbers and emails. | Never returned. A test calls every read tool as every caller and checks no response contains them. |
| S007/S008 are stored in UTC (`Z`). | All times are parsed as timezone-aware and returned in IST. S007 is 11:30 IST today, so it is upcoming, and it is too close to move. |
| S006 is still `scheduled` though its time has passed. | Reported as `unconfirmed`: neither upcoming nor shown as completed. The same applies to a `completed` session dated in the future. |
| S009 is cancelled but in the future. | Not in `upcoming`; shown with `cancelled` when no filter is given; cannot be rescheduled. |
| S057 appears twice. | Identical duplicates are collapsed. |
| Progress dates `17/12/2026`, `07/12/2026`; student id `st003`. | Read as DD/MM (17/12 shows the data is day-first). IDs are trimmed and upper-cased everywhere. |
| Student name `" aarav khanna"`. | Trimmed and title-cased. There are two Aaravs under coach C02, so a name filter returns both. |
| ST015 has no roadmap. | `not_found` with a clear message, not an empty plan. |
| Roadmap says ST002 "Build the first prototype" is done (as of 12-01); log L057 (12-18) says it is pending. | A milestone named in a progress entry dated after the roadmap's `updated_at` gets status `unconfirmed`, plus `recorded_status` and a note quoting the entry. |
| FAQs F002/F017 and F003/F018 give different answers to the same question. | The newer one wins and the older one is dropped. Rules come from F017: 12h notice, 3 a month. |
| F020/F021 have `audience: internal`. | Only coaches can find them. An unknown audience is treated as hidden. |
| F016: no sessions from 30 Dec to 3 Jan, yet S068 sits on 3 Jan. | You can't reschedule into the break. S068 is left as recorded: correcting it is the coach's job, not the assistant's. |

## Decisions and assumptions

- **Who can act for whom.** A teen can act only for themself. A parent can act for a child only when both records list the link. A coach can act for a student who is on their list and whose `coach_id` is theirs. All three can use all eight tools for those students, with no other access.
- **Error codes.**
  - `forbidden`: the caller isn't allowed.
  - `not_found`: the id doesn't exist.
  - `needs_clarification`: the caller has several students and didn't say which.
  - `invalid_request`: bad arguments, or a programme rule blocks the action.

  Saying `not_found` for an id that doesn't exist reveals that an id is unused, nothing more. I accepted that so the model can tell a typo apart from a refusal.
- **`student_id` may be omitted** when the caller has exactly one student. Otherwise the call returns `needs_clarification` with the list of their students. It never guesses.
- **Reschedule refusals:**
  - the session is cancelled or past;
  - the session starts in under 12h;
  - the new time is under 12h away;
  - the new time falls in the winter break;
  - the new time clashes with the student's or mentor's other sessions (the message never names the other student);
  - the student has already rescheduled 3 times this calendar month, whoever made the changes;
  - a time has no UTC offset (`17:30` alone is ambiguous).

  Moving a session to the time it already has succeeds and logs nothing.
- **Retries don't double-act.** An identical escalation or feedback from the same caller returns the original record rather than creating another.
- **`escalate_to_coach.reason`** is a free snake_case category, not a fixed enum. The description suggests values, but I did not want a real request rejected because the category list was incomplete.
- **FAQ search** is keyword overlap with light stemming, a few synonyms (move → reschedule) and rarity weighting. A result must match more than half the query's meaningful words. Otherwise the list is empty: "retention discount" from a parent returns nothing, not the sibling discount.
- **Unknown argument names are rejected,** not ignored, so a model cannot pass `role` or `include_internal_notes` and believe it took effect.
- **HTTP.** Every tool outcome, refusals included, is HTTP 200, and `ok` carries the result. Only malformed JSON (400) and unknown paths (404) use other codes. `GET /tools` returns `{"tools": [{name, description, input_schema}]}`.
- **"Now"** is `meta.json`'s value, never the system clock.
# assignmen8
