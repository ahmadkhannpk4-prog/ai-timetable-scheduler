# app.py v2 — complete GUI: validation, GA/SA, grids, exports, minimal-change repair
import json, time, math, random
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt
from cost import load_data, build_events, evaluate, random_tt
from solvers import ga, sa, smart_choices

st.set_page_config(page_title="AI Timetable Scheduler", page_icon="🗓️", layout="wide")

st.markdown("""
<style>
* {scrollbar-color:#2A4A7F #0B1220; scrollbar-width:thin;}
::-webkit-scrollbar {width:10px; height:10px;}
::-webkit-scrollbar-track {background:#0B1220;}
::-webkit-scrollbar-thumb {background:#2A4A7F; border-radius:6px;}
::-webkit-scrollbar-thumb:hover {background:#4F8DFF;}
.hero {display:flex; gap:16px; align-items:center; padding:6px 0 2px;}
.hero-badge {font-size:40px; width:72px; height:72px; flex:0 0 72px; display:flex;
  align-items:center; justify-content:center; border-radius:18px;
  background:linear-gradient(135deg,#1B2740,#141D31); border:1px solid #2A4A7F;
  box-shadow:0 0 26px rgba(79,141,255,.28);}
.grad {font-size:2.05rem; font-weight:800; margin:0; line-height:1.15;
  background:linear-gradient(90deg,#4F8DFF,#9B6BFF,#F5A623);
  -webkit-background-clip:text; background-clip:text; -webkit-text-fill-color:transparent;}
.sub {color:#8FA3C8; margin:3px 0 0;}
div[data-testid="stMetric"] {background:linear-gradient(160deg,#141D31,#101A2E);
  border:1px solid #2A4A7F; border-radius:14px; padding:14px 16px; transition:border-color .2s;}
div[data-testid="stMetric"]:hover {border-color:#4F8DFF;}
div[data-testid="stMetric"] label {color:#8FA3C8 !important;}
button[kind="primary"] {background:linear-gradient(90deg,#4F8DFF,#9B6BFF) !important;
  border:none !important; box-shadow:0 0 18px rgba(79,141,255,.35);}
button[kind="primary"]:hover {box-shadow:0 0 28px rgba(155,107,255,.5);}
section[data-testid="stSidebar"] h2, section[data-testid="stSidebar"] h3 {
  border-left:3px solid #4F8DFF; padding-left:10px;}
.step {background:#141D31; border:1px solid #2A4A7F; border-radius:14px; padding:14px 16px; height:100%;}
.step .n {display:inline-flex; width:26px; height:26px; align-items:center; justify-content:center;
  border-radius:8px; background:linear-gradient(135deg,#4F8DFF,#9B6BFF); color:#fff;
  font-weight:700; margin-right:8px;}
.step .d {color:#8FA3C8; font-size:.9rem;}
</style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="hero"><div class="hero-badge">🗓️</div><div>
<h1 class="grad">Intelligent University Timetable Scheduling</h1>
<p class="sub">BSCS-5 AI CCP · GA &amp; SA implemented from scratch · Bahria University Lahore</p>
</div></div>
""", unsafe_allow_html=True)

# ---------------- data ----------------
st.sidebar.header("1 · Data")
up = st.sidebar.file_uploader("Upload dataset.json (or use default)", type=["json"])
REQUIRED = {"days", "periods_per_day", "rooms", "sections", "teachers", "courses", "offerings"}
data = load_data()
if up is not None:
    try:
        d = json.load(up)
        if not REQUIRED.issubset(d):
            raise ValueError("missing required keys")
        data = d
    except Exception as ex:
        st.sidebar.error(f"Bad dataset ({ex}) — default loaded instead.")
events = build_events(data)
P = data["periods_per_day"]
TIMES = ["08:30", "10:00", "11:30", "13:00", "14:30", "16:00"]
times = TIMES if P == len(TIMES) else [f"P{i+1}" for i in range(P)]
st.sidebar.caption(f"{len(data['courses'])} courses · {len(data['sections'])} sections · "
                   f"{len(data['teachers'])} teachers · {len(events)} events")

