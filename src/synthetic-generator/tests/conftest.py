"""Generator fixtures: mock mode, the repo's configs, and one generated `ci` dataset."""

import os
import re
import shutil

import pytest

from reminisce_common.testing import env_example, repo_root

CONFIGS = repo_root() / "configs" / "synthetic"


def pytest_configure(config):
    """Mock models and the default embedding model, whatever the shell says."""
    os.environ["MOCK_MODELS"] = "true"
    os.environ["OPENAI_API_KEY"] = ""
    os.environ.setdefault("EMBEDDING_MODEL", env_example()["EMBEDDING_MODEL"])


def fake_embed(texts: list[str]) -> list[list[float]]:
    """A tiny bag-of-words embedder: identical texts score 1.0, unrelated ones near 0."""
    vectors = []
    for text in texts:
        vec = [0.0] * 64
        for word in re.findall(r"[a-z]+", text.lower()):
            vec[sum(map(ord, word)) % 64] += 1.0
        norm = sum(x * x for x in vec) ** 0.5 or 1.0
        vectors.append([x / norm for x in vec])
    return vectors


@pytest.fixture
def ci_config():
    from generator.config import load_config

    return load_config(CONFIGS / "ci.yaml")


@pytest.fixture(scope="session")
def ci_dataset(tmp_path_factory):
    """Run the whole generator once on ci.yaml (mock mode); returns (out, truth_out)."""
    from generator.__main__ import main

    base = tmp_path_factory.mktemp("ci")
    out, truth = base / "data" / "synthetic" / "generated" / "ci", base / "truth" / "ci"
    args = [
        "run",
        "--config",
        str(CONFIGS / "ci.yaml"),
        "--out",
        str(out),
        "--truth-out",
        str(truth),
    ]
    assert main(args) == 0
    return out, truth


@pytest.fixture
def dataset_copy(ci_dataset, tmp_path):
    """A writable copy of the ci dataset for tests that break things."""
    out, truth = ci_dataset
    shutil.copytree(out, tmp_path / "out")
    shutil.copytree(truth, tmp_path / "truth")
    return tmp_path / "out", tmp_path / "truth"
