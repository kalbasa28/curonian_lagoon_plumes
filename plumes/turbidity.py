"""From red reflectance to turbidity (FNU): the two published formulas.

nechad     used for every map in this project (Nechad et al. 2016 coefficients, Sentinel-2 band 4)
dogliotti  only used in the method comparison (Dogliotti et al. 2015: red band in clear water, near-infrared in turbid)
"""
import numpy as np

from settings import NECHAD_A, NECHAD_C

DOGLIOTTI_RED, DOGLIOTTI_NIR = (228.1, 0.1641), (3078.9, 0.2112)  # (A, C) of each band
DOGLIOTTI_BLEND = (0.05, 0.07)  # red reflectance where it changes from the red to the near-infrared formula


def formula(rho, a, c):
    """Shared shape of both methods: T = A * rho / (1 - rho / C)."""
    return a * rho / (1 - rho / c)


def nechad(rho):
    """Turbidity for map making. Reflectance is capped just below C, where the formula blows up."""
    return formula(np.clip(rho, 0, NECHAD_C * 0.95), NECHAD_A, NECHAD_C)


def nechad_strict(rho):
    """As ACOLITE does it (used in the method comparison): no value at all above half of C."""
    rho = np.asarray(rho, dtype=float)
    return np.where(rho >= 0.5 * NECHAD_C, np.nan, formula(rho, NECHAD_A, NECHAD_C))


def dogliotti(red, nir):
    red, nir = np.asarray(red, float), np.asarray(nir, float)
    low, high = DOGLIOTTI_BLEND
    share_nir = np.clip((red - low) / (high - low), 0, 1)
    return (1 - share_nir) * formula(red, *DOGLIOTTI_RED) + share_nir * formula(nir, *DOGLIOTTI_NIR)
