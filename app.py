import os
import streamlit as st, numpy as np, cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import core, db

st.set_page_config(page_title="SafeFind", page_icon="🔎")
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


def norm(s):
    return " ".join(str(s).lower().split())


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

            # duplicate check 1: same face
            ranked = core.rank(emb, [(c["id"], c["emb"]) for c in existing])
            face_dup = ranked[0] if ranked and ranked[0][1] >= core.THRESHOLD else None

            # duplicate check 2: same name and age
            detail_dup = next((c["id"] for c in existing
                               if norm(c["name"]) == norm(name) and c["age"] == int(age)), None)

            if face_dup:
                st.warning(f"This child is already registered as **Case #{face_dup[0]}** "
                           f"(photo similarity {face_dup[1]:.2f}). No new case was created.")
            elif detail_dup:
                st.warning(f"A child with the same name and age is already registered as "
                           f"**Case #{detail_dup}**. No new case was created.")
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
    st.write("Take a photo. No account needed. The same child can be reported by anyone, any number of times.")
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
            st.error(f"Photo not usable: {qc['reason']}. Try again in better light, closer, facing the camera.")
        else:
            emb = core.embed_img(img)
            sid = db.add_sighting(lat, lon, note, emb, to_jpg(img))

            # compare against all registered open cases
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
    if st.text_input("Password", type="password") != verifier_password():
        st.stop()
    cands = db.matches("candidate")
    if cands:
        st.error(f"🔔 {len(cands)} possible match(es) found. Please review below.")
    else:
        st.info("No possible matches waiting. New ones appear here when a sighting matches a registered case.")
    for m in cands:
        case, sight = db.get_case(m["case_id"]), db.get_sighting(m["sighting_id"])
        st.divider()
        st.write(f"**Case #{case['id']} {case['name']}** (age {case['age']}) vs "
                 f"**Sighting #{sight['id']}**, similarity {m['score']:.3f} "
                 f"(threshold {core.THRESHOLD:.3f})")
        a, b = st.columns(2)
        a.image(case["photo"], caption="Registered case")
        b.image(sight["photo"], caption=f"Sighting ({sight['note'] or 'no note'})")
        x, y = st.columns(2)
        if x.button("Confirm: Verified Found", key=f"c{m['id']}"):
            db.set_match(m["id"], "confirmed")
            db.set_case_status(case["id"], "verified_found")   # alerts stop here
            st.rerun()
        if y.button("Reject", key=f"r{m['id']}"):
            db.set_match(m["id"], "rejected")
            st.rerun()

# ---------------------------------------------------------------- STATS
elif page == "Statistics":
    st.title("Statistics")
    allc = db.cases()
    data = {
        "Open cases": sum(c["status"] == "open" for c in allc),
        "Verified found": sum(c["status"] == "verified_found" for c in allc),
        "Sightings": len(db.sightings()),
        "Candidates": len(db.matches("candidate")),
        "Confirmed": len(db.matches("confirmed")),
        "Rejected": len(db.matches("rejected")),
    }
    cols = st.columns(3)
    for i, (k, v) in enumerate(data.items()):
        cols[i % 3].metric(k, v)
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.bar(list(data.keys()), list(data.values()))
    ax.set_ylabel("count")
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    st.pyplot(fig)