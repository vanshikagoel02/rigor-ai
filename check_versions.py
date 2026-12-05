from importlib.metadata import version
import platform

if __name__ == "__main__":
    print("Python", platform.python_version())
    for package in (
        "numpy",
        "onnxruntime",
        "tokenizers",
        "spacy",
        "en-core-web-sm",
        "streamlit",
        "pypdf",
        "reportlab",
    ):
        print(package, version(package))
