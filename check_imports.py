"""Check the runtime packages used by the active application."""

from importlib import import_module

if __name__ == "__main__":
    for module in (
        "numpy",
        "onnxruntime",
        "tokenizers",
        "spacy",
        "streamlit",
        "pypdf",
        "reportlab",
    ):
        import_module(module)
        print(module, "OK")
