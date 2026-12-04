"""The web server's behavior over real HTTP."""

# =============================================================================
# Imports
# =============================================================================

import json
import threading
import urllib.error
import urllib.request

from collections.abc import Iterator
from pathlib         import Path
from typing          import Any

import pytest

import antsible.server as server_module

from conftest import org_routes

from antsible.auth.identity import Identity
from antsible.auth.service  import AuthService
from antsible.events        import EventWriter
from antsible.redaction     import Redactor
from antsible.runs          import RunStore
from antsible.server        import AntsibleServer


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def writer(tmp_path: Path) -> EventWriter:
    writer = EventWriter(tmp_path / "run-1", Redactor())
    writer.write_start("site.yml", "2.21")
    writer.write("play_start", uuid="p", name="play", hosts=["a", "b"])
    writer.write("task", uuid="t", name="task", action="command", path="site.yml:3", chain=[])
    writer.write("host_start",  uuid="t", host="a")
    writer.write("host_result", uuid="t", host="a", status="ok", result={"stdout": "Needle"})
    return writer


@pytest.fixture
def address(tmp_path: Path, writer: EventWriter) -> Iterator[str]:
    auth   = AuthService(tmp_path / "config")
    # These tests are about serving runs; signing in (on by default) is tested in test_auth.
    auth.change_settings({"access": {"require_sign_in": False}}, Identity("setup", "setup"))
    server = AntsibleServer(("127.0.0.1", 0), RunStore(tmp_path), auth, org_routes(tmp_path, auth))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


# =============================================================================
# Helpers
# =============================================================================

