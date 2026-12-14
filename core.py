import os, json, math
import numpy as np, cv2
from insightface.app import FaceAnalysis

HERE = os.path.dirname(os.path.abspath(__file__))

def _load(name, default):
    try:
        with open(os.path.join(HERE, name)) as f:
            return json.load(f)
    except Exception:
        return default

THRESHOLD = _load("threshold.json", {"threshold": 0.35})["threshold"]
QTH = _load("quality_thresholds.json",
            {"blur": 30, "bright_min": 50, "bright_max": 210, "face_w": 60})

_fa = None
def model():
    global _fa
    if _fa is None:
        _fa = FaceAnalysis(name="buffalo_s", providers=["CPUExecutionProvider"])
        _fa.prepare(ctx_id=-1, det_size=(480, 480))
    return _fa

def get_face(img):
    if img is None:
        return None
    faces = model().get(img)
    if not faces:
        return None
    return max(faces, key=lambda f: (f.bbox[2]-f.bbox[0]) * (f.bbox[3]-f.bbox[1]))

def embed_img(img):
    f = get_face(img)
    return None if f is None else f.normed_embedding.astype(np.float32)

def quality(img, th=None):
    th = th or QTH
    f = get_face(img)
    if f is None:
        return {"ok": False, "reason": "no face detected"}
    x1, y1, x2, y2 = [int(max(0, v)) for v in f.bbox]
    crop = img[y1:y2, x1:x2]
    if crop.size == 0:
        return {"ok": False, "reason": "no face detected"}
    g = cv2.cvtColor(cv2.resize(crop, (160, 160)), cv2.COLOR_BGR2GRAY)
    blur = float(cv2.Laplacian(g, cv2.CV_64F).var())
    bright = float(g.mean())
    face_w = x2 - x1
    reasons = []
    if blur < th["blur"]: reasons.append("too blurry")
    if bright < th["bright_min"]: reasons.append("too dark")
    if bright > th["bright_max"]: reasons.append("too bright")
    if face_w < th["face_w"]: reasons.append("face too small")
    return {"ok": not reasons, "reason": ", ".join(reasons),
            "blur": blur, "brightness": bright, "face_w": face_w}

def rank(query_emb, items):
    """items = [(id, emb_bytes)] -> [(id, score)] sorted best first."""
    if not items:
        return []
    E = np.stack([np.frombuffer(b, dtype=np.float32) for _, b in items])
    s = E @ query_emb
    order = np.argsort(-s)
    return [(items[i][0], float(s[i])) for i in order]

def haversine(lat1, lon1, lat2, lon2):
    R = 6371; p = math.pi / 180
    a = (math.sin((lat2-lat1)*p/2)**2 +
         math.cos(lat1*p)*math.cos(lat2*p)*math.sin((lon2-lon1)*p/2)**2)
    return 2 * R * math.asin(math.sqrt(a))

def radius_for(hours):
    return 2 if hours < 1 else 5 if hours < 3 else 10