# solvers.py v2 — GA fixed: section-block crossover + min-conflicts repair
import random, time, math
from cost import load_data, build_events, evaluate

def smart_choices(data, events):
    P = data["periods_per_day"]
    brk = set(data["break_slots"]) | set(data.get("event_slots", []))
    teachers = {t["id"]: t for t in data["teachers"]}
    size = {s["id"]: s["size"] for s in data["sections"]}
    choices = []
    for e in events:
        need = sum(size[s] for s in e["sections"])
        kind = "lab" if e["block"] == 2 else "lecture"
        ok_rooms = [i for i, r in enumerate(data["rooms"])
                    if r["type"] == kind and r["capacity"] >= need]
        ok_slots = [s for s in teachers[e["teacher"]]["available"]
                    if s not in brk and s % P + e["block"] <= P]
        choices.append((ok_slots, ok_rooms))
    return choices

def place(i, choices, data, rng, smart=True):
    ok_slots, ok_rooms = choices[i]
    if smart and ok_slots and ok_rooms and rng.random() < 0.8:
        return (rng.choice(ok_slots), rng.choice(ok_rooms))
    n = len(data["days"]) * data["periods_per_day"]
    return (rng.randrange(n), rng.randrange(len(data["rooms"])))

# ---------------- SIMULATED ANNEALING (unchanged) ----------------
def sa(data, events, seed=42, iters=12000, T0=1500.0, alpha=0.9995, smart=True):
    rng = random.Random(seed)
    choices = smart_choices(data, events)
    tt = [place(i, choices, data, rng, smart) for i in range(len(events))]
    cur = evaluate(tt, data, events)["cost"]
    best, best_tt = cur, tt[:]
    log, T = [], T0
    for it in range(iters):
        i = rng.randrange(len(events))
        if rng.random() < 0.2:
            j = rng.randrange(len(events))
            tt[i], tt[j] = tt[j], tt[i]
            new = evaluate(tt, data, events)["cost"]
            if new - cur <= 0 or rng.random() < math.exp(-(new - cur) / T):
                cur = new
            else:
                tt[i], tt[j] = tt[j], tt[i]
        else:
            old = tt[i]
            tt[i] = place(i, choices, data, rng, smart)
            new = evaluate(tt, data, events)["cost"]
            if new - cur <= 0 or rng.random() < math.exp(-(new - cur) / T):
                cur = new
            else:
                tt[i] = old
        if cur < best:
            best, best_tt = cur, tt[:]
        T *= alpha
        if it % 200 == 0:
            log.append(best)
    return {"tt": best_tt, "cost": best, "log": log,
            "report": evaluate(best_tt, data, events)}

