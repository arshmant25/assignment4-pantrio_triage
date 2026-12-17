from ..tools import extract_signals
from .common import make_agent, render


def build():
    return make_agent("intake", "intake", render("intake"), tools=[extract_signals],
                      description="Reads the ticket as untrusted data; extracts signals, flags noise, notes missing info.")
