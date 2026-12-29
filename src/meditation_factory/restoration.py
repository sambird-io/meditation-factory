"""Short, explicitly approved point repairs on an isolated take.

Use a wider gain curve for phrasing. There is intentionally no detector-to-gain
connection. A final stop and a mouth click can look nearly identical.
"""

from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from scipy import signal


class Spot(BaseModel):
    """Clip time at the centre of the sound, before adding any arrival handle."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    at_s: float = Field(gt=0)
    width_ms: float = Field(ge=1, le=80)
    taper_ms: float = Field(default=6, ge=2, le=45)
    depth_db: float = Field(gt=0, le=24)
    part: Literal["whole", "upper"] = "whole"
    reason: str = Field(min_length=3)


def soften(x, spots: list[Spot], rate=48000):
    """Attenuate checked events, with linked tapers. Preserve all other samples."""
    if (
        rate != 48000
        or x.ndim != 1
        or len(x) < 4800
        or x.dtype.kind != "f"
        or not np.isfinite(x).all()
        or np.max(abs(x)) >= 0.9999
    ):
        raise ValueError("Use a finite, unclipped mono take at 48 kHz")
    y = x.copy()
    upper = None
    last = 0
    records = []
    for point in spots:
        centre = round(rate * point.at_s)
        n = round(point.width_ms * rate / 1000)
        fade = round(point.taper_ms * rate / 1000)
        a = centre - n // 2 - fade
        b = a + n + 2 * fade
        if a < last or b > len(x) or not point.reason.strip():
            raise ValueError("Use ordered, separate repairs with full handles and a reason")
        last = b
        ramp = np.sin(np.linspace(0, np.pi / 2, fade)) ** 2
        env = np.r_[ramp, np.ones(n), ramp[::-1]]
        gain = 10 ** (-point.depth_db * env / 20)
        if point.part == "upper":
            if upper is None:
                sos = signal.butter(2, 2700, fs=rate, btype="highpass", output="sos")
                upper = signal.sosfiltfilt(sos, x)
            y[a:b] += upper[a:b] * (gain - 1)
        else:
            y[a:b] *= gain
        # Do not leak a filter tail into digital silence, including single holds.
        quiet = x[a:b] == 0
        y[a:b][quiet & (np.r_[True, quiet[:-1]] | np.r_[quiet[1:], True])] = 0
        if not np.isfinite(y[a:b]).all() or np.max(abs(y[a:b])) >= 0.9999:
            raise ValueError("Overload in point repair")
        records.append(
            {
                "from_frame": a,
                "until_frame": b,
                "before_peak": float(np.max(abs(x[a:b]))),
                "after_peak": float(np.max(abs(y[a:b]))),
                **point.model_dump(mode="json"),
            }
        )
    return y, records
