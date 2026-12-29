"""Operating-envelope and agreement checks independent of ground truth."""

import numpy as np

REASONS = ("accepted", "failure", "outside", "disagreement")
KOREAN = ("채택", "계산 실패", "범위 이탈", "해 불일치")


def screen(xy, status, radius, separation):
    """Return one decision per pair. First axis enumerates the two starts."""
    a = np.asarray(xy)
    st = np.asarray(status)
    if a.shape != (*st.shape, 2) or st.shape[0] != 2 or radius <= 0 or separation <= 0:
        raise ValueError("두 초기점의 해와 양의 범위, 분리 기준이 필요합니다.")
    complete = ((st == "ok") & np.isfinite(a).all(-1)).all(0)
    inside = (np.abs(a) <= radius).all(axis=(0, -1))
    with np.errstate(invalid="ignore", over="ignore"):
        delta = a[0] - a[1]
        gap = np.hypot(delta[..., 0], delta[..., 1])
    return np.select([~complete, ~inside, gap > separation], [1, 2, 3], default=0).astype(np.uint8)


def trial_quality(result, radius):
    """Leave v0.2 metrics and raw arrays unchanged, including distant numeric solutions."""
    r = result["raw"]
    cfg = result["config"]
    decisions = screen(r["xy"].swapaxes(0, 1), r["status"].swapaxes(0, 1), radius, cfg["separation_m"])
    valid = (decisions == 0)[:, None]
    xx, yy = np.meshgrid(result["axis"], result["axis"])
    truth = np.stack((xx, yy), axis=-1)[None, None, :, :, None, :]
    err = r["xy"] - truth
    d = np.hypot(err[..., 0], err[..., 1])
    count = valid.sum(-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        rmse = np.sqrt(np.where(valid, d * d, 0.0).sum(-1) / count)
    metrics = dict(
        retained=np.broadcast_to(count, d.shape[:-1]) * 100.0 / d.shape[-1],
        screened_rmse=rmse,
        screened_success=(valid & (d <= cfg.get("threshold_m", 0))).mean(-1) * 100.0,
    )
    for i, name in enumerate(REASONS[1:], start=1):
        metrics["pair_" + name] = np.broadcast_to((decisions == i).mean(-1)[:, None] * 100, d.shape[:-1])
    return decisions, {k: np.where(result["mask"][None, None], v, np.nan) for k, v in metrics.items()}
