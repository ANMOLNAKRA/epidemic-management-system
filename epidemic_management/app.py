import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from epidemic_management import create_app  # noqa: E402

if __name__ == "__main__":
    create_app().run(host="127.0.0.1", debug=False)
