"""Compares a result table in data/ with the known-good one in reference/."""
import numpy as np
import pandas as pd
import pytest

import settings as S


def read(file):
    return pd.read_csv(file, dtype={"date": str})


def same_table(result, reference, key, tolerance=0.002, loose=None):
    """Same rows, and every number within the tolerance. `loose` = {column: its own tolerance}."""
    if not result.exists():
        pytest.skip(f"{result.name} has not been made yet: run the module first")
    new, good = read(result), read(S.REFERENCE / reference)
    both = good.merge(new, on=key, how="outer", suffixes=("_good", "_new"), indicator=True)
    assert (both._merge == "both").all(), f"rows differ: {both[both._merge != 'both'][key].to_dict('records')[:5]}"
    wrong = {}
    for column in good.columns.difference(key):
        a, b = both[f"{column}_good"], both[f"{column}_new"]
        if a.dtype.kind in "fiu" and b.dtype.kind in "fiu":
            allowed = (loose or {}).get(column, tolerance)
            differs = ~np.isclose(a, b, rtol=0, atol=allowed + 1e-9, equal_nan=True)
        else:
            differs = a.astype(object).fillna("").astype(str) != b.astype(object).fillna("").astype(str)
        if differs.any():
            row = both[differs].iloc[0]
            wrong[column] = f"{differs.sum()} rows, e.g. {dict(row[key])}: {row[column + '_good']} -> {row[column + '_new']}"
    assert not wrong, "\n".join(f"{c}: {text}" for c, text in wrong.items())


def map_summary(folder):
    """One line per turbidity map: enough to notice if a single pixel changes."""
    from plumes import geography as geo
    import rasterio
    rows = []
    for date in geo.map_dates(folder):
        with rasterio.open(folder / f"T_{date}.tif") as src:
            values = src.read(1)
        rows.append(dict(date=date, pixels=int((values > 0).sum()), total=int(values.sum(dtype=np.int64)),
                         median=float(np.median(values[values > 0])) if values.any() else np.nan))
    return pd.DataFrame(rows)