def get(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.load(response)


# =============================================================================
# Tests
# =============================================================================

def test_page_is_served_with_a_content_security_policy(address: str) -> None:
    with urllib.request.urlopen(address, timeout=5) as response:
        assert "default-src 'none'" in response.headers["Content-Security-Policy"]


def test_editor_pages_get_a_fresh_style_nonce_and_others_none(address: str) -> None:
    seen = []
    for _ in range(2):
        with urllib.request.urlopen(f"{address}/config.html", timeout=5) as response:
            policy = response.headers["Content-Security-Policy"]
            page   = response.read().decode()
        nonce = policy.split("'nonce-")[1].split("'")[0]
        assert f'content="{nonce}"' in page and "__CSP_NONCE__" not in page
        assert "script-src 'self';" in policy
        seen.append(nonce)
    assert seen[0] != seen[1]
    with urllib.request.urlopen(f"{address}/runs.html", timeout=5) as response:
        assert "nonce" not in response.headers["Content-Security-Policy"]


def test_log_lines_are_linked_to_results_and_sent_once(address: str, writer: EventWriter) -> None:
    first = get(f"{address}/api/runs/run-1/lines?since=0")
    task  = next(group for group in first["groups"] if group["task"])
    assert [line[0] for line in task["lines"]][1:] == ["ok: [a]"]
    assert get(f"{address}/api/runs/run-1/cells/{task['lines'][1][2]}")["host"] == "a"

    writer.write("task", uuid="t2", name="next", action="command", path="site.yml:9", chain=[])
    writer.write("host_start", uuid="t2", host="a")
    second = get(f"{address}/api/runs/run-1/lines?since={first['version']}")
    sent   = [group["id"] for group in second["groups"]]
    assert task["id"] not in sent
    assert task["id"] in second["order"]


def test_lines_and_text_log_say_the_same(address: str) -> None:
    for order in ("playbook", "arrival"):
        with urllib.request.urlopen(f"{address}/api/runs/run-1/log?order={order}") as response:
            text = [line for line in response.read().decode().splitlines() if line]
        view  = get(f"{address}/api/runs/run-1/lines?order={order}")
        lines = [line[0] for group in view["groups"] for line in group["lines"]]
        assert lines == text


def test_the_icon_is_served_as_an_image(address: str) -> None:
    with urllib.request.urlopen(f"{address}/ant.svg", timeout=5) as response:
        assert response.headers["Content-Type"] == "image/svg+xml"


def test_every_script_on_disk_is_served(address: str) -> None:
    for script in (Path(server_module.__file__).parent / "web").glob("*.js"):
        with urllib.request.urlopen(f"{address}/{script.name}", timeout=5) as response:
            assert response.status == 200


def test_only_changes_are_sent_after_the_first_request(address: str, writer: EventWriter) -> None:
    first = get(f"{address}/api/runs/run-1/state?since=0")
    writer.write("host_start", uuid="t", host="b")
    second = get(f"{address}/api/runs/run-1/state?since={first['version']}")
    assert [cell["host"] for cell in first["cells"]]  == ["a"]
    assert [cell["host"] for cell in second["cells"]] == ["b"]


def test_details_and_search_find_the_output(address: str) -> None:
    (cell_id,) = get(f"{address}/api/runs/run-1/search?q=needle")
    assert get(f"{address}/api/runs/run-1/cells/{cell_id}")["result"]["stdout"] == "Needle"


@pytest.mark.parametrize("order", ["", "?order=playbook", "?order=arrival"])
def test_the_log_is_available_in_each_order(address: str, order: str) -> None:
    with urllib.request.urlopen(f"{address}/api/runs/run-1/log{order}", timeout=5) as response:
        assert "ok: [a]" in response.read().decode()


def test_a_run_whose_process_is_gone_is_interrupted(tmp_path: Path, address: str) -> None:
    path = tmp_path / "run-1" / "events.jsonl"
    lines = path.read_text().splitlines()
    start = {**json.loads(lines[0]), "pid": 999999999, "pid_started": "1"}
    path.write_text("\n".join([json.dumps(start), *lines[1:]]) + "\n")
    assert get(f"{address}/api/runs")[0]["outcome"] == "interrupted"


@pytest.mark.parametrize("path", [
    "/api/runs/../state", "/api/runs/..%2f..%2fetc/state", "/api/runs/none/log",
    "/../cli.py", "/api/runs/run-1/log?order=other",
    "/api/runs/run-1/lines?order=other", "/../server.py", "/fonts/../../server.py",
    "/api/runs/run-1/cells/none", "/api",
])
def test_anything_else_is_not_found(address: str, path: str) -> None:
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(address + path, timeout=5)
    assert error.value.code == 404


def test_writing_from_elsewhere_is_refused(address: str) -> None:
    request = urllib.request.Request(f"{address}/api/runs", data=b"{}", method="POST")
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=5)
    assert error.value.code == 403


def test_a_refusal_is_sent_as_problem_details(address: str) -> None:
    request = urllib.request.Request(f"{address}/api/runs", data=b"{}", method="POST")
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=5)
    assert error.value.headers["Content-Type"] == "application/problem+json"
    body = json.loads(error.value.read())
    assert body["status"] == 403 and body["title"] == "Forbidden"
    assert body["detail"] == body["error"] == "Cross-site request refused."
    assert body["code"] == "cross-site" and body["type"].endswith(":cross-site")
    assert body["help"] == "guide.html#api/signing-your-requests"


def test_json_nested_too_deep_gets_an_answer_not_a_dropped_connection(address: str) -> None:
    body    = b"[" * 30_000 + b"]" * 30_000  # under the size limit, so it reaches the parser
    request = urllib.request.Request(f"{address}/api/preferences/options", data=body,
                                     method="POST", headers={"Origin": address,
                                                             "X-Antsible": "1"})
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=5)
    assert 400 <= error.value.code < 500


def test_a_token_that_does_not_work_is_refused_even_with_sign_in_off(address: str) -> None:
    """With sign-in off everyone is the one person, but a bearer that names no token is a
    script holding a wrong or revoked token: it gets 401, never the open door."""
    for method, body in (("GET", None), ("POST", b"{}")):
        call = urllib.request.Request(f"{address}/api/orgs", data=body, method=method,
                                      headers={"Authorization": "Bearer ant_nothing"})
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(call, timeout=5)
        assert error.value.code == 401
        assert json.loads(error.value.read())["code"] == "bad-token"



