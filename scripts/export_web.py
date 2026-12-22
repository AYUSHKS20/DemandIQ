"""Write the website's data file from processed sales. Run: python -m scripts.export_web"""

import json

from src.analytics.overview import build_overview
from src.preprocessing.config import PROJECT_ROOT, load_config


def main() -> None:
    target = PROJECT_ROOT / "web" / "data" / "overview.json"
    overview = build_overview(load_config().processed_dir)
    target.write_text(json.dumps(overview, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {target.relative_to(PROJECT_ROOT)} ({target.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
