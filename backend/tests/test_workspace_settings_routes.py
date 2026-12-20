from deeptutor.api.router_loader import RouterLoader
from deeptutor.api.routers.multi_user import router
from fastapi import FastAPI

from leornian.entrypoints.workspace_api import UNAVAILABLE_WORKSPACE_ROUTES


def test_workspace_excludes_guardian_operations_only():
    loader = RouterLoader(FastAPI())
    reference = "deeptutor.api.routers.multi_user:router"
    loader.include(reference, prefix="/api/multi-user", exclude_paths=UNAVAILABLE_WORKSPACE_ROUTES)
    installed = {route.path for route in loader.records[reference].routes}
    original = {route.path for route in router.routes}
    removed = {path for path in original if "guardian" in path or path.startswith("/learners/")}
    assert "/guardians" in removed
    assert installed and installed == original - removed
