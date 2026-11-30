def test_index_served_without_token(client_factory, tmp_path):
    (tmp_path / "index.html").write_text('<div id="root"></div>')
    h = {"host": "127.0.0.1:4567"}
    c = client_factory(token="t1", static_dir=tmp_path)
    r = c.get("/", headers=h)
    assert r.status_code == 200 and '<div id="root">' in r.text
    assert c.get("/runs/42", headers=h).text == r.text  # unknown route -> SPA fallback
    assert c.get("/api/health", headers=h).status_code == 401