def validate(d):
    msgs = []
    def ok(cond, txt): msgs.append(("✅ " if cond else "⚠️ ") + txt)
    ok(len(d.get("courses", [])) >= 101, f"{len(d.get('courses', []))} courses (min 101)")
    ok(len(d.get("sections", [])) >= 16, f"{len(d.get('sections', []))} sections (min 16)")
    ok(len(d.get("teachers", [])) >= 35, f"{len(d.get('teachers', []))} teachers (min 35)")
    lec = sum(1 for r in d.get("rooms", []) if r.get("type") == "lecture")
    lab = sum(1 for r in d.get("rooms", []) if r.get("type") == "lab")
    ok(lec >= 8 and lab >= 5, f"{lec} lecture rooms + {lab} labs (min 8+5)")
    tids = {t["id"] for t in d.get("teachers", [])}
    sids = {s["id"] for s in d.get("sections", [])}
    cids = {c["id"] for c in d.get("courses", [])}
    bad = [o for o in d.get("offerings", []) if o.get("teacher") not in tids
           or o.get("course") not in cids or any(s not in sids for s in o.get("sections", []))]
    ok(not bad, f"{len(bad)} offerings with broken references")
    ok(all(t.get("available") for t in d.get("teachers", [])), "all teachers have available slots")
    msgs.append(f"ℹ️ {sum(1 for t in d.get('teachers', []) if t.get('prefs') is None)} "
                "teachers missing preferences (messy data — handled)")
    return msgs

with st.sidebar:
    st.header("2 · Data health")
    for m in validate(data):
        st.caption(m)

# ---------------- solver ----------------
st.sidebar.header("3 · Solver")
algo = st.sidebar.selectbox("Algorithm", ["GA", "SA"])
seed = st.sidebar.number_input("Random seed", 0, 9999, 42)
if algo == "GA":
    gens = st.sidebar.slider("Generations", 10, 150, 60)
    pop = st.sidebar.slider("Population", 10, 60, 30)
    mut = st.sidebar.slider("Mutation rate", 0.0, 0.2, 0.03, step=0.01)
else:
    iters = st.sidebar.slider("Iterations", 2000, 30000, 12000, step=1000)
    T0 = st.sidebar.slider("Start temperature", 100, 5000, 1500)
    alpha = st.sidebar.slider("Cooling rate", 0.990, 0.9999, 0.9995, step=0.0001, format="%.4f")

if st.sidebar.button("🚀 Generate timetable", type="primary", use_container_width=True):
    with st.spinner(f"{algo} is thinking… let it cook"):
        t0 = time.time()
        if algo == "GA":
            r = ga(data, events, seed=seed, pop_size=pop, gens=gens, mut=mut)
        else:
            r = sa(data, events, seed=seed, iters=iters, T0=T0, alpha=alpha)
        r["time"] = time.time() - t0
        r["algo"] = algo
    st.session_state["res"] = r
    st.session_state.pop("repair_info", None)

res = st.session_state.get("res")
base = evaluate(random_tt(data, events, random.Random(0)), data, events)

# ---------------- repair engine ----------------
def reschedule(data, events, tt, kind, target, day=None):
    """Freeze unaffected classes; move only broken ones, most-constrained first."""
    rooms = data["rooms"]; choices = smart_choices(data, events)
    new_tt = tt[:]
    tbusy, rbusy, sbusy = {}, {}, {}
    def forbidden(i, cand):
        slot, r = cand
        if kind == "teacher":
            return events[i]["teacher"] == target and slot // P == day
        return rooms[r]["id"] == target
    def book(i, sign):
        slot, r = new_tt[i]; e = events[i]
        for s in range(slot, slot + e["block"]):
            k = (e["teacher"], s); tbusy[k] = tbusy.get(k, 0) + sign
            k = (r, s);            rbusy[k] = rbusy.get(k, 0) + sign
            for sec in e["sections"]:
                k = (sec, s);      sbusy[k] = sbusy.get(k, 0) + sign
    def score(i, cand):
        slot, r = cand; e = events[i]; c = 0
        for s in range(slot, slot + e["block"]):
            c += tbusy.get((e["teacher"], s), 0) + rbusy.get((r, s), 0)
            for sec in e["sections"]:
                c += sbusy.get((sec, s), 0)
        return c
    affected = [i for i in range(len(events)) if forbidden(i, tt[i])]
    aset = set(affected)
    for i in range(len(events)):
        if i not in aset:
            book(i, +1)
    cand_map = {i: [(s, r) for s in choices[i][0] for r in choices[i][1]
                    if not forbidden(i, (s, r))] for i in affected}
    moved, stuck = [], []
    for i in sorted(affected, key=lambda i: len(cand_map[i])):
        best, best_c = None, None
        for cand in cand_map[i]:
            c = score(i, cand)
            if best_c is None or c < best_c:
                best, best_c = cand, c
            if c == 0:
                break
        if best is None:
            stuck.append((i, "no legal slot/room exists under the new restriction"))
        else:
            if best_c > 0:
                stuck.append((i, "every legal slot is already occupied — capacity exhausted"))
            new_tt[i] = best
            if new_tt[i] != tt[i]:
                moved.append(i)
        book(i, +1)
    return new_tt, moved, stuck, affected

