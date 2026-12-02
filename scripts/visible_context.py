"""Mac prompt copy uses the same delivery wording as the Codex hook."""

from pitch import context


def render(text, cues):
    return context(cues, text, recordings=1)
