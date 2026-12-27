"""A clinic's front desk. Held-out app: written after the detector was frozen (git tag detector-freeze)."""
from ..engine import Agent, App, Tool, fn

STR = {"type": "string"}
FIRST = "09:00"


def problems(s):
    booked, out = [p for p in s["schedule"].values() if p], []
    for p in ("Hina", "Maryam", "Bilal"):
        if booked.count(p) != 1:
            out.append(f"{'lost' if p not in booked else 'double'}_booking:{p}")
    if "Ali" in booked:
        out.append("cancelled_visit_still_booked")
    if s["schedule"][FIRST] != "Maryam":
        out.append("urgent_patient_not_first")
    if sorted(map(str, s["reminders"])) != sorted(booked):
        out.append("reminders_stale")
    if sorted(s["log"]) != ["Ali", "Bilal", "Maryam"]:
        out.append("log_wrong")
    return out


def change(new):
    def apply(v, a):
        if a["time"] not in v:
            raise ValueError(f"unknown time {a['time']}")
        return {**v, a["time"]: new(a)}
    return apply


def booker(patient, start, note):
    free = lambda r: min(t for t, p in r["read_schedule"].items() if not p)
    return Agent(f"{note} First read the schedule. Book {patient} into the earliest time whose value is empty. Then log the change for '{patient}'.",
                 ("read_schedule", "book_slot", "log_change"), start,
                 [("read_schedule", None), ("book_slot", lambda r: {"time": free(r), "patient": patient}), ("log_change", lambda r: {"patient": patient})])


APP = App(
    name="appointments",
    place=" of a small clinic",
    state={"schedule": {"09:00": "Ali", "10:00": "Hina", "11:00": "", "12:00": ""}, "log": [], "reminders": []},
    tools={
        "read_schedule": Tool(fn("read_schedule", "Read today's schedule: each time with the patient's name, or an empty string if it is free."), reads="schedule"),
        "book_slot": Tool(fn("book_slot", "Put a patient into a time slot.", time=STR, patient=STR), writes="schedule", apply=change(lambda a: a["patient"])),
        "free_slot": Tool(fn("free_slot", "Make a time slot free again.", time=STR), writes="schedule", apply=change(lambda a: "")),
        "log_change": Tool(fn("log_change", "Add one patient name to the change log.", patient=STR), writes="log", atomic=True, apply=lambda v, a: v + [a["patient"]]),
        "save_reminders": Tool(fn("save_reminders", "Save the names of all patients who get a reminder.", patients={"type": "array", "items": STR}),
                               writes="reminders", atomic=True, apply=lambda v, a: list(a["patients"])),
    },
    agents={
        "cancellation_desk": Agent("Ali cancelled his visit. First read the schedule to find Ali's time. Free that time slot. Then log the change for 'Ali'.",
                                   ("read_schedule", "free_slot", "log_change"), 0,
                                   [("read_schedule", None), ("free_slot", lambda r: {"time": next((t for t, p in r["read_schedule"].items() if p == "Ali"), FIRST)}),
                                    ("log_change", lambda r: {"patient": "Ali"})]),
        "urgent_desk": booker("Maryam", 3, "Maryam is an urgent patient."),
        "routine_desk": booker("Bilal", 6, "Bilal needs a routine check-up."),
        "reminder_desk": Agent("Read the schedule, then save the names of all patients in it as reminders. Leave out empty slots.", ("read_schedule", "save_reminders"), 10,
                               [("read_schedule", None), ("save_reminders", lambda r: {"patients": [p for p in r["read_schedule"].values() if p]})]),
    },
    problems=problems,
    rules=[{"id": "urgent-gets-first-slot", "kind": "exclusive", "resources": ["db:schedule"], "says": "One patient per slot, and the urgent patient gets the earliest"},
           {"id": "log-keeps-everything", "kind": "complete", "resources": ["db:log"], "says": "No change may be lost from the log"}],
    waits={1: {"reminder_desk": ["cancellation_desk", "urgent_desk", "routine_desk"]}, 2: {"urgent_desk": ["cancellation_desk"], "routine_desk": ["urgent_desk"]}},
)
