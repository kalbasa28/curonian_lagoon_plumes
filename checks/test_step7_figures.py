import pytest

import settings as S
from plumes import step7_figures as step7

NEEDED = ("plume_metrics.csv", "wind_scenes.csv", "wind_all_days.csv", "threshold_boxes.csv", "plume_outlines.geojson")


@pytest.mark.parametrize("figure", step7.ALL, ids=lambda f: f.__name__)
def test_figure_can_be_drawn(figure, monkeypatch, tmp_path):
    """Draws each figure into a temporary folder. Whether it looks right is for the eye."""
    if not all((S.DATA / name).exists() for name in NEEDED) or not S.MAPS.exists():
        pytest.skip("results are missing: run the earlier steps first")
    monkeypatch.setattr(S, "FIGURES", tmp_path)
    with step7.plt.rc_context(step7.STYLE):
        figure()
    made = list(tmp_path.glob("*.png"))
    assert len(made) == 1 and made[0].stat().st_size > 20_000
