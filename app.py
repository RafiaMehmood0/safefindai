import os
import streamlit as st, numpy as np, cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import core, db

st.set_page_config(page_title="SafeFind", page_icon="🔎", layout="wide")
db.init_db()


@st.cache_resource
def warm_up():
    core.model()
    return True


warm_up()


def read_img(f):
    return cv2.imdecode(np.frombuffer(f.getvalue(), np.uint8), cv2.IMREAD_COLOR)


def to_jpg(img):
    return cv2.imencode(".jpg", img)[1].tobytes()


def run_alerts(case_id, hours):
    """Simulated SMS/push. Closed or verified cases never alert."""
    case = db.get_case(case_id)
    if case is None or case["status"] != "open":
        return None, 0
    r = core.radius_for(hours)
    n = 0
    for u in db.users():
        if core.haversine(case["lat"], case["lon"], u["lat"], u["lon"]) <= r:
            db.add_alert(case_id, u["id"], r,
                         f"ALERT: {case['name'].split()[0]}, age {case['age']}, missing. "
                         f"Last seen within {r} km of you. Report sightings via SafeFind.")
            n += 1
    return r, n


def verifier_password():
    if os.environ.get("VERIFIER_PW"):
        return os.environ["VERIFIER_PW"]
    try:
        return st.secrets["VERIFIER_PW"]
    except Exception:
        return "admin123"


page = st.sidebar.radio("Menu", ["Register missing child", "Report sighting",
                                 "Alerts (simulated)", "Verifier", "Statistics"])

# ---- verifier notification (shown on every page)
pending = len(db.matches("candidate"))
if pending:
    st.sidebar.error(f"🔔 {pending} possible match(es) waiting for the verifier")
else:
    st.sidebar.success("No matches waiting")
st.sidebar.caption(f"Match threshold: {core.THRESHOLD:.3f}")
st.sidebar.caption("Demo uses synthetic data and consented photos only.")

# ---------------------------------------------------------------- REGISTER
if page == "Register missing child":
    st.title("Register a missing child")
    name = st.text_input("Child name (demo / synthetic)")
    age = st.number_input("Age", 0, 18, 8)
    c1, c2 = st.columns(2)
    lat = c1.number_input("Last seen latitude", value=33.68, format="%.5f")
    lon = c2.number_input("Last seen longitude", value=73.04, format="%.5f")
    photo = st.file_uploader("Clear frontal photo", type=["jpg", "jpeg", "png"])

    if photo and st.button("Register case"):
        img = read_img(photo)
        qc = core.quality(img)
        if not name.strip():
            st.error("Enter a name.")
        elif not qc["ok"]:
            st.error(f"Photo rejected: {qc['reason']}. Please upload a clearer frontal photo.")
        else:
            emb = core.embed_img(img)
            existing = db.cases("open")

            # duplicate check: same face only (name and age are ignored)
            ranked = core.rank(emb, [(c["id"], c["emb"]) for c in existing])
            face_dup = ranked[0] if ranked and ranked[0][1] >= core.THRESHOLD else None

            if face_dup:
                st.warning(f"This child is already registered as **Case #{face_dup[0]}** "
                           f"(photo similarity {face_dup[1]:.2f}). No new case was created.")
            else:
                cid = db.add_case(name.strip(), int(age), lat, lon, emb, to_jpg(img))
                st.success(f"Case #{cid} registered.")
                sights = db.sightings()
                ranked = core.rank(emb, [(s["id"], s["emb"]) for s in sights])
                found = 0
                for sid, score in ranked[:5]:
                    if score >= core.THRESHOLD:
                        db.add_match(cid, sid, score)
                        found += 1
                st.info(f"Checked {len(sights)} earlier sighting(s): "
                        f"{found} possible match(es) sent to the verifier.")
                r, n = run_alerts(cid, 0)
                st.info(f"Alert sent to {n} users within {r} km (simulated).")

