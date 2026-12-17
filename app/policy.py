"""Programme rules the action tools enforce. Each cites the FAQ it comes from.

Where two FAQs answer the same question, the newer one wins (F017 replaces F002).
"""

from datetime import timedelta

# F017 (2026-09-01): "Sessions can be rescheduled with at least 12 hours' notice.
# Each student can reschedule up to 3 sessions a month."
RESCHEDULE_MIN_NOTICE = timedelta(hours=12)
RESCHEDULES_PER_MONTH = 3

# F016 (2026-11-15): "There are no sessions from 30 December to 3 January."
WINTER_BREAK = ((12, 30), (1, 3))  # (month, day) inclusive, wraps the year end


def in_winter_break(d) -> bool:
    (m1, d1), (m2, d2) = WINTER_BREAK
    md = (d.month, d.day)
    return md >= (m1, d1) or md <= (m2, d2)


MAX_TEXT = 2000  # free-text fields (summary, feedback)
