"""The local API, end to end. All values are made up for testing only."""

import io
import json
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import create_app

SITE = {"origin": "http://localhost:3000"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "ws"), base_url="http://127.0.0.1:8000") as client:
        yield client


def sales(days=90, start="2025-01-06"):
    dates = pd.date_range(start, periods=days).strftime("%Y-%m-%d")
    rows = [f"{day},001,S1,{5 + i % 3}" for i, day in enumerate(dates)]
    return "\n".join(["Bill Date,Item Code,Branch,Qty", *rows]).encode()


def upload(client, content, file="shop.csv", **form):
    form = {"name": "Shop", "source": "business", **form}
    return client.post("/api/v1/datasets/upload", files={"file": (file, content)}, data=form)


def test_preview_suggests_columns_and_saves_nothing(client):
    reply = client.post("/api/v1/datasets/preview", files={"file": ("shop.csv", sales())})
    body = reply.json()
    assert reply.status_code == 200 and body["total_rows"] == 90
    assert body["row_numbers"][0] == 2 and body["rows"][0] == ["2025-01-06", "001", "S1", "5"]
    chosen = {field["key"]: field["column"] for field in body["fields"] if field["column"]}
    assert chosen == {
        "date": "Bill Date",
        "product": "Item Code",
        "store": "Branch",
        "units": "Qty",
    }
    assert client.get("/api/v1/datasets").json() == []


def test_excel_preview_lists_sheets(client):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer) as writer:
        pd.DataFrame({"Note": ["hello"], "By": ["me"]}).to_excel(
            writer, sheet_name="About", index=False
        )
        frame = pd.read_csv(io.BytesIO(sales()), dtype=str)
        frame.to_excel(writer, sheet_name="Sales", index=False)
    files = {"file": ("shop.xlsx", buffer.getvalue())}
    first = client.post("/api/v1/datasets/preview", files=files).json()
    assert first["sheets"] == ["About", "Sales"] and first["sheet"] == "About"
    second = client.post("/api/v1/datasets/preview", files=files, data={"sheet": "Sales"}).json()
    assert second["total_rows"] == 90


def test_upload_list_report_and_download(client):
    first = upload(client, sales())
    assert first.status_code == 201 and first.json()["created"]
    again = upload(client, sales())
    assert again.status_code == 200 and not again.json()["created"]
    second = upload(client, sales(100) + b"\n2025-05-01,001,S1,", name="shop")
    assert second.json()["version"] == 2

    [dataset] = client.get("/api/v1/datasets").json()
    assert dataset["name"] == "Shop" and [v["number"] for v in dataset["versions"]] == [1, 2]
    assert dataset["versions"][0]["created_at"].endswith("Z")
    path = f"/api/v1/datasets/{dataset['id']}"
    assert client.get(f"{path}/validation").json()["version"] == 2
    old = client.get(f"{path}/validation?version=1").json()["report"]
    assert old["rows"]["read"] == 90 and old["readiness"]["ready"]
    aside = client.get(f"{path}/versions/2/set_aside.csv")
    assert "not the same as zero" in aside.text


def test_ambiguous_files_return_the_choice_to_make(client):
    content = b"date,sku,qty\n03/04/2026,A,5\n04/04/2026,A,5\n"
    reply = upload(client, content)
    assert reply.status_code == 422
    assert reply.json()["option"] == "date_order" and reply.json()["choices"] == ["dmy", "mdy"]
    saved = upload(client, content, date_order="dmy")
    assert saved.json()["dataset"]["versions"][0]["first_date"] == "2026-04-03"
    twice = b"date,sku,qty\n2026-01-01,A,5\n2026-01-01,A,6\n"
    assert upload(client, twice, name="Other").json()["option"] == "repeated_rows"


def test_user_columns_are_used(client):
    content = sales().replace(b"Qty", b"Boxes")
    assert "Units sold" in upload(client, content).json()["detail"]
    assert upload(client, content, columns=json.dumps({"units": "Boxes"})).status_code == 201
    for bad in ("nonsense", "[1]", '{"units": 5}'):
        assert upload(client, content, columns=bad).status_code == 422


def test_unknown_things_give_clear_errors(client):
    upload(client, sales())
    assert client.get("/api/v1/datasets/99/validation").status_code == 404
    assert client.get("/api/v1/datasets/1/validation?version=9").status_code == 404
    for name in ("report", "sales", "..%2F..%2Fdemandiq"):
        assert client.get(f"/api/v1/datasets/1/versions/1/{name}.csv").status_code == 404
    assert upload(client, b"x", file="photo.png").status_code == 422
    assert upload(client, sales(), file="../../evil.csv", name="B").status_code == 201
    names = [d["versions"][0]["file"] for d in client.get("/api/v1/datasets").json()]
    assert names == ["evil.csv", "shop.csv"]


def test_other_websites_and_addresses_are_refused(client):
    evil = {"origin": "https://evil.example"}
    form = {"name": "X", "source": "demo"}
    files = {"file": ("a.csv", sales())}
    sent = client.post("/api/v1/datasets/upload", files=files, data=form, headers=evil)
    assert sent.status_code == 403
    assert client.get("/api/v1/datasets", headers=evil).status_code == 403
    assert client.get("/api/v1/datasets", headers={"host": "evil.example"}).status_code == 400
    allowed = client.get("/api/v1/datasets", headers=SITE)
    assert allowed.json() == []
    assert allowed.headers["access-control-allow-origin"] == SITE["origin"]


def test_too_large_files_are_refused_before_reading(client):
    headers = {"content-length": "300000000"}
    assert client.post("/api/v1/datasets/upload", headers=headers).status_code == 413


def test_excel_file_that_unpacks_to_a_huge_size_is_refused(client, monkeypatch):
    monkeypatch.setattr("src.workspace.reader.MAX_UNPACKED_BYTES", 1_000_000)
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("a", b"0" * 2_000_000)
    assert "too large" in upload(client, buffer.getvalue(), file="a.xlsx").json()["detail"]