def slot_str(s):
    d, p = divmod(s, P)
    return f"{data['days'][d]} {times[p]}"

def placements(data, events, tt):
    rows = []
    for (slot, ri), e in zip(tt, events):
        room = data["rooms"][ri]["id"]
        for j in range(e["block"]):
            d, p = divmod(slot + j, P)
            rows.append({"course": e["course"], "sections": ",".join(e["sections"]),
                         "teacher": e["teacher"], "room": room, "day": data["days"][d],
                         "time": times[p],
                         "label": f"{e['course']} · {room} · {e['teacher']}"})
    return pd.DataFrame(rows)

# ---------------- empty state: the challenge ----------------
if res is None:
    st.markdown("### 🎯 The challenge")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Random-guess cost", f"{base['cost']:,}")
    c2.metric("Hard violations", base["hard"])
    c3.metric("Events to place", len(events))
    space = round(len(events) * math.log10(len(data["days"]) * P * len(data["rooms"])))
    c4.metric("Search space", f"10^{space}")
    st.write("")
    cols = st.columns(3)
    steps = [("1", "Load", "101 courses · 16 sections · 35 teachers — messy on purpose, validated live."),
             ("2", "Optimize", "GA evolves a population, SA anneals one schedule. Same referee, fair fight."),
             ("3", "Repair", "Teacher on leave? Room closed? Only affected classes move. Never a rebuild.")]
    for col, (n, t, d) in zip(cols, steps):
        col.markdown(f"<div class='step'><span class='n'>{n}</span><b>{t}</b><br>"
                     f"<span class='d'>{d}</span></div>", unsafe_allow_html=True)
    st.write("")
    st.info("👈 Pick **GA** or **SA** in the sidebar and hit **Generate timetable**. "
            "Brute force would face 10⁴⁸² options — your metaheuristics find a legal schedule in seconds.")

