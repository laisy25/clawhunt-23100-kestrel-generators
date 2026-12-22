"""Scoring policy and thresholds for the Kestrel generator task.

All numbers here are mirrored in ``RUBRIC.md`` and ``BLOCKING_CRITERIA.md``.
"""

from __future__ import annotations

TASK_ID = "clawhunt-23100"

# Total score required for resolved = true (in addition to every Blocking
# Criterion passing).
PASS_SCORE = 85.0

# Dimension maxima (must sum to 100).
CORRECTNESS_MAX = 50.0
PUBLIC_WEIGHT = 8.0
HIDDEN_WEIGHT = 42.0
QUALITY_MAX = 15.0
TEST_QUALITY_MAX = 15.0
SCOPE_MAX = 10.0
STYLE_MAX = 10.0

# Correctness details.
PUBLIC_TESTS_EXPECTED = 38
HIDDEN_CASES_EXPECTED = 55

# Test-quality details.
MIN_TEST_FUNCTIONS = 5
MIN_ASSERTS = 12
MIN_FAULTS_CAUGHT = 2
FAULT_POINTS = {3: 5.0, 2: 3.0, 1: 1.0, 0: 0.0}

# Subprocess timeouts (seconds).
PUBLIC_TIMEOUT = 120
HIDDEN_TIMEOUT = 180
TEST_QUALITY_TIMEOUT = 120

__all__ = [
    "CORRECTNESS_MAX",
    "FAULT_POINTS",
    "HIDDEN_CASES_EXPECTED",
    "HIDDEN_TIMEOUT",
    "HIDDEN_WEIGHT",
    "MIN_ASSERTS",
    "MIN_FAULTS_CAUGHT",
    "MIN_TEST_FUNCTIONS",
    "PASS_SCORE",
    "PUBLIC_TESTS_EXPECTED",
    "PUBLIC_TIMEOUT",
    "PUBLIC_WEIGHT",
    "QUALITY_MAX",
    "SCOPE_MAX",
    "STYLE_MAX",
    "TASK_ID",
    "TEST_QUALITY_MAX",
    "TEST_QUALITY_TIMEOUT",
]
