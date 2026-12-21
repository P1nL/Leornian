"""Authenticated local API requests and execution authorization callbacks."""

import json
import os
import time
import urllib.error
import urllib.request

from .sandbox import _stop_requested

API = os.environ.get("LEORNIAN_RUNNER_API", "http://127.0.0.1:8088")
_local_api = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api(path, token, payload, *, timeout=10):
    request = urllib.request.Request(
        API + path, data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    with _local_api.open(request, timeout=timeout) as response:
        return json.load(response)



def _report(path, token, payload):
    for _attempt in range(3):
        try:
            return True, api(path, token, payload)
        except urllib.error.HTTPError as error:
            if error.code < 500:
                print("Runner receipt rejected:", error.code, flush=True)
                return False, None
            time.sleep(1)
        except (urllib.error.URLError, TimeoutError):
            time.sleep(1)
    print("Runner receipt not acknowledged; the original work will not be repeated.", flush=True)
    return False, None



def _release_authorizer(program, token):
    body = {
        key: program[key] for key in ("profile", "language", "dialect", "runtime_version")
        if key in program
    }

    def authorize():
        if _stop_requested():
            return False
        try:
            allowed = api(
                "/internal/environment-releases/" + program["environment_release_id"] + "/verify",
                token, body, timeout=2,
            )["allowed"]
            if not allowed:
                print("Runner release authorization withdrawn.", flush=True)
            return allowed
        except (urllib.error.URLError, OSError, TimeoutError) as error:
            authorize.failure = "release_verification_unavailable"
            print("Runner release verification unavailable:", type(error).__name__, flush=True)
            return False

    authorize.failure = None
    return authorize



def _execution_authorizer(claim, token, release_authorize=None):
    initial = True

    def authorize():
        nonlocal initial
        if _stop_requested():
            return False
        before_start, initial = initial, False
        try:
            path = "/internal/executions/" + claim["job_id"] + "/verify"
            body = {"claim_token": claim["claim_token"]}
            try:
                current = api(path, token, body, timeout=2)["allowed"]
            except TimeoutError:
                # This read-only check precedes all execution. Never extend the
                # withdrawal window once a program could already be running.
                if not before_start or _stop_requested():
                    raise
                current = api(path, token, body, timeout=2)["allowed"]
            if not current:
                print("Runner execution authorization withdrawn.", flush=True)
            if current and release_authorize is not None:
                current = release_authorize()
                authorize.failure = getattr(release_authorize, "failure", None)
            return current
        except (urllib.error.URLError, OSError, TimeoutError) as error:
            authorize.failure = "execution_verification_unavailable"
            print("Runner execution verification unavailable:", type(error).__name__, flush=True)
            return False

    authorize.failure = None
    return authorize


def terminal_exchange(claim, token):
    frame, after_input = 0, 0

    def exchange(text, *, closed=False):
        nonlocal frame, after_input
        if _stop_requested():
            raise OSError("Local controller stopped")
        frame += bool(text)
        reply = api("/internal/executions/" + claim["job_id"] + "/terminal", token, {
            "claim_token": claim["claim_token"], "frame": frame, "text": text,
            "after_input": after_input, "closed": closed,
        }, timeout=2)
        after_input += len(reply["lines"])
        return reply["lines"]

    return exchange

