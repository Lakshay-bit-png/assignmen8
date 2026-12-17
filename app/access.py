"""Who the caller is, and which students they may act for. The only place access is decided.

A link counts only when both sides of the data agree:
  - teen:   the caller is that student.
  - parent: the parent lists the student AND the student lists the parent.
  - coach:  the coach lists the student AND the student's coach_id is this coach.
Everything a tool reads or changes is reached through a student_id that passed `student_for`.
"""

from dataclasses import dataclass

from .errors import clarify, forbidden, invalid, not_found
from .store import Store, norm_id

ROLES = ("teen", "parent", "coach")


@dataclass(frozen=True)
class Caller:
    caller_id: str
    role: str
    student_ids: frozenset

    @property
    def is_staff(self) -> bool:
        return self.role == "coach"


def resolve_caller(store: Store, caller_id, role) -> Caller:
    if not isinstance(caller_id, str) or not caller_id.strip():
        raise invalid("caller_id is required.")
    if role not in ROLES:
        raise invalid(f"role must be one of {', '.join(ROLES)}.")
    cid = norm_id(caller_id)

    if role == "teen":
        if cid not in store.students:
            raise forbidden("This caller is not a known student.")
        ids = {cid}
    elif role == "parent":
        parent = store.parents.get(cid)
        if parent is None:
            raise forbidden("This caller is not a known parent.")
        ids = {s for s in parent["student_ids"] if s in store.students and cid in store.students[s]["parent_ids"]}
    else:
        coach = store.coaches.get(cid)
        if coach is None:
            raise forbidden("This caller is not a known coach.")
        ids = {s for s in coach["student_ids"] if s in store.students and store.students[s]["coach_id"] == cid}
    return Caller(cid, role, frozenset(ids))


def _describe(store: Store, ids) -> str:
    return ", ".join(f"{s} ({store.students[s]['name']})" for s in sorted(ids))


def student_for(store: Store, caller: Caller, student_id) -> str:
    """Return the student_id the caller may act for, or refuse.

    If student_id is omitted and the caller has exactly one student, that student is meant.
    """
    if student_id is None:
        if len(caller.student_ids) == 1:
            return next(iter(caller.student_ids))
        if not caller.student_ids:
            raise forbidden("This caller is not linked to any student.")
        raise clarify(f"Which student? Pass student_id. This caller can act for: {_describe(store, caller.student_ids)}.")
    sid = norm_id(student_id)
    if sid in caller.student_ids:
        return sid
    if sid not in store.students:
        raise not_found(f"No student with id {sid}. Use list_students to find the right id.")
    raise forbidden(f"This caller cannot access student {sid}. Do not retry with another id unless the user gave it.")