def test_files_come_over_one_connection_compressed_and_unchanged_ones_are_not_sent_again(
        address: str) -> None:
    import gzip
    import http.client
    host, port = address.removeprefix("http://").split(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=5)
    connection.request("GET", "/app.js", headers={"Accept-Encoding": "gzip"})
    first = connection.getresponse()
    body  = gzip.decompress(first.read())
    assert first.version == 11 and first.getheader("Content-Encoding") == "gzip"
    assert first.getheader("Cache-Control") == "no-cache" and b"import" in body
    tag = first.getheader("ETag")
    # The same connection again, naming the version it has: unchanged, so no body.
    connection.request("GET", "/app.js", headers={"If-None-Match": tag})
    again = connection.getresponse()
    assert again.status == 304 and again.read() == b""
    # Pages that show run data, and data itself, are never kept by the browser.
    connection.request("GET", "/run.html")
    page = connection.getresponse()
    page.read()
    assert page.getheader("Cache-Control") == "no-store"
    connection.close()


def test_runs_come_a_page_at_a_time_when_asked(tmp_path: Path, address: str) -> None:
    for number in range(2, 6):
        EventWriter(tmp_path / f"run-{number}", Redactor()).write_start("site.yml", "2.21")
    every = get(f"{address}/api/runs")
    assert [run["id"] for run in every] == ["run-5", "run-4", "run-3", "run-2", "run-1"]
    first = get(f"{address}/api/runs?limit=2")
    assert [run["id"] for run in first["runs"]] == ["run-5", "run-4"] and first["more"]
    rest = get(f"{address}/api/runs?limit=3&before=run-4")
    assert [run["id"] for run in rest["runs"]] == ["run-3", "run-2", "run-1"]
    assert not rest["more"]


def test_a_run_log_with_nothing_new_is_not_built_again(tmp_path: Path, address: str,
                                                       monkeypatch: Any) -> None:
    import antsible.routes.runs as runs_module
    built: list[str] = []
    real = runs_module.log_groups
    monkeypatch.setattr(runs_module, "log_groups",
                        lambda model, order: (built.append(order), real(model, order))[1])
    first = get(f"{address}/api/runs/run-1/lines")
    assert first["groups"] and built
    count = len(built)
    again = get(f"{address}/api/runs/run-1/lines?since={first['version']}")
    assert again["groups"] == [] and again["order"] == first["order"] and len(built) == count


def test_each_template_carries_its_latest_run() -> None:
    from types import SimpleNamespace
    from antsible.routes.auth import Reply
    runs = [{"id": "r3", "project": "site", "outcome": "failed", "started": 3.0, "ended": 4.0,
             "trouble": 2},
            {"id": "r2", "project": "site", "outcome": "finished", "started": 2.0, "ended": 3.0},
            {"id": "r1", "project": "site", "outcome": "finished", "started": 1.0, "ended": 2.0}]
    slugs = {"r3": "deploy", "r2": "deploy", "r1": "patch"}
    fake = SimpleNamespace(orgs=SimpleNamespace(runs_in=lambda *_: runs),
                           store=SimpleNamespace(list_runs=lambda: runs),
                           launch_facts=lambda run: {"template_slug": slugs[run["id"]]})
    reply = Reply([{"project": "site", "slug": "deploy"}, {"project": "site", "slug": "patch"},
                   {"project": "site", "slug": "never-run"}])
    shown = server_module.AntsibleServer.with_last_runs(
        fake, reply, None, "web").body  # type: ignore[arg-type]
    assert [item["last_run"] and item["last_run"]["id"] for item in shown] == ["r3", "r1", None]
    assert shown[0]["last_run"]["outcome"] == "failed"
