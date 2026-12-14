from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
DATA = (b'text,label,split\nnalla padam,pos,train\nnalla padam,pos,test\nmokka padam,neg,train\n')


def upload():
    made = client.post("/datasets", files={"file": ("a.csv", DATA)}, params={"split": "split"})
    assert made.status_code == 202
    return f"/datasets/{made.json()['id']}"


def test_page_and_tools():
    assert "Mr.clean" in client.get("/").text
    base = upload()
    assert client.get(base + "/files/original_dataset.csv").text.startswith("text,label,split")
    assert client.get(base + "/leak_free_dataset.csv?test=test").text.count("padam") == 2
    assert client.get(base + "/impact?test=test").status_code == 409
    other = base.rsplit("/", 1)[1]
    assert client.get(f"/compare?old={other}&new={other}").json()["added"]["count"] == 0
    assert client.post(base + "/rows/1/explain?issue=x").status_code == 503


def test_upload_semantic_and_minhash_parameters():
    page = client.get("/").text
    assert 'id="semantic"' in page
    assert 'semantic:$("semantic").checked' in page

    for minhash, semantic in ((True, False), (False, True)):
        with patch("app.main.process") as process:
            response = client.post(
                "/datasets",
                files={"file": ("a.csv", b"text,label\nhello,pos\n")},
                params={"minhash": str(minhash).lower(), "semantic": str(semantic).lower()},
            )
        assert response.status_code == 202
        assert process.call_args.args[2]["minhash"] is minhash
        assert process.call_args.args[2]["semantic"] is semantic