# ---------------------------------------------------------------- SIGHTING
elif page == "Report sighting":
    st.title("I found a lost child")
    st.write("Take a photo. No account needed. The same child can be reported "
             "by anyone, any number of times.")
    cam = st.camera_input("Take a photo")
    up = st.file_uploader("...or upload one", type=["jpg", "jpeg", "png"])
    photo = cam or up
    c1, c2 = st.columns(2)
    lat = c1.number_input("Latitude", value=33.68, format="%.5f")
    lon = c2.number_input("Longitude", value=73.04, format="%.5f")
    note = st.text_input("Note (optional)")
    if photo and st.button("Submit sighting"):
        img = read_img(photo)
        qc = core.quality(img)
        if not qc["ok"]:
            st.error(f"Photo not usable: {qc['reason']}. "
                     "Try again in better light, closer, facing the camera.")
        else:
            emb = core.embed_img(img)
            sid = db.add_sighting(lat, lon, note, emb, to_jpg(img))

            open_cases = db.cases("open")
            ranked = core.rank(emb, [(c["id"], c["emb"]) for c in open_cases])
            found = 0
            for cid, score in ranked[:5]:
                if score >= core.THRESHOLD:
                    db.add_match(cid, sid, score)   # becomes a verifier notification
                    found += 1

            st.success("Thank you. Your report was received. "
                       "Please stay with the child if it is safe.")
            if found:
                st.info(f"A possible match was found and the verifier has been notified "
                        f"({found} candidate(s)). Details are only visible to verifiers.")
            else:
                st.info("No registered case matches this child right now. "
                        "Your report is saved and will be checked against future cases.")

# ---------------------------------------------------------------- ALERTS
elif page == "Alerts (simulated)":
    st.title("Geo-fenced alerts")
    open_cases = db.cases("open")
    if not open_cases:
        st.info("No open cases.")
    else:
        opts = {f"#{c['id']} {c['name']}": c["id"] for c in open_cases}
        choice = st.selectbox("Case", list(opts))
        hours = st.slider("Hours since report (simulation)", 0.0, 6.0, 0.0, 0.5)
        st.write(f"Current radius: **{core.radius_for(hours)} km**")
        if st.button("Send alerts for this time"):
            r, n = run_alerts(opts[choice], hours)
            st.success(f"Alerted {n} users within {r} km.")
    st.subheader("Alert log (latest 50)")
    rows = db.alerts()
    if rows:
        lines = [f"case {r['case_id']} | user {r['user_id']} | {r['radius']} km | {r['message']}"
                 for r in rows[:50]]
        st.text("\n".join(lines))
    else:
        st.write("No alerts yet.")

