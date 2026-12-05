import pytest
from streamlit.testing.v1 import AppTest


def test_inputs_persist_and_html_is_text():
    page = AppTest.from_file("app.py", default_timeout=40).run()
    page.sidebar.radio[0].set_value("Lexical fallback").run()
    page.radio[0].set_value("Manual").run()
    page.text_input[0].set_value("What is the fee?")
    literal = "<b>Fee</b> & <label>"
    page.text_area[0].set_value(literal)
    page.button[0].click().run()
    assert not page.exception and page.session_state["saved"][1].mode == "lexical"
    assert literal in [x.value for x in page.text]
    assert not any(literal in x.value for x in page.markdown)
    page.text_input[0].set_value("Changed question").run()
    assert page.session_state["saved"][1].query == "What is the fee?"
    assert any("Inputs have changed" in x.value for x in page.info)
    assert len(page.get("download_button")) == 2


@pytest.mark.models
def test_semantic_ui_example():
    page = AppTest.from_file("app.py", default_timeout=60).run()
    page.selectbox[0].set_value("Conflicting dates").run()
    page.button[0].click().run()
    assert not page.exception
    assert page.session_state["saved"][1].decision == "Needs correction"
    assert page.session_state["saved"][1].conflicts
