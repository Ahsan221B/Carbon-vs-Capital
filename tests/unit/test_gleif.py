"""Paging, waiting and failing against a made up GLEIF."""

import pytest

from carboncap.gleif import fetch_children


class Answer:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def run(*answers):
    answers, calls = list(answers), []

    def get(url, **kwargs):
        calls.append((url, kwargs["headers"]["User-Agent"]))
        return answers.pop(0)

    return fetch_children(get, "LEI1", "my project", sleep=lambda seconds: None), calls


def test_all_pages_are_read():
    records, calls = run(Answer(200, {"data": [{"id": "a"}], "links": {"next": "https://next"}}), Answer(200, {"data": [{"id": "b"}], "links": {}}))
    assert [r["id"] for r in records] == ["a", "b"]
    assert calls[1] == ("https://next", "my project")


def test_no_children_is_a_normal_answer():
    assert run(Answer(404))[0] == []


def test_a_rate_limit_is_waited_out():
    assert run(Answer(429), Answer(200, {"data": [{"id": "a"}], "links": {}}))[0] == [{"id": "a"}]


def test_a_real_error_stops_the_job():
    with pytest.raises(RuntimeError):
        run(*[Answer(500)] * 5)
