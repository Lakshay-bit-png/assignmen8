"""Read tools return what the data supports, cleaned, and say so when it supports nothing."""

from tests.helpers import ToolTestCase, raw
from app.tools import call_tool


class SampleCallTests(ToolTestCase):
    def test_every_published_sample_call(self):
        for c in raw("sample_calls"):
            with self.subTest(tool=c["tool"]):
                got = call_tool(self.store, c["tool"], c["request"])
                if c["tool"] == "search_faqs":  # only the first result is specified
                    self.assertEqual(got["data"]["results"][0], c["response"]["data"]["results"][0])
                else:
                    self.assertEqual(got, c["response"])


class StudentTests(ToolTestCase):
    def test_messy_name_is_cleaned_and_searchable(self):
        s = self.ok("list_students", "P011", "parent")["students"][0]
        self.assertEqual(s["name"], "Aarav Khanna")  # raw: " aarav khanna"

    def test_name_filter_returns_every_match_for_the_model_to_disambiguate(self):
        names = [s["name"] for s in self.ok("list_students", "C02", "coach", name="aarav")["students"]]
        self.assertEqual(names, ["Aarav Mehta", "Aarav Khanna"])
        names = [s["name"] for s in self.ok("list_students", "C02", "coach", name="Aarav Kh")["students"]]
        self.assertEqual(names, ["Aarav Khanna"])

    def test_paused_student_is_listed_with_status(self):
        self.assertEqual(self.ok("list_students", "P013", "parent")["students"][0]["status"], "paused")

    def test_parent_of_two_must_say_which_child(self):
        msg = self.err("list_sessions", "P004", "parent", "needs_clarification")
        self.assertIn("ST005", msg)
        self.assertIn("ST006", msg)

    def test_single_child_is_implied(self):
        self.assertEqual(self.ok("get_roadmap", "P001", "parent")["student_id"], "ST001")

    def test_unknown_student(self):
        self.err("get_roadmap", "C01", "coach", "not_found", student_id="ST999")


class SessionTests(ToolTestCase):
    def sessions(self, cid, role, sid, status=None):
        args = {"student_id": sid} | ({"status": status} if status else {})
        return self.ok("list_sessions", cid, role, **args)["sessions"]

    def test_utc_times_are_converted_and_classified_by_real_time(self):
        # S007 is stored as 06:00Z = 11:30 IST on the 21st; "now" is 10:00 IST, so it is still upcoming.
        up = self.sessions("ST007", "teen", "ST007", "upcoming")
        self.assertEqual(up[0]["session_id"], "S007")
        self.assertEqual(up[0]["start"], "2026-12-21T11:30:00+05:30")
        # S008 is 12:30Z on the 20th = 18:00 IST, in the past.
        past = self.sessions("ST010", "teen", "ST010", "past")
        self.assertIn("S008", [s["session_id"] for s in past])
        self.assertEqual(next(s for s in past if s["session_id"] == "S008")["start"], "2026-12-20T18:00:00+05:30")

    def test_cancelled_session_is_not_upcoming(self):
        up = [s["session_id"] for s in self.sessions("ST004", "teen", "ST004", "upcoming")]
        self.assertEqual(up, ["S028"])
        everything = {s["session_id"]: s["status"] for s in self.sessions("ST004", "teen", "ST004")}
        self.assertEqual(everything["S009"], "cancelled")

    def test_stale_scheduled_status_is_not_reported_as_fact(self):
        # S006 is still "scheduled" but its time has passed. It is neither upcoming nor known to be completed.
        up = [s["session_id"] for s in self.sessions("ST002", "teen", "ST002", "upcoming")]
        self.assertNotIn("S006", up)
        past = {s["session_id"]: s["status"] for s in self.sessions("ST002", "teen", "ST002", "past")}
        self.assertEqual(past["S006"], "unconfirmed")

    def test_duplicate_session_rows_are_shown_once(self):
        ids = [s["session_id"] for s in self.sessions("ST012", "teen", "ST012")]
        self.assertEqual(ids.count("S057"), 1)

    def test_sorted_earliest_first_and_split_cleanly(self):
        everything = self.sessions("ST001", "teen", "ST001")
        starts = [s["start"] for s in everything]
        self.assertEqual(starts, sorted(starts))
        up = self.sessions("ST001", "teen", "ST001", "upcoming")
        past = self.sessions("ST001", "teen", "ST001", "past")
        self.assertEqual(len(up) + len(past), len(everything))

    def test_missing_summary_is_null_not_empty_or_invented(self):
        s11 = next(s for s in self.sessions("ST009", "teen", "ST009") if s["session_id"] == "S011")
        self.assertIsNone(s11["summary"])

    def test_paused_student_has_no_upcoming_sessions(self):
        self.assertEqual(self.sessions("P013", "parent", "ST013", "upcoming"), [])

    def test_bad_status_value(self):
        self.err("list_sessions", "ST001", "teen", "invalid_request", status="next")


