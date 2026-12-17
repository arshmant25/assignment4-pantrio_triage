"""The triage graph (SPEC 4.1) as an ADK 2.x graph `Workflow`.

START -> load_ticket -> injection_screen -> intake -> intake_done
      -> (classifier_a, classifier_b, classifier_c) -> votes_join -> aggregate_votes -> pre_gate
pre_gate --continue--> prep_rca -> rca -> rca_done --audit--> prep_audit -> auditor -> audit_done
rca_done --no_runbook--> decide
pre_gate --skip------> skip_rca -> decide
audit_done --revise--> prep_rca          (maker-checker, at most one revision)
audit_done --done----> decide
decide --DEFER--> human_review -> human_apply --ok--> prep_case
                                  human_apply --retry--> human_review
decide --AUTO---> prep_case
prep_case -> case_writer -> finalize
"""
from __future__ import annotations

from google.adk import Workflow
from google.adk.workflow import JoinNode

from . import human, nodes
from .agents import auditor, case_writer, classifiers, intake, rca


def build_workflow(name: str = "pantrio_triage") -> Workflow:
    intake_agent = intake.build()
    clf_a, clf_b, clf_c = classifiers.build()
    rca_agent = rca.build()
    auditor_agent = auditor.build()
    writer = case_writer.build()
    votes_join = JoinNode(name="votes_join")

    return Workflow(
        name=name,
        description="Trust-aware support ticket triage for Pantrio (fictional): knows when not to answer.",
        edges=[
            ("START", nodes.load_ticket, nodes.injection_screen, intake_agent, nodes.intake_done,
             (clf_a, clf_b, clf_c), votes_join, nodes.aggregate_votes, nodes.pre_gate),
            (nodes.pre_gate, {"continue": nodes.prep_rca, "skip": nodes.skip_rca}),
            (nodes.prep_rca, rca_agent, nodes.rca_done),
            (nodes.rca_done, {"audit": nodes.prep_audit, "no_runbook": nodes.decide}),
            (nodes.prep_audit, auditor_agent, nodes.audit_done),
            (nodes.audit_done, {"revise": nodes.prep_rca, "done": nodes.decide}),
            (nodes.skip_rca, nodes.decide),
            (nodes.decide, {"DEFER": human.human_review, "AUTO": nodes.prep_case}),
            (human.human_review, human.human_apply),
            (human.human_apply, {"ok": nodes.prep_case, "retry": human.human_review}),
            (nodes.prep_case, writer, nodes.finalize),
        ],
    )
