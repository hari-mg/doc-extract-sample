"""The model interface: sample 1's (doc-qa SPEC section 8), with the same names and error types (SPEC section 8).

model.id                 "provider:model"
model.chat(system=, messages=, max_output_tokens=, temperature=None, json_schema=None)
    -> {"text": str, "usage": {"inputTokens", "outputTokens"} or None, "latencyMs": int}

A message is {"role": "user" or "assistant", "content": str}. One thing is added to sample 1's shape: a message may
carry "images", a list of PNG pictures of pages. A json_schema is asked for, never trusted: no adapter sends it, and the
caller checks the reply itself.
"""


def once_each(pairs):
    """For json's object_pairs_hook. Keeping either of two same keys would lose the other without a word."""
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("a key is given twice")
    return data


class ModelError(Exception):
    """usage is what a failed call may still be billed for, when the provider said; None when it is not known."""

    def __init__(self, message="", usage=None):
        super().__init__(message)
        self.usage = usage


class ModelGone(ModelError):
    """The model we named is not there to answer, or is not ours to use (a wrong key). Not retried."""


class QuotaExceeded(ModelError):
    """The allowance is used up. Not retried."""


class Timeout(ModelError):
    """No usable reply in time, or the service is in trouble. Worth one more try."""


class BadOutput(ModelError):
    """A reply that cannot be used. Worth one more try."""
