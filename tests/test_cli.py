from urllib.parse import parse_qs, urlparse

from workbench.cli import _launch_url


def test_launch_url_roundtrips_awkward_path(tmp_path):
    d = tmp_path / "My Projects" / "a&b#c%d"
    d.mkdir(parents=True)
    q = parse_qs(urlparse(_launch_url(4567, "tok", d)).query)
    assert q == {"t": ["tok"], "open": [str(d.resolve())]}


def test_server_config_keeps_the_proactor_loop_on_windows():
    import asyncio
    import sys

    from workbench.cli import server_config

    cfg = server_config(None, 1)
    assert (cfg.host, cfg.loop, cfg.reload) == ("127.0.0.1", "asyncio", False)
    loop = cfg.get_loop_factory()()
    try:
        if sys.platform == "win32":  # subprocess support for check steps and the Agent SDK
            assert isinstance(loop, asyncio.ProactorEventLoop)
    finally:
        loop.close()


def test_real_services_wire_all_three_agents(tmp_path):
    from workbench.cli import build_services
    s = build_services(tmp_path, demo=False)
    assert sorted(s.runner.providers) == ["claude-code", "codex", "github-copilot"]


def test_launch_url_without_a_folder_opens_home():
    q = parse_qs(urlparse(_launch_url(4567, "tok", None)).query)
    assert q == {"t": ["tok"]}
