from collections import deque


class DAGValidationError(ValueError):
    pass


def validate_dag(tasks: list[dict]) -> list[str]:
    """
    Validates a pipeline DAG and returns task keys in topological order.
    Each task dict must have: {"key": str, "depends_on": list[str]}
    """
    if not tasks:
        raise DAGValidationError("Pipeline must contain at least one task.")

    keys = [t["key"] for t in tasks]
    if len(keys) != len(set(keys)):
        raise DAGValidationError("Duplicate task keys found in pipeline.")

    key_set = set(keys)
    in_degree: dict[str, int] = {k: 0 for k in keys}
    dependents: dict[str, list[str]] = {k: [] for k in keys}

    for task in tasks:
        key = task["key"]
        for dep in task.get("depends_on", []):
            if dep not in key_set:
                raise DAGValidationError(
                    f"Task '{key}' depends on unknown task '{dep}'."
                )
            if dep == key:
                raise DAGValidationError(f"Task '{key}' cannot depend on itself.")
            dependents[dep].append(key)
            in_degree[key] += 1

    # Kahn's algorithm: start with all root tasks (no dependencies)
    queue = deque([k for k, deg in in_degree.items() if deg == 0])
    topo_order: list[str] = []

    while queue:
        current = queue.popleft()
        topo_order.append(current)
        for child in dependents[current]:
            in_degree[child] -= 1
            if in_degree[child] == 0:
                queue.append(child)

    if len(topo_order) != len(keys):
        raise DAGValidationError("Cycle detected in pipeline DAG.")

    return topo_order