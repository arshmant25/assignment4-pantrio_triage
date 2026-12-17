from ..tools import get_account_record, get_runbook, verify_quote
from .common import make_agent, render


def build():
    return make_agent("auditor", "auditor", render("auditor"), tools=[get_runbook, verify_quote, get_account_record],
                      description="Checks that the RCA result is grounded (maker-checker). Never proposes its own cause.")
