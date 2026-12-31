"""Where things are."""
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ASSETS = Path(__file__).resolve().parent.parent / "assets"
EARTH_MILES = 3958.8


@dataclass(frozen=True)
class Place:
    code: str     # airport code, or the full name of a city
    city: str
    country: str  # two-letter code
    lat: float
    lon: float

    @property
    def vec(self):
        la, lo = math.radians(self.lat), math.radians(self.lon)
        return np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])


def miles(a, b):
    """Shortest distance over the globe."""
    c = float(np.linalg.norm(np.cross(a.vec, b.vec)))
    return EARTH_MILES * math.atan2(c, float(a.vec @ b.vec))
