from backend.tests.test_chat_proposals import _setup


def test_owner_reports_and_document_storage(monkeypatch, tmp_path):
    monkeypatch.setenv("STORAGE_LOCAL_PATH", str(tmp_path))
    _, api, _, _, job, suffix = _setup("ReportsFiles")
    _, other, _, _, _, _ = _setup("OtherFiles")
    try:
        report = api.get("/reports", params={"from": "2000-01-01", "to": "2100-01-01"})
        assert report.status_code == 200, report.text
        assert report.json()["summary"]["jobs"] >= 1
        csv = api.get("/reports/margins.csv", params={"from": "2000-01-01", "to": "2100-01-01"})
        assert csv.status_code == 200 and job["job_number"] in csv.text
        assert api.get("/reports", params={"from": "2100-01-01", "to": "2000-01-01"}).status_code == 422

        doc = api.post(f"/jobs/{job['id']}/documents", headers={"Idempotency-Key": f"doc-{suffix}"},
                       json={"document_code": "bl_final", "title": "Test document"})
        assert doc.status_code == 201, doc.text
        url = f"/documents/{doc.json()['id']}/upload"
        headers = {"Content-Type": "application/pdf", "X-File-Name": "test.pdf"}
        assert api.post(url, headers=headers, content=b"invalid").status_code == 415
        uploaded = api.post(url, headers=headers, content=b"%PDF-1.4\nTest document")
        assert uploaded.status_code == 201, uploaded.text
        download = f"/document-versions/{uploaded.json()['id']}/download"
        assert api.get(download).content == b"%PDF-1.4\nTest document"
        assert other.get(download).status_code == 404
        assert other.post(url, headers=headers, content=b"%PDF-1.4\nTest").status_code == 404
    finally:
        api.__exit__(None, None, None)
        other.__exit__(None, None, None)
