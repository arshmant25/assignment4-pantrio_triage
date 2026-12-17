from ..tools import get_account_record, get_runbook, search_runbooks
from .common import make_agent, render


def build():
    return make_agent("rca", "rca", render("rca"), tools=[search_runbooks, get_runbook, get_account_record],
                      description="Finds the runbook and root cause grounded in runbook + account record.")
