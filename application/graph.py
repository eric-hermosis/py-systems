from graphlib import TopologicalSorter

DEPENDENCIES: dict[str, set[str]] = {
    "authentication": set(),
    "authorization": set(),
    "organizations": {"authorization"},
}


def build_order(graph: dict[str, set[str]]) -> tuple[str, ...]:
    unknown = {provider for providers in graph.values() for provider in providers} - graph.keys()
    if unknown:
        raise ValueError(f"Unknown services: {sorted(unknown)}")
    return tuple(TopologicalSorter(graph).static_order())
