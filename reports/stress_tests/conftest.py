"""Reuse the repository's synthetic fixtures (aapl_data, msft_profile, ...).

The stress-test tree lives outside ``tests/``, so pytest does not pick up
``tests/conftest.py`` automatically. Importing its fixtures here keeps the
stress suites on exactly the same synthetic data the main suite uses, instead
of inventing a parallel harness that could drift.
"""

pytest_plugins = ["tests.conftest"]
