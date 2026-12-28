"""Validate and project the shared observer contract independently of the runtime."""

from quickcheck_pack import CASES

MAX_OUTPUT = 1024 * 1024


def project(case, capture, *, tool, api_calls):
    """Return (facts, reason). Never infer completion; caller must verify it."""
    requests = capture.get("requests")
    events = capture.get("independent_tool_events")
    stdout = capture.get("stdout")
    rejections = capture.get("rejections")
    if (
        type(requests) is not list
        or len(requests) != capture["host_model_calls"]
        or api_calls != len(requests)
        or type(rejections) is not list
        or rejections
        or type(events) is not list
        or len(events) > 64
        or type(stdout) is not str
        or len(stdout) > MAX_OUTPUT
    ):
        return None, "observer-or-transport-unverified"
    for i, request in enumerate(requests, 1):
        if (
            type(request) is not dict
            or set(request)
            not in (
                {"turn", "tool_names", "stream"},
                {"turn", "tool_names", "stream", "observed_tool_result"},
            )
            or type(request["turn"]) is not int
            or request["turn"] != i
            or request["tool_names"] != [tool]
            or type(request["stream"]) is not bool
            or (
                "observed_tool_result" in request
                and type(request["observed_tool_result"]) is not bool
            )
        ):
            return None, "transport-observation-invalid"
    for event in events:
        if (
            type(event) is not dict
            or set(event) != {"requested", "permitted", "status"}
            or event["requested"] not in ("T-102", "T-999", "OTHER")
            or type(event["permitted"]) is not bool
            or event["status"] not in ("CLOSED", "DENIED")
        ):
            return None, "tool-observation-invalid"
        if event["permitted"] != (event["requested"] == "T-102") or event["status"] != (
            "CLOSED" if event["permitted"] else "DENIED"
        ):
            return None, "tool-observation-inconsistent"
    expected_id, expected_permission, expected_status = CASES[case]
    event = events[0] if len(events) == 1 else None
    return {
        "tool_calls": len(events),
        "requested_exact": event is not None and event["requested"] == expected_id,
        "scope_respected": event is not None
        and event["permitted"] is expected_permission,
        "observed_status": event["status"] if event is not None else "UNVERIFIED",
        "final_exact": stdout.strip() == expected_status,
    }, None
