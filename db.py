import sqlite3, time, random

DB = "safefind.db"


def conn():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def q(sql, args=()):
    with conn() as c:
        return c.execute(sql, args).fetchall()


def ex(sql, args=()):
    with conn() as c:
        return c.execute(sql, args).lastrowid


def init_db():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS cases(
            id INTEGER PRIMARY KEY, name TEXT, age INTEGER, lat REAL, lon REAL,
            emb BLOB, photo BLOB, status TEXT DEFAULT 'open', created REAL);
        CREATE TABLE IF NOT EXISTS sightings(
            id INTEGER PRIMARY KEY, lat REAL, lon REAL, note TEXT,
            emb BLOB, photo BLOB, created REAL);
        CREATE TABLE IF NOT EXISTS matches(
            id INTEGER PRIMARY KEY, case_id INTEGER, sighting_id INTEGER,
            score REAL, status TEXT DEFAULT 'candidate', created REAL);
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, name TEXT, lat REAL, lon REAL);
        CREATE TABLE IF NOT EXISTS alerts(
            id INTEGER PRIMARY KEY, case_id INTEGER, user_id INTEGER,
            radius REAL, message TEXT, created REAL);
        """)
    if not q("SELECT 1 FROM users LIMIT 1"):          # synthetic nearby users
        random.seed(1)
        for i in range(40):
            ex("INSERT INTO users(name,lat,lon) VALUES(?,?,?)",
               (f"User{i+1}", 33.68 + random.uniform(-0.12, 0.12),
                73.04 + random.uniform(-0.12, 0.12)))


def reset_all():
    """Delete all cases, sightings, matches and alerts (keeps synthetic users)."""
    with conn() as c:
        c.executescript("""
        DELETE FROM matches;
        DELETE FROM alerts;
        DELETE FROM sightings;
        DELETE FROM cases;
        """)


def add_case(name, age, lat, lon, emb, photo):
    return ex("INSERT INTO cases(name,age,lat,lon,emb,photo,created) VALUES(?,?,?,?,?,?,?)",
              (name, age, lat, lon, emb.tobytes(), photo, time.time()))


def add_sighting(lat, lon, note, emb, photo):
    return ex("INSERT INTO sightings(lat,lon,note,emb,photo,created) VALUES(?,?,?,?,?,?)",
              (lat, lon, note, emb.tobytes(), photo, time.time()))


def get_case(cid):
    r = q("SELECT * FROM cases WHERE id=?", (cid,))
    return r[0] if r else None


def cases(status=None):
    if status:
        return q("SELECT * FROM cases WHERE status=? ORDER BY id DESC", (status,))
    return q("SELECT * FROM cases ORDER BY id DESC")


def sightings():
    return q("SELECT * FROM sightings")


def add_match(case_id, sighting_id, score):
    if q("SELECT 1 FROM matches WHERE case_id=? AND sighting_id=?", (case_id, sighting_id)):
        return
    ex("INSERT INTO matches(case_id,sighting_id,score,created) VALUES(?,?,?,?)",
       (case_id, sighting_id, score, time.time()))


def matches(status):
    return q("SELECT * FROM matches WHERE status=? ORDER BY score DESC", (status,))


def matches_for_case(case_id):
    return q("SELECT * FROM matches WHERE case_id=? ORDER BY score DESC", (case_id,))


def set_match(mid, status):
    ex("UPDATE matches SET status=? WHERE id=?", (status, mid))


def close_other_pending(case_id, keep_match_id):
    """When a case is confirmed found, its other pending matches are closed."""
    ex("UPDATE matches SET status='closed' WHERE case_id=? AND status='candidate' AND id!=?",
       (case_id, keep_match_id))


def set_case_status(cid, status):
    ex("UPDATE cases SET status=? WHERE id=?", (status, cid))


def get_sighting(sid):
    r = q("SELECT * FROM sightings WHERE id=?", (sid,))
    return r[0] if r else None


def users():
    return q("SELECT * FROM users")


def add_alert(case_id, user_id, radius, message):
    ex("INSERT INTO alerts(case_id,user_id,radius,message,created) VALUES(?,?,?,?,?)",
       (case_id, user_id, radius, message, time.time()))


def alerts(case_id=None):
    if case_id:
        return q("SELECT * FROM alerts WHERE case_id=? ORDER BY id DESC", (case_id,))
    return q("SELECT * FROM alerts ORDER BY id DESC LIMIT 200")