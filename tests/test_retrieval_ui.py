import json
import pytest
from streamlit.testing.v1 import AppTest


@pytest.mark.models
def test_knowledge_base_flow_and_stale_results(tmp_path, monkeypatch):
    monkeypatch.setenv("RIGOR_DATA", str(tmp_path))
    app = AppTest.from_file("app.py", default_timeout=60).run()
    app.sidebar.selectbox[0].set_value("Knowledge base retrieval").run()

    def by_label(items, label):
        return next(x for x in items if x.label == label)

    by_label(app.text_input, "New knowledge base name").set_value("Demo")
    by_label(app.button, "Create knowledge base").click().run()
    by_label(app.button, "Load sample documents").click().run()
    by_label(app.text_input, "Retrieval question").set_value(
        "What are the application fee and submission deadline?"
    )
    by_label(app.number_input, "Passages to audit").set_value(2)
    by_label(app.button, "Search and audit").click().run()
    assert not app.exception
    saved = app.session_state["kb_result"]
    assert saved[2].decision == "Sufficient" and len(app.get("download_button")) == 2
    assert len(json.loads(saved[4])["retrieval"]["source_evidence"]) >= 2
    by_label(app.button, "Compare all four methods").click().run()
    assert (
        len(app.session_state["comparison"][1]) == 4
        and len(app.get("download_button")) == 2
    )
    by_label(app.text_input, "Retrieval question").set_value("Changed question").run()
    assert not app.exception and len(app.get("download_button")) == 0
    by_label(app.button, "Remove selected document").click().run()
    assert len(app.get("download_button")) == 0


def test_streamlit_server_starts():
    import socket
    import subprocess
    import sys
    import time
    import urllib.request

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "app.py",
            "--server.headless=true",
            "--server.address=127.0.0.1",
            f"--server.port={port}",
            "--browser.gatherUsageStats=false",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        url = f"http://127.0.0.1:{port}"
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("Streamlit exited at startup.")
            try:
                with client.open(url + "/_stcore/health", timeout=1) as r:
                    assert r.read() == b"ok"
                with client.open(url, timeout=1) as r:
                    assert r.status == 200
                return
            except OSError:
                time.sleep(0.1)
        raise TimeoutError("Streamlit server failed to become healthy.")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
