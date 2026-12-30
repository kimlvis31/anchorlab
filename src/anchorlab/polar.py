"""Direct circle samples for polar plots, independent of map display settings."""

from __future__ import annotations

import numbers
import numpy as np
from . import engine, model


def polar_profile(project, radius_m):
    """Evaluate both layouts at 0.1 degree intervals around the origin."""
    if isinstance(radius_m, (bool, np.bool_)) or not isinstance(radius_m, numbers.Real):
        raise ValueError("radius must be a finite number in [0.001, 100] m")
    radius = float(radius_m)
    if not np.isfinite(radius) or not 0.001 <= radius <= 100:
        raise ValueError("radius must be a finite number in [0.001, 100] m")
    degrees = np.arange(3600, dtype=float) / 10
    radians = np.deg2rad(degrees)
    xy = radius * np.column_stack((np.cos(radians), np.sin(radians)))
    xy[[0, 900, 1800, 2700]] = [(radius, 0), (0, radius), (-radius, 0), (0, -radius)]
    layouts, errors = [], []
    for index in range(2):
        try:
            anchors, kw = model.parameters(project, index)
            data = engine.predict(anchors, xy, **kw)
            # Trigonometric roundoff must not disguise a sample located at an
            # anchor, including noncardinal angles and independently entered XY.
            scale = np.maximum(radius, np.max(np.abs(anchors), axis=1))
            tolerance = 16 * np.finfo(float).eps * scale
            delta = xy[:, None, :] - anchors[None, :, :2]
            ranges = np.hypot(
                np.hypot(delta[..., 0], delta[..., 1]), float(kw["tag_z"]) - anchors[None, :, 2]
            )
            coincident = np.any(ranges <= tolerance, axis=1)
            result = {key: data[key].copy() for key in ("rmse", "gdop", "valid", "reason")}
            result["valid"][coincident] = False
            result["reason"][coincident] = "coincident_anchor"
            result["rmse"][coincident] = np.nan
            result["gdop"][coincident] = np.nan
        except (ValueError, TypeError, KeyError, IndexError, OverflowError) as exc:
            message = str(exc) or type(exc).__name__
            result = dict(
                rmse=np.full(3600, np.nan),
                gdop=np.full(3600, np.nan),
                valid=np.zeros(3600, dtype=bool),
                reason=np.full(3600, message, dtype=f"<U{max(1, len(message))}"),
            )
            errors.append(message)
        else:
            errors.append("")
        layouts.append(result)
    return dict(radius_m=radius, degrees=degrees, xy=xy, layouts=layouts, errors=errors)


def angular_stats(values):
    """JSON-ready finite sample statistics; angle ties use the lowest sample."""
    values = np.asarray(values, dtype=float)
    if values.ndim != 1:
        raise ValueError("values must be a one-dimensional angular profile")
    valid = np.isfinite(values)
    out = dict(
        valid=int(valid.sum()), min=None, max=None, mean=None, p95=None, min_deg=None, max_deg=None
    )
    if valid.any():
        finite = values[valid]
        lo, hi = float(finite.min()), float(finite.max())

        # Symmetry-equivalent extrema can differ by a few floating point ULPs.
        def first_angle(value):
            tied = valid & np.isclose(values, value, rtol=1e-10, atol=0)
            return float(np.flatnonzero(tied)[0] / 10)

        out.update(
            min=lo,
            max=hi,
            mean=float(finite.mean()),
            p95=float(np.percentile(finite, 95)),
            min_deg=first_angle(lo),
            max_deg=first_angle(hi),
        )
    return out
