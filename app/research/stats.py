"""Aggregate statistics across participants: descriptives, correlations,
group comparisons, clustering (k-means) and PCA projection."""
from __future__ import annotations

import math

import numpy as np


def _clean(rows: list[dict], keys: list[str]) -> tuple[np.ndarray, list[int]]:
    mat = np.array([[r.get(k) if r.get(k) is not None else np.nan for k in keys] for r in rows], dtype=float)
    return mat, list(range(len(rows)))


def descriptives(rows: list[dict], keys: list[str]) -> dict:
    out = {}
    for k in keys:
        v = np.array([r[k] for r in rows if r.get(k) is not None], dtype=float)
        if v.size == 0:
            out[k] = {"n": 0}
            continue
        q1, med, q3 = np.percentile(v, [25, 50, 75])
        out[k] = {
            "n": int(v.size), "mean": round(float(v.mean()), 3), "median": round(float(med), 3),
            "sd": round(float(v.std(ddof=1)), 3) if v.size > 1 else 0.0,
            "min": round(float(v.min()), 3), "max": round(float(v.max()), 3),
            "q1": round(float(q1), 3), "q3": round(float(q3), 3),
        }
    return out


def _rank(a: np.ndarray) -> np.ndarray:
    order = a.argsort()
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.arange(len(a), dtype=float)
    # average ties
    vals, inv, counts = np.unique(a, return_inverse=True, return_counts=True)
    sums = np.bincount(inv, weights=ranks)
    return (sums / counts)[inv]


def _p_value_r(r: float, n: int) -> float | None:
    if n < 4 or abs(r) >= 1:
        return None
    t = r * math.sqrt((n - 2) / (1 - r * r))
    # two-sided p from Student t via regularised incomplete beta (continued fraction)
    df = n - 2
    x = df / (df + t * t)
    return round(_betai(df / 2, 0.5, x), 4)


def _betai(a, b, x):
    if x <= 0 or x >= 1:
        return 0.0 if x <= 0 else 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    if x < (a + 1) / (a + b + 2):
        return math.exp(lbeta) * _betacf(a, b, x) / a
    return 1 - math.exp(lbeta) * _betacf(b, a, 1 - x) / b


def _betacf(a, b, x, it=200, eps=3e-12):
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > 1e-30 else 1e-30)
    h = d
    for m in range(1, it + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > 1e-30 else 1e-30)
        c = 1 + aa / c if abs(1 + aa / c) > 1e-30 else 1e-30
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > 1e-30 else 1e-30)
        c = 1 + aa / c if abs(1 + aa / c) > 1e-30 else 1e-30
        de = d * c
        h *= de
        if abs(de - 1) < eps:
            break
    return h


def correlate(x: list, y: list, method: str = "pearson") -> dict:
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    n = len(pairs)
    if n < 3:
        return {"r": None, "n": n, "p": None}
    a = np.array([p[0] for p in pairs], dtype=float)
    b = np.array([p[1] for p in pairs], dtype=float)
    if method == "spearman":
        a, b = _rank(a), _rank(b)
    if a.std() == 0 or b.std() == 0:
        return {"r": None, "n": n, "p": None}
    r = float(np.corrcoef(a, b)[0, 1])
    return {"r": round(r, 3), "n": n, "p": _p_value_r(r, n)}


def correlation_matrix(rows: list[dict], keys: list[str], method: str = "pearson") -> dict:
    cols = {k: [r.get(k) for r in rows] for k in keys}
    matrix = [[correlate(cols[a], cols[b], method)["r"] if a != b else 1.0 for b in keys] for a in keys]
    return {"keys": keys, "method": method, "matrix": matrix, "n": len(rows)}


def group_comparison(rows: list[dict], group_key: str, keys: list[str]) -> dict:
    groups: dict[str, list[dict]] = {}
    for r in rows:
        g = r.get(group_key) or "unspecified"
        groups.setdefault(str(g), []).append(r)
    out = {"group_by": group_key, "groups": {g: len(v) for g, v in groups.items()}, "features": {}}
    for k in keys:
        per = {g: np.array([r[k] for r in v if r.get(k) is not None], dtype=float) for g, v in groups.items()}
        per = {g: a for g, a in per.items() if a.size}
        entry = {g: {"n": int(a.size), "mean": round(float(a.mean()), 3),
                     "sd": round(float(a.std(ddof=1)), 3) if a.size > 1 else 0.0} for g, a in per.items()}
        # one-way ANOVA F statistic (effect size eta^2)
        if len(per) >= 2 and sum(a.size for a in per.values()) > len(per):
            allv = np.concatenate(list(per.values()))
            grand = allv.mean()
            ssb = sum(a.size * (a.mean() - grand) ** 2 for a in per.values())
            ssw = sum(((a - a.mean()) ** 2).sum() for a in per.values())
            dfb, dfw = len(per) - 1, allv.size - len(per)
            f = (ssb / dfb) / (ssw / dfw) if ssw > 0 and dfw > 0 else None
            entry["_anova"] = {"F": round(float(f), 3) if f is not None else None,
                               "eta_squared": round(float(ssb / (ssb + ssw)), 3) if (ssb + ssw) > 0 else None,
                               "df": [dfb, dfw]}
        out["features"][k] = entry
    return out


