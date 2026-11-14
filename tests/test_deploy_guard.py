"""The deployment source config should not bypass the repository test gate."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_render_blueprint_waits_for_ci_checks():
    config = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "autoDeployTrigger: checksPass" in config


def test_github_actions_builds_the_exact_production_dockerfile():
    workflow = (ROOT / ".github/workflows/verify.yml").read_text(encoding="utf-8")
    assert "docker build" in workflow
    assert "packproof-ci:" in workflow
    assert "pull_request:" in workflow
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "python -m compileall" in dockerfile
    assert "python -m pytest -q tests" in dockerfile