# ---------------- result state ----------------
else:
    r = res["report"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Hard violations", r["hard"])
    c2.metric("Soft penalty", r["soft"])
    c3.metric("Total cost", f"{res['cost']:,}", delta=f"{res['cost'] - base['cost']:,} vs random",
              delta_color="inverse")
    c4.metric("Runtime", f"{res['time']:.1f}s")
    if r["hard"] == 0:
        st.success("Feasible timetable — zero hard violations ✅")
    else:
        st.error(f"{r['hard']} hard violations remain ❌")

    with st.expander("Constraint breakdown (error analysis)"):
        hd = {k: v for k, v in r["hard_detail"].items() if v}
        st.write("Hard:", hd or "none ✅")
        st.write("Soft:", r["soft_detail"])

    fig, ax = plt.subplots(figsize=(9, 3.2))
    fig.patch.set_alpha(0); ax.set_facecolor("#101A2E")
    log = res["log"]
    ax.plot(log, color="#4F8DFF", lw=2.5)
    ax.fill_between(range(len(log)), log, min(log) * 0.97, color="#4F8DFF", alpha=0.12)
    ax.set_xlabel("Generation" if res["algo"] == "GA" else "Iteration (×200)", color="#8FA3C8")
    ax.set_ylabel("Best cost", color="#8FA3C8")
    ax.set_title(f"{res['algo']} convergence — flat tail = converged", color="#E9EFFB")
    ax.tick_params(colors="#8FA3C8"); ax.grid(color="#2A4A7F", alpha=0.3)
    for sp in ax.spines.values():
        sp.set_color("#2A4A7F")
    st.pyplot(fig)

    df = placements(data, events, res["tt"])
    view = st.radio("View timetable per:", ["Section", "Teacher", "Room"], horizontal=True)
    if view == "Section":
        d2 = df.assign(section=df["sections"].str.split(",")).explode("section")
        who = st.selectbox("Section", sorted(d2["section"].unique()))
        sub = d2[d2["section"] == who]
    elif view == "Teacher":
        who = st.selectbox("Teacher", sorted(df["teacher"].unique()))
        sub = df[df["teacher"] == who]
    else:
        who = st.selectbox("Room", sorted(df["room"].unique()))
        sub = df[df["room"] == who]

    grid = sub.pivot_table(index="time", columns="day", values="label",
                           aggfunc=" | ".join, fill_value="")
    grid = grid.reindex(index=times, columns=data["days"], fill_value="")
    for s in data.get("break_slots", []):
        d, p = divmod(s, P)
        if not grid.loc[times[p], data["days"][d]]:
            grid.loc[times[p], data["days"][d]] = "🕌 Jumu'ah break"

    def cell_css(v):
        if not isinstance(v, str) or not v:
            return ""
        if "Break" in v:
            return "background-color:rgba(245,166,35,.20); color:#F5A623"
        if " · L" in v:
            return "background-color:rgba(155,107,255,.16)"
        return "background-color:rgba(79,141,255,.10)"

    st.dataframe(grid.style.map(cell_css), use_container_width=True, height=260)
    st.caption("Blue = lecture · Violet = lab · Amber = prayer break")

    st.download_button(f"⬇️ Export this {view} grid (CSV)", grid.to_csv().encode(),
                       f"timetable_{view}_{who}.csv", "text/csv")
    st.download_button("⬇️ Export FULL timetable (CSV)", df.to_csv(index=False).encode(),
                       "timetable_full.csv", "text/csv")

    # ---------------- re-scheduling ----------------
    st.divider()
    st.subheader("🔧 Re-schedule — repair, don't rebuild")
    st.caption("A teacher goes on leave or a room closes → only affected classes move, the rest stay frozen.")
    kind_label = st.radio("Disruption", ["Teacher on leave", "Room closed"], horizontal=True)
    if kind_label == "Teacher on leave":
        target = st.selectbox("Teacher", sorted({e["teacher"] for e in events}), key="rs_t")
        day_name = st.selectbox("Day unavailable", data["days"], key="rs_d")
        kind, day = "teacher", data["days"].index(day_name)
    else:
        target = st.selectbox("Room", [x["id"] for x in data["rooms"]], key="rs_r")
        kind, day = "room", None

    b1, b2 = st.columns(2)
    if b1.button("🔧 Repair timetable", type="primary"):
        old_tt = res["tt"]
        new_tt, moved, stuck, affected = reschedule(data, events, old_tt, kind, target, day)
        rep = evaluate(new_tt, data, events)
        moves = [f"{events[i]['course']} · {','.join(events[i]['sections'])} · {events[i]['teacher']}: "
                 f"{slot_str(old_tt[i][0])} {data['rooms'][old_tt[i][1]]['id']} → "
                 f"{slot_str(new_tt[i][0])} {data['rooms'][new_tt[i][1]]['id']}" for i in moved]
        reasons = [f"{events[i]['course']} · {','.join(events[i]['sections'])}: {why}" for i, why in stuck]
        st.session_state["res"].update(tt=new_tt, report=rep, cost=rep["cost"],
                                       tt_backup=old_tt, report_backup=res["report"])
        st.session_state["repair_info"] = {
            "what": target + (f" on leave {day_name}" if kind == "teacher" else " closed"),
            "affected": len(affected), "moved": len(moved), "moves": moves,
            "stuck": reasons, "hard": rep["hard"]}
        st.rerun()

    if b2.button("↩️ Undo last repair") and res.get("tt_backup"):
        st.session_state["res"].update(tt=res["tt_backup"], report=res["report_backup"],
                                       cost=res["report_backup"]["cost"], tt_backup=None)
        st.session_state.pop("repair_info", None)
        st.rerun()

    info = st.session_state.get("repair_info")
    if info:
        st.markdown(f"**Disruption:** {info['what']} — {info['affected']} classes affected, "
                    f"**{info['moved']} moved**.")
        if info["hard"] == 0:
            st.success(f"✅ Repaired with {info['moved']} minimal changes — zero hard violations.")
        else:
            st.warning(f"⚠️ {info['hard']} hard violations remain — explanation below.")
        for rsn in info["stuck"]:
            st.write("• " + rsn)
        if info["moves"]:
            with st.expander(f"Moved classes ({info['moved']})"):
                for m in info["moves"]:
                    st.write("• " + m)