def _zscore(mat: np.ndarray) -> np.ndarray:
    col_mean = np.nanmean(mat, axis=0)
    inds = np.where(np.isnan(mat))
    mat = mat.copy()
    mat[inds] = np.take(col_mean, inds[1])  # mean-impute
    sd = mat.std(axis=0)
    sd[sd == 0] = 1
    return (mat - mat.mean(axis=0)) / sd


def pca_2d(z: np.ndarray) -> tuple[np.ndarray, list[float]]:
    if z.shape[0] < 2:
        return np.zeros((z.shape[0], 2)), [0.0, 0.0]
    u, s, vt = np.linalg.svd(z - z.mean(axis=0), full_matrices=False)
    comps = (u[:, :2] * s[:2]) if s.size >= 2 else np.column_stack([u[:, 0] * s[0], np.zeros(z.shape[0])])
    var = (s ** 2) / max(1e-12, (s ** 2).sum())
    return comps, [round(float(v), 3) for v in var[:2]]


def kmeans(z: np.ndarray, k: int, iters: int = 100, seed: int = 7) -> tuple[np.ndarray, np.ndarray, float]:
    rng = np.random.default_rng(seed)
    n = z.shape[0]
    k = max(1, min(k, n))
    # k-means++ initialisation
    centers = [z[rng.integers(n)]]
    for _ in range(1, k):
        d2 = np.min([((z - c) ** 2).sum(axis=1) for c in centers], axis=0)
        probs = d2 / d2.sum() if d2.sum() > 0 else np.full(n, 1 / n)
        centers.append(z[rng.choice(n, p=probs)])
    centers = np.array(centers)
    labels = np.zeros(n, dtype=int)
    for _ in range(iters):
        dist = ((z[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        new = dist.argmin(axis=1)
        if np.array_equal(new, labels) and _ > 0:
            break
        labels = new
        for j in range(k):
            if (labels == j).any():
                centers[j] = z[labels == j].mean(axis=0)
    inertia = float(((z - centers[labels]) ** 2).sum())
    return labels, centers, inertia


def silhouette(z: np.ndarray, labels: np.ndarray) -> float | None:
    n = len(labels)
    if len(set(labels.tolist())) < 2 or n < 3:
        return None
    d = np.sqrt(((z[:, None, :] - z[None, :, :]) ** 2).sum(axis=2))
    s = []
    for i in range(n):
        same = labels == labels[i]
        a = d[i, same].sum() / max(1, same.sum() - 1)
        b = min(d[i, labels == c].mean() for c in set(labels.tolist()) if c != labels[i])
        s.append((b - a) / max(a, b) if max(a, b) > 0 else 0)
    return round(float(np.mean(s)), 3)


def cluster(rows: list[dict], keys: list[str], k: int = 3) -> dict:
    if len(rows) < 3:
        return {"error": "At least 3 analysed sessions are needed for clustering", "n": len(rows)}
    mat, _ = _clean(rows, keys)
    keep = [i for i in range(mat.shape[1]) if not np.all(np.isnan(mat[:, i]))]
    keys = [keys[i] for i in keep]
    mat = mat[:, keep]
    z = _zscore(mat)
    labels, centers, inertia = kmeans(z, k)
    coords, var = pca_2d(z)
    profiles = []
    for j in range(centers.shape[0]):
        c = centers[j]
        top = sorted(zip(keys, c), key=lambda kv: -abs(kv[1]))[:5]
        profiles.append({"cluster": j, "size": int((labels == j).sum()),
                         "distinctive_features": [{"feature": f, "z": round(float(v), 2)} for f, v in top]})
    return {
        "k": int(centers.shape[0]), "features": keys, "inertia": round(inertia, 3),
        "silhouette": silhouette(z, labels), "explained_variance_2d": var,
        "points": [{"id": rows[i].get("participant_code"), "session": rows[i].get("session_uid"),
                    "cluster": int(labels[i]), "x": round(float(coords[i, 0]), 3), "y": round(float(coords[i, 1]), 3)}
                   for i in range(len(rows))],
        "cluster_profiles": profiles,
        "note": "Exploratory: clusters describe similarity between sessions on the selected features, not types of people.",
    }
