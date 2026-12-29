"""The date rule of the published run. One rule in doc_extract/dates.py was changed after that run, so today's code
counts its saved readings a little differently (493 of 495 values right, not 492). Its figures are counted with the
rule of their day: report.py and figures.py ask here. The product never does.
"""
from contextlib import contextmanager

from doc_extract import dates

RUN = "abfd310d967550d79f932d6a8fee0555dddc0cfcdcea946bc22ec0e35a4ca435"  # "made_with" of the published readings


def of_the_run(clues, pointed, client_order):
    """dates.winning as it was: a date that only fits the other order did not stop one winning."""
    if not clues:
        return client_order
    return next(iter(clues)) if len(clues) == 1 else None


@contextmanager
def as_run(codes):
    """Counts with the rule of the published run if that is where all the readings come from, else with today's."""
    today = dates.winning
    if set(codes) == {RUN}:
        dates.winning = of_the_run
    try:
        yield
    finally:
        dates.winning = today
