"""Launch the OMTP desktop UI.

    python run_omtp.py

Requirements: pip install -r requirements.txt
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omtp.ui.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
