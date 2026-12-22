from backend.app.investigation.proof_engine.counterfactual import CounterfactualAdapter


def test_quota_simulation(evidence, hypotheses):
    result = CounterfactualAdapter().verify(hypotheses[0], [evidence], {"requests_per_min": 10000, "quota_per_min": 2000})
    assert result.status == "PERFORMED"


def test_provider_outage_not_reproduced(evidence, hypotheses):
    outage = hypotheses[0].model_copy(update={"title": "Provider outage", "mechanism": "external provider outage"})
    result = CounterfactualAdapter().verify(outage, [evidence])
    assert result.status == "UNSUPPORTED"


def test_unsafe_rejected(evidence, hypotheses):
    unsafe = hypotheses[0].model_copy(update={"mechanism": "restart production write service"})
    result = CounterfactualAdapter().verify(unsafe, [evidence])
    assert result.status == "UNSAFE"
