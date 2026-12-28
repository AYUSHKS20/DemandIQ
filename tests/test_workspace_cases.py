"""The website repeats the cleaning rules in TypeScript and is tested against saved results."""

import json

from scripts.export_workspace_cases import OUTPUT, build


def test_saved_results_for_the_website_are_up_to_date():
    saved, current = json.loads(OUTPUT.read_text("utf-8")), json.loads(build())
    assert saved["rules"] == current["rules"], "Limits changed. Update web/lib/browser/readiness.ts"
    for old, new in zip(saved["cases"], current["cases"], strict=True):
        # Excel files carry the time they were made, so their bytes differ every time.
        for case in (old, new):
            case.pop("content")
        assert old == new, "Run python -m scripts.export_workspace_cases, then the web tests"
