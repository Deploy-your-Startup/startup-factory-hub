"""Bind named record decision rules to Hub-owned validators."""


def for_graph(graph):
    name = graph.get("decision_rule")
    if name is None and not graph.get("purpose"):
        return None
    from windmill_factory import product_experiment

    if name is None and graph.get("purpose") == product_experiment.GRAPH["purpose"]:
        name = product_experiment.DECISION_RULE
    if name is None:
        return None
    validators = {product_experiment.DECISION_RULE: product_experiment.decision_feedback}
    if name not in validators:
        raise ValueError(f"Unbekannte Regel für menschliche Entscheidungen: {name}")
    return validators[name]