class RoadmapTests(ToolTestCase):
    def test_student_without_roadmap_gets_not_found_not_an_empty_plan(self):
        self.err("get_roadmap", "P015", "parent", "not_found", student_id="ST015")

    def test_milestone_contradicted_by_newer_log_is_unconfirmed(self):
        # Roadmap (2026-12-01) says "Build the first prototype" is done; L057 (2026-12-18) says it is pending.
        goals = self.ok("get_roadmap", "ST002", "teen")["goals"]
        m = next(m for g in goals for m in g["milestones"] if m["milestone_id"] == "ST002-G1-M2")
        self.assertEqual(m["status"], "unconfirmed")
        self.assertEqual(m["recorded_status"], "done")
        self.assertIn("L057", m["note"])

    def test_uncontradicted_milestones_are_unchanged(self):
        goals = self.ok("get_roadmap", "ST002", "teen")["goals"]
        m = next(m for g in goals for m in g["milestones"] if m["milestone_id"] == "ST002-G1-M1")
        self.assertEqual(m, {"milestone_id": "ST002-G1-M1", "title": "Pick a problem to solve",
                             "status": "done", "due_date": "2026-11-04"})


class ProgressTests(ToolTestCase):
    def entries(self, sid, **args):
        return self.ok("get_progress", "C01" if sid in ("ST002",) else "C02", "coach", student_id=sid, **args)["entries"]

    def test_day_first_dates_are_normalised_and_sorted(self):
        e = self.entries("ST002")
        self.assertEqual([x["date"] for x in e], sorted(x["date"] for x in e))
        l006 = next(x for x in e if x["log_id"] == "L006")
        self.assertEqual(l006["date"], "2026-12-17")  # raw: 17/12/2026

    def test_ambiguous_day_first_date(self):
        # 07/12/2026 is 7 December, not 12 July.
        e = self.entries("ST006", **{"from": "2026-12-07", "to": "2026-12-07"})
        self.assertEqual([x["log_id"] for x in e], ["L023"])

    def test_lowercase_student_id_in_data_is_not_lost(self):
        ids = [x["log_id"] for x in self.entries("ST003")]
        self.assertIn("L010", ids)  # raw student_id: "st003"

    def test_range_is_inclusive(self):
        e = self.ok("get_progress", "P012", "parent", student_id="ST012", **{"from": "2026-12-05", "to": "2026-12-10"})["entries"]
        self.assertEqual([x["log_id"] for x in e], ["L046", "L047"])

    def test_bad_ranges_are_rejected(self):
        self.err("get_progress", "P012", "parent", "invalid_request", **{"from": "2026-12-10", "to": "2026-12-01"})
        self.err("get_progress", "P012", "parent", "invalid_request", **{"from": "10/12/2026"})
        self.err("get_progress", "P012", "parent", "invalid_request", **{"to": "2026-02-30"})

    def test_no_entries_is_an_empty_list(self):
        self.assertEqual(self.ok("get_progress", "P015", "parent")["entries"], [])


class FaqTests(ToolTestCase):
    def first(self, query, cid="ST001", role="teen"):
        results = self.ok("search_faqs", cid, role, query=query)["results"]
        return results[0]["faq_id"] if results else None

    def test_superseded_answers_are_never_returned(self):
        for q in ("How do I reschedule a session?", "can I move my session"):
            ids = [f["faq_id"] for f in self.ok("search_faqs", "ST001", "teen", query=q)["results"]]
            self.assertEqual(ids[0], "F017")
            self.assertNotIn("F002", ids)
        ids = [f["faq_id"] for f in self.ok("search_faqs", "ST001", "teen", query="refund policy")["results"]]
        self.assertEqual(ids[0], "F018")
        self.assertNotIn("F003", ids)

    def test_common_questions(self):
        cases = {"how long is a mentor session": "F004", "when are workshops": "F009",
                 "is there a winter break": "F016", "sibling discount": "F015",
                 "can I change my mentor": "F010", "whatsapp support hours": "F022"}
        for q, expected in cases.items():
            with self.subTest(q=q):
                self.assertEqual(self.first(q), expected)

    def test_unrelated_or_partial_matches_return_nothing(self):
        for q in ("what's the weather tomorrow", "retention discount", "the", "?"):
            with self.subTest(q=q):
                self.assertEqual(self.ok("search_faqs", "P001", "parent", query=q)["results"], [])

    def test_query_is_required(self):
        self.err("search_faqs", "ST001", "teen", "invalid_request")
        self.err("search_faqs", "ST001", "teen", "invalid_request", query="   ")
