"""Unit tests for the known labels and the texts for GPS fix and precision (minigte._fourCC)."""

import pytest

from minigte import _fourCC as fourCC


@pytest.mark.parametrize("gpsp, text", [
    (0, "Ideal"),
    (100, "Ideal"),
    (101, "Excellent"),
    (500, "Good"),
    (999, "Moderate"),
    (2000, "Fair"),
    (2001, "Poor"),
    (99999, "Poor"),
])
def test_precision_text(gpsp, text):
    assert fourCC.precision_text(gpsp) == text


def test_is_known():
    assert fourCC.is_known('GPS5')
    assert not fourCC.is_known('ZZZZ')


def test_labels_have_four_characters():
    assert {len(label) for label in fourCC.KNOWN_LABELS} == {4}
