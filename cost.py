# cost.py — the referee: scores any timetable. Shared by GA, SA and the repair button.
import json, random

HARD_W = 1000   # one hard violation outweighs ANY soft improvement
SOFT_W = {"gaps": 5, "streak": 4, "spread": 3,
          "prefs": 2, "rooms": 2, "balance": 2, "last_slot": 2}

def load_data(path="dataset.json"):
    with open(path) as f:
        return json.load(f)

def build_events(data):
    """Offerings -> events. Theory: 2 single slots. Lab: 1 block of 2 consecutive slots."""
    events = []
    for oi, o in enumerate(data["offerings"]):
        for k in range(o["sessions"]):
            events.append({"offering": oi, "course": o["course"], "sections": o["sections"],
                           "teacher": o["teacher"], "block": o["block"], "session": k})
    return events

def random_tt(data, events, rng):
    n = len(data["days"]) * data["periods_per_day"]
    return [(rng.randrange(n), rng.randrange(len(data["rooms"]))) for _ in events]

def evaluate(tt, data, events):
    P = data["periods_per_day"]
    rooms = data["rooms"]
    teachers = {t["id"]: t for t in data["teachers"]}
    size = {s["id"]: s["size"] for s in data["sections"]}
    brk = set(data["break_slots"]) | set(data.get("event_slots", []))  # Friday break + CSP/events
    hard = {k: 0 for k in ["teacher_clash", "room_clash", "section_clash", "capacity",
                           "room_type", "availability", "break", "lab_cross_day"]}
    soft = {k: 0 for k in SOFT_W}
    tbusy, rbusy, sbusy = {}, {}, {}     # (who, slot) -> how many classes booked there
    off_days, sec_rooms = {}, {}

    for (slot, r), e in zip(tt, events):
        occ = [slot + j for j in range(e["block"])]          # slots this event occupies
        room = rooms[r]; t = teachers[e["teacher"]]
        # ---- hard checks ----
        if e["block"] > 1 and slot % P + e["block"] > P: hard["lab_cross_day"] += 1
        if room["type"] != ("lab" if e["block"] == 2 else "lecture"): hard["room_type"] += 1
        if room["capacity"] < sum(size[s] for s in e["sections"]): hard["capacity"] += 1
        if any(s in brk for s in occ): hard["break"] += 1
        if any(s not in t["available"] and s not in brk for s in occ): hard["availability"] += 1
        # ---- bookkeeping for clash detection ----
        for s in occ:
            tbusy[(e["teacher"], s)] = tbusy.get((e["teacher"], s), 0) + 1
            rbusy[(r, s)] = rbusy.get((r, s), 0) + 1
            for sec in e["sections"]: sbusy[(sec, s)] = sbusy.get((sec, s), 0) + 1
        off_days.setdefault(e["offering"], set()).add(slot // P)
        for sec in e["sections"]: sec_rooms.setdefault(sec, set()).add(r)
        # ---- soft checks per event ----
        pr = t["prefs"]
        if pr:
            if pr.get("avoid_first") and any(s % P == 0 for s in occ): soft["prefs"] += 1
            if pr.get("avoid_last") and any(s % P == P - 1 for s in occ): soft["prefs"] += 1
        if e["block"] == 1 and slot % P == P - 1: soft["last_slot"] += 1

    # a booking count of 3 means 2 extra classes = 2 clashes
    for m, key in [(tbusy, "teacher_clash"), (rbusy, "room_clash"), (sbusy, "section_clash")]:
        hard[key] = sum(v - 1 for v in m.values() if v > 1)

    # ---- soft checks per day ----
    def day_map(busy):
        dm = {}
        for (who, s) in busy:
            d, p = divmod(s, P)
            dm.setdefault(who, {}).setdefault(d, []).append(p)
        return dm

    for sec, days in day_map(sbusy).items():
        for ps in days.values():
            ps = sorted(set(ps))
            soft["gaps"] += (ps[-1] - ps[0] + 1) - len(ps)   # idle holes between classes
            run = 1
            for i in range(1, len(ps)):
                run = run + 1 if ps[i] == ps[i-1] + 1 else 1
                if run == 4: soft["streak"] += 1             # 4+ classes back-to-back
        soft["rooms"] += max(0, len(sec_rooms.get(sec, set())) - 2)  # room-hopping

    for tch, days in day_map(tbusy).items():
        for ps in days.values():
            ps = sorted(set(ps))
            run = 1
            for i in range(1, len(ps)):
                run = run + 1 if ps[i] == ps[i-1] + 1 else 1
                if run == 4: soft["streak"] += 1
            soft["balance"] += max(0, len(ps) - 2)           # 3+ class days = uneven load

    for oi, ds in off_days.items():                          # same course twice on one day?
        sessions = sum(1 for e in events if e["offering"] == oi)
        soft["spread"] += sessions - len(ds)

    H = sum(hard.values())
    S = sum(SOFT_W[k] * soft[k] for k in soft)
    return {"cost": HARD_W * H + S, "hard": H, "soft": S,
            "hard_detail": hard, "soft_detail": soft}

if __name__ == "__main__":
    data = load_data()
    events = build_events(data)
    rep = evaluate(random_tt(data, events, random.Random(0)), data, events)
    print(f"events={len(events)}")
    print(f"RANDOM timetable -> cost={rep['cost']}  hard={rep['hard']}  soft={rep['soft']}")
    print("hard:", {k: v for k, v in rep["hard_detail"].items() if v})
    print("soft:", rep["soft_detail"])