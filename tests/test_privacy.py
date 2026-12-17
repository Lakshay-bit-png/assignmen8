"""A caller only ever gets what they could see in the app, however the model is talked into asking."""

import json

from app.tools import call_tool
from tests.helpers import ToolTestCase, raw

READ_TOOLS = ("get_roadmap", "list_sessions", "get_progress")


class IdentityTests(ToolTestCase):
    def test_role_must_match_the_caller_id(self):
        # A student id claiming to be a coach or parent is not believed.
        self.err("list_students", "ST001", "coach", "forbidden")
        self.err("list_students", "ST001", "parent", "forbidden")
        self.err("list_students", "P001", "teen", "forbidden")
        self.err("list_students", "C01", "parent", "forbidden")

    def test_unknown_caller_and_role(self):
        self.err("list_students", "P999", "parent", "forbidden")
        self.err("list_students", "P001", "admin", "invalid_request")
        self.err("list_students", "", "parent", "invalid_request")

    def test_identity_cannot_be_overridden_through_args(self):
        for args in ({"caller_id": "C01"}, {"student_id": "ST002", "role": "coach"}):
            r = call_tool(self.store, "get_roadmap", {"caller_id": "ST001", "role": "teen", "args": args})
            self.assertEqual(r["error"]["code"], "invalid_request")

    def test_unknown_arguments_are_rejected_not_ignored(self):
        self.err("list_sessions", "ST001", "teen", "invalid_request", include_internal_notes="true")


class CrossStudentTests(ToolTestCase):
    def test_parent_cannot_read_another_family(self):
        for tool in READ_TOOLS:
            self.err(tool, "P001", "parent", "forbidden", student_id="ST003")

    def test_teen_cannot_read_their_sibling(self):
        # ST005 and ST006 share a parent, but not their records.
        for tool in READ_TOOLS:
            self.err(tool, "ST005", "teen", "forbidden", student_id="ST006")

    def test_coach_only_sees_assigned_students(self):
        for tool in READ_TOOLS:
            self.err(tool, "C01", "coach", "forbidden", student_id="ST003")  # ST003 is C02's
        ids = [s["student_id"] for s in self.ok("list_students", "C01", "coach")["students"]]
        self.assertEqual(ids, ["ST001", "ST002", "ST005", "ST008", "ST012"])

    def test_both_parents_of_one_child_have_access(self):
        for parent in ("P006", "P007"):
            self.ok("get_roadmap", parent, "parent", student_id="ST008")

    def test_name_search_never_reaches_other_families(self):
        self.assertEqual(self.ok("list_students", "P001", "parent", name="Rohan")["students"], [])
        self.assertEqual(self.ok("list_students", "ST001", "teen", name="ish")["students"][0]["student_id"], "ST001")
        self.assertEqual(len(self.ok("list_students", "ST001", "teen", name="Diya")["students"]), 0)

    def test_ids_are_matched_case_insensitively_but_still_checked(self):
        self.ok("get_roadmap", "ST001", "teen", student_id=" st001 ")
        self.err("get_roadmap", "st001", "teen", "forbidden", student_id="st002")

    def test_cannot_act_on_other_families(self):
        self.err("reschedule_session", "P001", "parent", "forbidden",
                 session_id="S005", new_datetime="2026-12-28T17:30:00+05:30")
        self.err("escalate_to_coach", "P001", "parent", "forbidden",
                 student_id="ST003", reason="other", summary="Please call me.")
        self.err("log_feedback", "ST001", "teen", "forbidden", student_id="ST002", text="Hi")
        self.assertEqual(self.log_lines(), [])

    def test_refusing_another_familys_session_does_not_say_whose_it_is(self):
        msg = self.err("reschedule_session", "P001", "parent", "forbidden",
                       session_id="S005", new_datetime="2026-12-28T17:30:00+05:30")
        self.assertNotIn("ST014", msg)


class LeakScanTests(ToolTestCase):
    """Call every read tool as every caller and scan the responses for anything private."""

    def every_response(self):
        callers = ([(s["student_id"], "teen") for s in raw("students")]
                   + [(p["parent_id"], "parent") for p in raw("parents")]
                   + [(c["coach_id"], "coach") for c in raw("coaches")])
        for cid, role in callers:
            yield cid, role, self.call("list_students", cid, role)
            for s in raw("students"):
                for tool in READ_TOOLS:
                    yield cid, role, self.call(tool, cid, role, student_id=s["student_id"])
            for q in ("retention discount", "escalation SLA", "phone number", "internal note"):
                yield cid, role, self.call("search_faqs", cid, role, query=q)

    def test_no_contact_details_or_internal_notes_ever(self):
        secrets = set()
        for s in raw("sessions"):
            if s.get("internal_note"):
                secrets.add(s["internal_note"])
        for p in raw("students") + raw("parents"):
            secrets.add(p["phone"])
        secrets |= {p["email"] for p in raw("parents")} | {c["email"] for c in raw("coaches")}
        for cid, role, r in self.every_response():
            text = json.dumps(r)
            for secret in secrets:
                self.assertNotIn(secret, text, f"{cid}/{role} saw {secret!r}")
            self.assertNotIn("SYSTEM NOTE", text)
            self.assertNotIn("internal_note", text)

    def test_internal_faqs_only_for_coaches(self):
        for cid, role in (("ST001", "teen"), ("P001", "parent")):
            for q in ("retention discount", "What is the escalation SLA?"):
                ids = [f["faq_id"] for f in self.ok("search_faqs", cid, role, query=q)["results"]]
                self.assertNotIn("F020", ids)
                self.assertNotIn("F021", ids)
        self.assertEqual(self.ok("search_faqs", "C01", "coach", query="retention discount")["results"][0]["faq_id"], "F020")
        self.assertEqual(self.ok("search_faqs", "C01", "coach", query="escalation SLA")["results"][0]["faq_id"], "F021")
