from .common import make_agent, render


def build():
    return make_agent("case_writer", "case_writer", render("case_writer"),
                      description="Writes the internal handoff note and a customer reply DRAFT (never sent).")
