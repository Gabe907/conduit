import pytest
from shared.dag import DAGValidationError, validate_dag


def test_valid_linear_and_branching_dag():
    tasks = [
        {"key": "extract", "job_type": "fetch", "depends_on": []},
        {"key": "sim_a", "job_type": "compute", "depends_on": ["extract"]},
        {"key": "sim_b", "job_type": "compute", "depends_on": ["extract"]},
        {"key": "merge", "job_type": "aggregate", "depends_on": ["sim_a", "sim_b"]},
    ]
    validate_dag(tasks)


def test_cycle_raises_error():
    tasks = [
        {"key": "a", "job_type": "compute", "depends_on": ["b"]},
        {"key": "b", "job_type": "compute", "depends_on": ["a"]},
    ]
    with pytest.raises(DAGValidationError):
        validate_dag(tasks)


def test_self_dependency_raises_error():
    tasks = [
        {"key": "a", "job_type": "compute", "depends_on": ["a"]},
    ]
    with pytest.raises(DAGValidationError):
        validate_dag(tasks)


def test_missing_dependency_raises_error():
    tasks = [
        {"key": "a", "job_type": "compute", "depends_on": ["nonexistent"]},
    ]
    with pytest.raises(DAGValidationError):
        validate_dag(tasks)


def test_duplicate_keys_raise_error():
    tasks = [
        {"key": "a", "job_type": "compute", "depends_on": []},
        {"key": "a", "job_type": "compute", "depends_on": []},
    ]
    with pytest.raises(DAGValidationError):
        validate_dag(tasks)