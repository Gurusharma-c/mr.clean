from pathlib import Path
import asyncio
import csv
import io
import os
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import app.main as main_module
from mrclean import publication

client = TestClient(main_module.app)
DATA = b"body,target,partition\nalpha,pos,train\nalpha,pos,test\n"
DECISIONS = b"row,text,action,new_label\n1,alpha,remove,\n"


def dataset():
    response = client.post("/datasets", files={"file": ("data.csv", DATA)},
                           params={"text": "body", "label": "target", "split": "partition"})
    assert response.status_code == 202, response.text
    base = "/datasets/" + response.json()["id"]
    assert client.get(base + "/status").json()["status"] == "done"
    return base


def apply(base, key="retry", decisions=DECISIONS):
    return client.post(base + "/decisions", files={"file": ("decisions.csv", decisions)},
                       headers={"Idempotency-Key": key})


def test_success_and_ambiguous_response_retry_use_one_export():
    base = dataset()
    first = apply(base)
    assert first.status_code == 200, first.text
    receipt = client.get(base + "/exports/" + first.json()["export_id"] + "/decisions.csv")
    assert receipt.content == DECISIONS
    retry = apply(base)
    assert retry.status_code == 200, retry.text
    assert retry.json()["export_id"] == first.json()["export_id"]
    assert retry.json()["replayed"] is True
    assert len(client.get(base + "/exports").json()) == 1


def test_receipt_failure_before_commit_has_no_published_export():
    base = dataset()
    original = publication.write_bytes
    def fail(path, content):
        if path.name == "decisions.csv":
            raise OSError("receipt failure")
        return original(path, content)
    with patch.object(publication, "write_bytes", fail):
        response = apply(base)
    assert response.status_code == 400
    assert client.get(base + "/exports").json() == []
    assert client.get(base + "/files/cleaned_dataset.csv").status_code == 404


def test_receipt_alias_failure_after_commit_returns_success_with_warning():
    base = dataset()
    original = Path.replace
    def fail(path, target):
        if Path(target).name == "decisions.csv":
            raise OSError("legacy receipt alias failure")
        return original(path, target)
    with patch.object(Path, "replace", fail):
        response = apply(base)
    assert response.status_code == 200, response.text
    assert response.json()["warnings"]
    assert client.get(base + "/files/cleaned_dataset.csv").text.count("alpha") == 1
    assert apply(base).json()["export_id"] == response.json()["export_id"]
    assert len(client.get(base + "/exports").json()) == 1


def test_manifest_downloads_ignore_stale_legacy_aliases():
    base = dataset()
    response = apply(base)
    assert response.status_code == 200
    path = main_module.STORE / base.rsplit("/", 1)[1]
    (path / "cleaned_dataset.csv").write_bytes(b"stale")
    (path / "audit_log.json").write_text("{}", encoding="utf-8")
    assert client.get(base + "/files/cleaned_dataset.csv").text.count("alpha") == 1
    assert client.get(base + "/files/audit_log.json").json()["export_id"] == response.json()["export_id"]


def test_retry_key_cannot_publish_different_decisions():
    base = dataset()
    first = apply(base)
    assert first.status_code == 200
    conflict = apply(base, decisions=b"row,text,action,new_label\n1,alpha,relabel,new\n")
    assert conflict.status_code == 400
    assert "different decisions" in conflict.json()["detail"]
    assert len(client.get(base + "/exports").json()) == 1


def test_uncertain_candidates_are_review_only_for_automatic_cleanup():
    data = b"body,target,partition\nthe ship arrived on time,pos,train\nthe sip arrived on time,pos,test\n"
    made = client.post("/datasets", files={"file": ("data.csv", data)},
                       params={"text": "body", "label": "target", "split": "partition"})
    base = "/datasets/" + made.json()["id"]
    analysis = client.get(base + "/analysis").json()
    assert analysis["similar_groups"]
    assert analysis["exact_duplicates"] == []
    assert client.get(base + "/leakage-removals").json() == {"rows": []}
    assert client.get(base + "/leak_free_dataset.csv").text.count("arrived") == 2


def test_overlapping_asgi_leak_free_responses_keep_their_own_content():
    base = dataset()
    original = main_module.Response
    async def run():
        both_ready = asyncio.Event()
        count = 0
        class DelayedResponse(original):
            async def __call__(self, scope, receive, send):
                nonlocal count
                count += 1
                if count == 2:
                    both_ready.set()
                await both_ready.wait()  # Neither response sends bytes until both are constructed.
                await super().__call__(scope, receive, send)
        with patch.object(main_module, "Response", DelayedResponse):
            transport = httpx.ASGITransport(app=main_module.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as asynchronous:
                return await asyncio.wait_for(asyncio.gather(
                    asynchronous.get(base + "/leak_free_dataset.csv", params={"test": "test"}),
                    asynchronous.get(base + "/leak_free_dataset.csv", params={"test": "train"})), timeout=10)
    selected_test, selected_train = asyncio.run(run())
    assert selected_test.status_code == selected_train.status_code == 200
    rows = lambda response: list(csv.DictReader(io.StringIO(response.text)))
    assert [r["partition"] for r in rows(selected_test)] == ["test"]
    assert [r["partition"] for r in rows(selected_train)] == ["train", "test"]
    assert 'filename="leak_free_dataset.csv"' in selected_test.headers["content-disposition"]
    path = main_module.STORE / base.rsplit("/", 1)[1]
    assert not (path / "leak_free_dataset.csv").exists()


def test_lock_release_failure_returns_committed_id_and_idempotent_retry():
    base = dataset()
    if os.name == "nt":
        import msvcrt
        original = msvcrt.locking
        def release_failure(fd, mode, size):
            if mode == msvcrt.LK_UNLCK:
                raise OSError("injected unlock failure")
            return original(fd, mode, size)
        target, name = msvcrt, "locking"
    else:
        import fcntl
        original = fcntl.flock
        def release_failure(fd, mode):
            if mode == fcntl.LOCK_UN:
                raise OSError("injected unlock failure")
            return original(fd, mode)
        target, name = fcntl, "flock"
    with patch.object(target, name, release_failure):
        response = apply(base)
    assert response.status_code == 200, response.text
    assert any("lock cleanup" in warning for warning in response.json()["warnings"])
    assert apply(base).json()["export_id"] == response.json()["export_id"]
    assert len(client.get(base + "/exports").json()) == 1


def test_unreadable_post_commit_confirmation_is_explicitly_uncertain():
    base = dataset()
    original, real_manifest = publication._publish_manifest, publication._manifest
    replaced = False
    def publish_then_fail(*args):
        nonlocal replaced
        original(*args)
        replaced = True
        raise OSError("error after replacement")
    def unavailable(directory):
        if replaced:
            raise PermissionError("confirmation unavailable")
        return real_manifest(directory)
    with patch.object(publication, "_publish_manifest", publish_then_fail), \
            patch.object(publication, "_manifest", unavailable):
        response = apply(base)
    assert response.status_code == 503, response.text
    assert response.json()["status"] == "uncertain"
    retry = apply(base)
    assert retry.json()["export_id"] == response.json()["export_id"]
    assert retry.json()["replayed"] is True
    assert len(client.get(base + "/exports").json()) == 1