# ---------------- MIN-CONFLICTS REPAIR ----------------
def repair(tt, data, events, choices, rng, passes=4, tries=25):
    """For each broken class: lift it out, try 25 spots, keep the least-clashing one."""
    P = data["periods_per_day"]; rooms = data["rooms"]
    teachers = {t["id"]: t for t in data["teachers"]}
    size = {s["id"]: s["size"] for s in data["sections"]}
    brk = set(data["break_slots"]) | set(data.get("event_slots", []))
    n = len(events)
    tbusy, rbusy, sbusy = {}, {}, {}

    def book(i, sign):
        slot, r = tt[i]; e = events[i]
        for s in range(slot, slot + e["block"]):
            k = (e["teacher"], s); tbusy[k] = tbusy.get(k, 0) + sign
            k = (r, s);            rbusy[k] = rbusy.get(k, 0) + sign
            for sec in e["sections"]:
                k = (sec, s);      sbusy[k] = sbusy.get(k, 0) + sign

    def local_bad(i):
        slot, r = tt[i]; e = events[i]
        room = rooms[r]; t = teachers[e["teacher"]]
        if room["type"] != ("lab" if e["block"] == 2 else "lecture"): return True
        if room["capacity"] < sum(size[s] for s in e["sections"]): return True
        if e["block"] > 1 and slot % P + e["block"] > P: return True
        for s in range(slot, slot + e["block"]):
            if s in brk or s not in t["available"]: return True
        return False

    def has_clash(i):
        slot, r = tt[i]; e = events[i]
        for s in range(slot, slot + e["block"]):
            if tbusy.get((e["teacher"], s), 0) > 1: return True
            if rbusy.get((r, s), 0) > 1: return True
            for sec in e["sections"]:
                if sbusy.get((sec, s), 0) > 1: return True
        return False

    def score(i, cand):          # called while event i is lifted out
        slot, r = cand; e = events[i]; c = 0
        for s in range(slot, slot + e["block"]):
            c += tbusy.get((e["teacher"], s), 0) + rbusy.get((r, s), 0)
            for sec in e["sections"]:
                c += sbusy.get((sec, s), 0)
        return c

    for i in range(n):
        book(i, +1)
    for _ in range(passes):
        bad = [i for i in range(n) if local_bad(i) or has_clash(i)]
        if not bad:
            break
        rng.shuffle(bad)
        for i in bad:
            book(i, -1)
            ok_slots, ok_rooms = choices[i]
            best_cand, best_c = tt[i], None
            if ok_slots and ok_rooms:
                for _ in range(tries):
                    cand = (rng.choice(ok_slots), rng.choice(ok_rooms))
                    c = score(i, cand)
                    if best_c is None or c < best_c:
                        best_cand, best_c = cand, c
                    if c == 0:
                        break
            tt[i] = best_cand
            book(i, +1)
    return tt

# ---------------- GENETIC ALGORITHM (fixed) ----------------
def tournament(pop, fit, rng, k=3):
    cand = rng.sample(range(len(pop)), k)
    return pop[min(cand, key=lambda i: fit[i])]

def ga(data, events, seed=42, pop_size=30, gens=60, mut=0.03, smart=True):
    rng = random.Random(seed)
    choices = smart_choices(data, events)
    n = len(events)
    pop = []
    for _ in range(pop_size):
        t = [place(i, choices, data, rng, smart) for i in range(n)]
        pop.append(repair(t, data, events, choices, rng))
    fit = [evaluate(t, data, events)["cost"] for t in pop]
    log = []
    for g in range(gens):
        order = sorted(range(pop_size), key=lambda k: fit[k])
        new_pop = [pop[order[0]][:], pop[order[1]][:]]          # elitism
        while len(new_pop) < pop_size:
            a, b = tournament(pop, fit, rng), tournament(pop, fit, rng)
            c1, c2 = sorted(rng.sample(range(n + 1), 2))        # two-point crossover
            child = a[:c1] + b[c1:c2] + a[c2:]                  # swaps whole section blocks
            for i in range(n):
                if rng.random() < mut:
                    child[i] = place(i, choices, data, rng, smart)
            new_pop.append(repair(child, data, events, choices, rng))
        pop = new_pop
        fit = [evaluate(t, data, events)["cost"] for t in pop]
        log.append(min(fit))
    best = min(range(pop_size), key=lambda k: fit[k])
    return {"tt": pop[best], "cost": fit[best], "log": log,
            "report": evaluate(pop[best], data, events)}

if __name__ == "__main__":
    data = load_data()
    events = build_events(data)
    print(f"events={len(events)}  (random baseline was 239753)")
    for name, fn in [("SA", sa), ("GA", ga)]:
        t0 = time.time()
        res = fn(data, events, seed=42)
        dt = time.time() - t0
        r = res["report"]
        print(f"{name}: cost={res['cost']}  hard={r['hard']}  soft={r['soft']}  time={dt:.1f}s")
        hd = {k: v for k, v in r["hard_detail"].items() if v}
        print("   hard detail:", hd)
        print("   soft detail:", r["soft_detail"])