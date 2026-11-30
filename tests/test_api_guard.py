def test_api_requires_token(client_factory):
    c = client_factory(token="t1", port=4567)
    assert c.get("/api/health", headers={"host": "127.0.0.1:4567"}).status_code == 401
    assert c.get("/api/health", headers={"host": "127.0.0.1:4567", "X-Workbench-Token": "t1"}).json() == {"ok": True}


def test_api_rejects_foreign_host(client_factory):
    c = client_factory(token="t1", port=4567)
    r = c.get("/api/health", headers={"host": "evil.example:4567", "X-Workbench-Token": "t1"})
    assert r.status_code == 403


def test_static_served_only_when_dir_exists(client_factory, tmp_path):
    h = {"host": "127.0.0.1:4567"}
    assert client_factory(static_dir=tmp_path / "nope").get("/", headers=h).status_code == 404
    (tmp_path / "index.html").write_text("<p>hi</p>")
    c = client_factory(static_dir=tmp_path)
    assert c.get("/", headers=h).text == "<p>hi</p>"
    assert c.get("/some/route", headers=h).text == "<p>hi</p>"
    assert c.get("/api/nope", headers={**h, "X-Workbench-Token": "t"}).status_code == 404


def test_static_does_not_escape_dir(client_factory, tmp_path):
    d = tmp_path / "s"
    d.mkdir()
    (d / "index.html").write_text("idx")
    (tmp_path / "secret.txt").write_text("secret")
    r = client_factory(static_dir=d).get("/..%2fsecret.txt", headers={"host": "127.0.0.1:4567"})
    assert r.text == "idx"