# ---------------------------------------------------------------- VERIFIER
elif page == "Verifier":
    st.title("Verifier dashboard")
    st.caption("Default password is admin123 unless you set VERIFIER_PW in Secrets.")
    if st.text_input("Password", type="password", key="vpw") != verifier_password():
        st.stop()

    if pending:
        st.error(f"🔔 {pending} possible match(es) waiting for review.")

    STATUS_LABEL = {"open": "🟡 Open", "verified_found": "🟢 Verified found"}
    MATCH_LABEL = {"candidate": "⏳ Pending review", "confirmed": "✅ Confirmed",
                   "rejected": "❌ Rejected", "closed": "⚪ Closed (case already found)"}

    # every case with its matches
    data = [(c, db.matches_for_case(c["id"])) for c in db.cases()]

    def is_pending(ms):
        return any(m["status"] == "candidate" for m in ms)

    n_all = len(data)
    n_review = sum(1 for c, ms in data if is_pending(ms))
    n_matched = sum(1 for c, ms in data if len(ms) > 0)
    n_nomatch = sum(1 for c, ms in data if len(ms) == 0)
    n_found = sum(1 for c, ms in data if c["status"] == "verified_found")

    FILTERS = {
        f"All cases ({n_all})": lambda c, ms: True,
        f"Matched, needs review ({n_review})": lambda c, ms: is_pending(ms),
        f"Matched, any status ({n_matched})": lambda c, ms: len(ms) > 0,
        f"No match yet ({n_nomatch})": lambda c, ms: len(ms) == 0,
        f"Verified found ({n_found})": lambda c, ms: c["status"] == "verified_found",
    }
    filt = st.radio("Filter the case log", list(FILTERS), horizontal=True)
    shown = [(c, ms) for c, ms in data if FILTERS[filt](c, ms)]

    # ------------------------------------------------ CASE LOG
    st.subheader("Case log")
    if not data:
        st.info("No cases registered yet.")
    elif not shown:
        st.info("No cases match this filter.")
    else:
        h = st.columns([1, 1, 3, 2, 3, 1])
        for col, title in zip(h, ["Photo", "Case", "Name (age)", "Status", "Sightings", ""]):
            col.markdown(f"**{title}**")
        for c, ms in shown:
            row = st.columns([1, 1, 3, 2, 3, 1])
            row[0].image(c["photo"], width=60)
            row[1].write(f"#{c['id']}")
            row[2].write(f"{c['name']} ({c['age']})")
            row[3].write(STATUS_LABEL.get(c["status"], c["status"]))
            if not ms:
                row[4].write("No match")
            else:
                npend = sum(1 for m in ms if m["status"] == "candidate")
                row[4].write(f"{len(ms)} matched" + (f", **{npend} to review**" if npend else ""))
            if row[5].button("Review", key=f"sel{c['id']}"):
                st.session_state["sel_case"] = c["id"]

    # ------------------------------------------------ CASE DETAILS + ACTIONS
    sel = st.session_state.get("sel_case")
    case = db.get_case(sel) if sel else None
    if case is not None:
        ms = db.matches_for_case(case["id"])
        st.divider()
        st.subheader(f"Case #{case['id']}: {case['name']} (age {case['age']})")
        left, right = st.columns([1, 3])
        left.image(case["photo"], caption="Registered photo", width=200)
        right.write(f"Status: **{STATUS_LABEL.get(case['status'], case['status'])}**")
        right.write(f"Last seen: {case['lat']:.4f}, {case['lon']:.4f}")
        right.write(f"Sightings matched: {len(ms)}")
        if not ms:
            right.info("No sighting has matched this case yet. Nothing to review.")
        if right.button("Close details"):
            st.session_state["sel_case"] = None
            st.rerun()

        for m in ms:
            s = db.get_sighting(m["sighting_id"])
            if s is None:
                continue
            st.markdown("---")
            a, b = st.columns([1, 3])
            a.image(s["photo"], caption=f"Sighting #{s['id']}", width=200)
            b.write(f"Similarity **{m['score']:.3f}** (threshold {core.THRESHOLD:.3f})")
            b.write(f"Note: {s['note'] or 'none'}")
            b.write(MATCH_LABEL.get(m["status"], m["status"]))
            if m["status"] == "candidate" and case["status"] == "open":
                x, y = b.columns(2)
                if x.button("Confirm: Found", key=f"c{m['id']}"):
                    db.set_match(m["id"], "confirmed")
                    db.close_other_pending(case["id"], m["id"])
                    db.set_case_status(case["id"], "verified_found")   # alerts stop here
                    st.rerun()
                if y.button("Reject", key=f"r{m['id']}"):
                    db.set_match(m["id"], "rejected")
                    st.rerun()
    elif sel:
        st.session_state["sel_case"] = None

    st.divider()
    with st.expander("Danger zone: clear all data"):
        st.write("Deletes every case, sighting, match and alert. Use this to start a clean demo.")
        sure = st.checkbox("I understand this cannot be undone", key="sure_reset")
        if st.button("Clear all data") and sure:
            db.reset_all()
            st.session_state["sel_case"] = None
            st.success("All data cleared.")
            st.rerun()

# ---------------------------------------------------------------- STATS
elif page == "Statistics":
    st.title("Statistics")
    allc = db.cases()
    n_open = sum(c["status"] == "open" for c in allc)
    n_found = sum(c["status"] == "verified_found" for c in allc)
    n_sight = len(db.sightings())
    n_pend = len(db.matches("candidate"))
    n_conf = len(db.matches("confirmed"))
    n_rej = len(db.matches("rejected"))

    st.subheader("Current status")
    a, b = st.columns(2)
    a.metric("Open cases", n_open)
    b.metric("Matches waiting for verifier", n_pend)

    st.subheader("All-time totals (since last reset)")
    cols = st.columns(3)
    cols[0].metric("Cases registered", len(allc))
    cols[1].metric("Verified found", n_found)
    cols[2].metric("Sightings reported", n_sight)
    cols = st.columns(2)
    cols[0].metric("Matches confirmed", n_conf)
    cols[1].metric("Matches rejected", n_rej)

    if len(allc) + n_sight == 0:
        st.info("No data yet.")
    else:
        d = {"Open": n_open, "Found": n_found, "Sightings": n_sight,
             "Pending": n_pend, "Confirmed": n_conf, "Rejected": n_rej}
        fig, ax = plt.subplots(figsize=(7, 3.5))
        ax.bar(list(d.keys()), list(d.values()))
        ax.set_ylabel("count")
        plt.tight_layout()
        st.pyplot(fig)
    st.caption("Totals count everything recorded since the app started or was last cleared. "
               "Use Verifier, Danger zone, Clear all data to reset them.")