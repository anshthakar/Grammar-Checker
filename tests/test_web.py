"""The editor's local server: offsets the browser can use, and refusals for anything not from the page."""
import http.client
import json
import threading

import pytest

from grammar_checker.web import make_server, utf16_offsets


@pytest.fixture(scope="module")
def server():
    srv = make_server("en_core_web_sm", port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def request(server, method, path, body=None, headers=None):
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    sent = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"}
    sent.update(headers or {})
    if isinstance(body, dict):
        body = json.dumps(body)
    conn.request(method, path, body=body, headers=sent)
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response, data


def check(server, text, **extra):
    response, data = request(server, "POST", "/api/check", {"text": text, "version": 7, **extra})
    assert response.status == 200, data
    return json.loads(data)


def test_utf16_offsets():
    assert utf16_offsets("a😀b") == [0, 1, 3, 4]
    assert utf16_offsets("") == [0]


def test_check_returns_findings_with_titles_and_version(server):
    result = check(server, "The list of items are on the desk.")
    assert result["version"] == 7
    assert result["quality_error"] is None
    [finding] = [f for f in result["findings"] if f["rule_id"] == "SVA001"]
    assert finding["title"] and finding["source"] == "rule"
    assert finding["edits"] == [{"start": 18, "end": 21, "replacement": "is"}]


def test_offsets_count_utf16_units_like_the_browser(server):
    text = "😀 The list of items are on the desk."
    [finding] = [f for f in check(server, text)["findings"] if f["rule_id"] == "SVA001"]
    # JavaScript sees the emoji as two units, so "are" starts at 21, not at code point 20.
    assert text.encode("utf-16-le")[finding["start"] * 2:finding["end"] * 2].decode("utf-16-le") == "are"
    assert finding["start"] == 21


def test_quality_unavailable_is_reported_not_fatal(server):
    service = server.RequestHandlerClass.func.service
    saved = service._quality, service._quality_error
    service._quality, service._quality_error = None, "Phrasing suggestions need extra packages."
    try:
        result = check(server, "The list of items are on the desk.", quality=True)
    finally:
        service._quality, service._quality_error = saved
    assert result["quality_error"] == "Phrasing suggestions need extra packages."
    assert any(f["rule_id"] == "SVA001" for f in result["findings"])


def test_page_and_fonts_are_served(server):
    response, data = request(server, "GET", "/")
    assert response.status == 200
    assert response.getheader("Content-Type").startswith("text/html")
    assert b'id="text"' in data
    response, _ = request(server, "GET", "/fonts.css")
    assert response.status == 200


@pytest.mark.parametrize("headers, status", [
    ({"Origin": "https://evil.example"}, 403),
    # DNS rebinding: the origin matches, but the name isn't this computer's.
    ({"Host": "evil.example:8765", "Origin": "http://evil.example:8765"}, 403),
    ({"Content-Type": "text/plain"}, 415),
])
def test_foreign_or_malformed_requests_are_refused(server, headers, status):
    response, _ = request(server, "POST", "/api/check", {"text": "Hi.", "version": 1}, headers)
    assert response.status == status


def test_same_origin_is_allowed(server):
    port = server.server_address[1]
    response, _ = request(server, "POST", "/api/check", {"text": "Hi.", "version": 1},
                          {"Origin": f"http://127.0.0.1:{port}"})
    assert response.status == 200


@pytest.mark.parametrize("body", [
    "not json",
    json.dumps({"text": "Hi."}),
    json.dumps({"text": 3, "version": 1}),
    json.dumps({"text": "Hi.", "version": "1"}),
])
def test_bad_bodies_get_400(server, body):
    response, data = request(server, "POST", "/api/check", body)
    assert response.status == 400
    assert "error" in json.loads(data)


def test_oversized_request_is_refused_before_reading(server):
    response, _ = request(server, "POST", "/api/check", "{}", {"Content-Length": str(10 ** 9)})
    assert response.status == 413


def test_a_second_server_on_the_same_port_fails(server):
    with pytest.raises(OSError):
        make_server("en_core_web_sm", port=server.server_address[1])


def test_unknown_endpoint(server):
    response, _ = request(server, "POST", "/api/other", {"text": "Hi.", "version": 1})
    assert response.status == 404
