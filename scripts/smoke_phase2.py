"""Exercise the Phase 2 API using throwaway accounts on the target server."""

import argparse
import json
import secrets
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(origin, path, *, body=None, method="GET", token=None, expected=200):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(origin + path, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=30) as result:
            status = result.status
            payload = json.load(result)
    except HTTPError as error:
        status = error.code
        payload = json.load(error)
    if status != expected:
        raise AssertionError(f"{method} {path}: expected {expected}, got {status}")
    return payload


def check(origin):
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}
    address = {"address": "10 Demo Street", **profile}
    login = {
        "email": f"smoke-{secrets.token_hex(8)}@example.com",
        "password": secrets.token_urlsafe(24),
    }
    signup_body = {**address, **login}
    created = request(origin, "/api/auth/signup", body=signup_body, method="POST", expected=201)
    request(origin, "/api/auth/signup", body=signup_body, method="POST", expected=409)
    request(
        origin, "/api/auth/login", body={**login, "password": "incorrect"},
        method="POST", expected=401,
    )
    logged_in = request(origin, "/api/auth/login", body=login, method="POST")
    token = logged_in["token"]
    assert token != created["token"]
    assert request(origin, "/api/profile", token=token) == address
    request(origin, "/api/profile", expected=401)
    request(origin, "/api/profile", token="invalid-token", expected=401)
    request(
        origin, "/api/auth/signup", body={**signup_body, "password": "tiny"},
        method="POST", expected=422,
    )

    eval_tokens = []
    for diet in ("veg", "jain", "eggetarian", "nonveg", "veg"):
        eval_profile = {**profile, "diet": diet}
        minted = request(origin, "/api/eval/token", body=eval_profile, method="POST")
        assert set(minted) == {"token"}
        eval_tokens.append(minted["token"])
        assert request(origin, "/api/profile", token=minted["token"]) == {
            **eval_profile, "address": None,
        }

    assert len(set(eval_tokens)) == 5
    changed = {**address, "city": "Mumbai", "budget": 799.50}
    assert request(origin, "/api/profile", body=changed, method="PUT", token=eval_tokens[0]) == changed
    assert request(origin, "/api/profile", token=eval_tokens[-1]) == {**profile, "address": None}
    assert request(origin, "/api/profile", token=token) == address
    request(
        origin, "/api/eval/token", body={**profile, "diet": "invalid"},
        method="POST", expected=422,
    )
    print("Signup, login, bearer checks, all four eval diets, and user isolation passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Base URL of the running app, for example http://127.0.0.1:3000")
    args = parser.parse_args()
    check(args.origin.rstrip("/"))
