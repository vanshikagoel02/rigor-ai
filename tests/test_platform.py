from time import monotonic, sleep
from fastapi.testclient import TestClient
import pytest
from backend.main import app, DEMOS


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import os
    from unittest.mock import patch

    with (
        patch.dict(
            os.environ, {"RIGOR_DATA": str(tmp_path_factory.mktemp("platform"))}
        ),
        TestClient(app) as client,
    ):
        yield client


def finish(client, response):
    assert response.status_code == 202, response.text
    start = monotonic()
    while monotonic() - start < 120:
        record = client.get("/api/jobs/" + response.json()["id"]).json()
        assert record["status"] != "failed", record
        if record["status"] == "completed":
            return record["result"]
        sleep(0.03)
    pytest.fail("Job exceeded test time limit")


def test_readonly_endpoints(client):
    for path in (
        "health",
        "models/status",
        "config",
        "knowledge-bases",
        "audits",
        "reports",
        "benchmarks",
        "benchmarks/release",
        "benchmarks/retrieval",
        "benchmarks/correction",
    ):
        assert client.get("/api/" + path).status_code == 200, path
    assert client.get("/api/reports/missing/pdf").status_code == 404
    assert client.post("/api/audits", json={"query": " "}).status_code == 422
    assert (
        client.post(
            "/api/knowledge-bases",
            headers={"origin": "https://outside.invalid"},
            json={"name": "x"},
        ).status_code
        == 403
    )


@pytest.mark.models
@pytest.mark.parametrize("scenario", DEMOS.values())
def test_demo_parity(client, scenario):
    recorded = client.get("/api/corrections/demos/" + scenario).json()
    job = finish(client, client.post("/api/corrections/demos/" + scenario + "/run"))
    current = client.get("/api/corrections/" + job["run_id"]).json()
    assert (current["decision"], current["stop"], current["recovered"]) == (
        recorded["decision"],
        recorded["stop"],
        recorded["recovered"],
    )
    assert [a["accepted"] for a in current["attempts"]] == [
        a["accepted"] for a in recorded["attempts"]
    ]
    assert client.get("/api/reports/" + job["run_id"] + "/pdf").content.startswith(
        b"%PDF"
    )


@pytest.mark.models
def test_source_lifecycle(client):
    key = client.post("/api/knowledge-bases", json={"name": "Local notices"}).json()[
        "id"
    ]
    url = "/api/knowledge-bases/" + key + "/documents"
    assert client.post(url, files={"files": ("empty.txt", b"")}).status_code == 422
    src = b"The application fee is 15 euros."
    added = finish(client, client.post(url, files={"files": ("notice.txt", src)}))[
        "documents"
    ][0]
    assert added["status"] == "indexed"
    assert client.get(url + "/" + added["id"]).json()["chunks"]
    req = {"kb": key, "query": "What is the application fee?"}
    runs = finish(client, client.post("/api/retrieval/compare", json=req))["runs"]
    assert len(runs) == 4
    r = runs[-1]
    for spec in (req, req | {"revision": r["version"], "passage_ids": r["selected"]}):
        saved = finish(client, client.post("/api/audits", json=spec))["run_id"]
        data = client.get("/api/reports/" + saved + "/json").json()
        assert (
            data["decision"] == "Sufficient"
            and data["retrieval"]["source_evidence"][0]["filename"] == "notice.txt"
        )
        assert client.get("/api/reports/" + saved + "/pdf").content.startswith(b"%PDF")
    ext = client.post("/api/context", files={"file": ("notice.txt", src)}).json()
    saved = finish(
        client, client.post("/api/audits", json={"query": req["query"], **ext})
    )["run_id"]
    assert client.get("/api/audits/" + saved).json()["chunks"]
    finish(client, client.post("/api/knowledge-bases/" + key + "/rebuild"))
    stale = client.post(
        "/api/corrections",
        json=req | {"revision": r["version"], "passage_ids": r["selected"]},
    )
    for _ in range(200):
        job = client.get("/api/jobs/" + stale.json()["id"]).json()
        if job["status"] == "failed":
            break
        sleep(0.025)
    assert job["status"] == "failed"
    finish(client, client.delete(url + "/" + added["id"]))
    assert not client.get(url).json()
    assert client.get("/api/reports/" + saved + "/json").status_code == 200
