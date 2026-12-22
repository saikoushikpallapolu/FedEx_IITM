from backend.app.investigation.proof_engine.dependency_graph import DependencyGraphManager


def test_confirmed_vs_assumed_paths():
    graph = DependencyGraphManager()
    graph.add_dependency("provider", "api", status="CONFIRMED", evidence_ids=["E1"])
    graph.add_dependency("api", "worker", status="ASSUMED")
    assert graph.confirmed_paths("provider", "api") == [["provider", "api"]]
    assert graph.confirmed_paths("provider", "worker") == []
    assert graph.upstream("api") == ["provider"]
    assert graph.downstream("provider") == ["api"]
