"""recall-service endpoints with a locally saved model."""

import pytest
from conftest import app_client, saved_model


def test_root_lists_entry_points(client):
    body = client.get("/").json()
    assert body == {
        "service": "recall-service",
        "docs": "/docs",
        "health": "/health",
        "model": "/model",
    }


def test_health_and_model(client):
    assert client.get("/health").json()["model_version"] == "logistic-test"
    info = client.get("/model").json()
    assert info["family"] == "logistic" and info["data_version"] == "sim-test"
    assert info["registry"] == {"source": "uri", "alias": "production", "version": None}
    assert "connectivity" in info["features"] and "delta_days" in info["required_inputs"]
    assert info["metrics"]["test/auc"] == 0.7


def test_predict_single_and_batch(client, one_row):
    single = client.post("/predict", json={"features": one_row}).json()
    assert 0 < single["p"] < 1 and single["half_life_days"] is None
    assert single["model_version"] == "logistic-test"
    batch = client.post("/predict", json={"instances": [one_row, one_row]}).json()
    assert len(batch["predictions"]) == 2
    assert batch["predictions"][0]["p"] == pytest.approx(single["p"])


def test_more_recall_history_raises_p(client, one_row):
    low = client.post("/predict", json={"features": {**one_row, "sqrt_unaided": 0.0}}).json()
    high = client.post("/predict", json={"features": {**one_row, "sqrt_unaided": 1.0}}).json()
    assert high["p"] > low["p"]


@pytest.mark.parametrize(
    "body",
    [
        {},  # neither
        {"features": {"bias": 1.0}, "instances": [{"bias": 1.0}]},  # both
        {"features": {"bias": 1.0}},  # missing features
        {"features": {"delta_days": "soon"}},  # not a number
        {"instances": []},  # empty batch
    ],
)
def test_bad_requests_are_422(client, body):
    assert client.post("/predict", json=body).status_code == 422


def test_extra_keys_are_ignored(client, one_row):
    plain = client.post("/predict", json={"features": one_row}).json()
    extra = client.post("/predict", json={"features": {**one_row, "unused": 5.0}}).json()
    assert extra["p"] == plain["p"]


def test_log_delta_comes_from_delta_days(client, one_row):
    plain = client.post("/predict", json={"features": one_row}).json()
    sent = client.post("/predict", json={"features": {**one_row, "log_delta_days": 99.0}}).json()
    assert sent["p"] == plain["p"]


def test_too_many_keys_is_422(client, one_row):
    padded = {**one_row, **{f"x{i}": 0.0 for i in range(64)}}
    assert client.post("/predict", json={"features": padded}).status_code == 422


def test_negative_delay_is_422(client, one_row):
    r = client.post("/predict", json={"features": {**one_row, "delta_days": -1}})
    assert r.status_code == 422 and "delta_days" in r.json()["detail"]


def test_hlr_returns_half_life(tmp_path, monkeypatch, one_row):
    with app_client(monkeypatch, saved_model(tmp_path, "hlr")) as c:
        body = c.post("/predict", json={"features": one_row}).json()
    assert body["half_life_days"] > 0 and 0 < body["p"] < 1


def test_every_family_loads(tmp_path, monkeypatch, one_row):
    for family in ("constant", "per_memory", "lightgbm", "mlp"):
        with app_client(monkeypatch, saved_model(tmp_path, family)) as c:
            assert c.post("/predict", json={"features": one_row}).status_code == 200


def test_loads_production_alias_from_wandb(tmp_path, monkeypatch):
    import wandb

    import loader

    path = saved_model(tmp_path, "logistic")
    asked = {}

    class Artifact:
        version = "v3"

        def download(self, root):
            return str(path)

    class Api:
        def artifact(self, name, type):
            asked["name"] = name
            return Artifact()

    monkeypatch.setattr(wandb, "Api", Api)
    settings = loader.RecallSettings(model_uri="", wandb_entity="team")
    loaded = loader.load(settings)
    assert asked["name"] == "team/reminisce-recall/recall-mlp:production"
    assert (loaded.source, loaded.registry_alias, loaded.registry_version) == (
        "wandb",
        "production",
        "v3",
    )
    with pytest.raises(RuntimeError):
        loader.load(loader.RecallSettings(model_uri="", wandb_entity=""))
