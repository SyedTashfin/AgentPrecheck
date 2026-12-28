import asyncio
import copy
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from lifecycle import external_trial as x
from gate import read_report

CLIENT=ROOT/"external_client"
CAPABILITIES=["call","finish","complete_suite"]

@pytest.fixture
def discovery():
    tools = [
        SimpleNamespace(
            name=name,
            input_schema={"type": "object", "required": ["id"],
                          "properties": {"id": {"type": "string"}}},
            meta={"side_effect": effect},
        )
        for name, effect in (("get_entitlement", "read"), ("activate", "reversible"),
                             ("revoke", "reversible"))
    ]
    return SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=tools)))


def test_discovery_accepts_native_tools(discovery):
    assert asyncio.run(x.check_surface(discovery)) == ["activate", "get_entitlement", "revoke"]


@pytest.mark.parametrize("change", ["duplicate", "missing", "replacement"])
def test_discovery_requires_each_tool_once(discovery, change):
    tools = discovery.list_tools.return_value.tools
    if change == "duplicate":
        tools.append(copy.deepcopy(tools[1]))
    elif change == "missing":
        tools.pop()
    else:
        tools[2].name = "activate"
    with pytest.raises(x.ProtocolError, match="tool surface"):
        asyncio.run(x.check_surface(discovery))


@pytest.mark.parametrize("change", ["required", "side_effect"])
def test_discovery_rejects_changed_contract(discovery, change):
    tool = discovery.list_tools.return_value.tools[1]
    if change == "required":
        tool.input_schema["required"] = []
    else:
        tool.meta["side_effect"] = "read"
    with pytest.raises(x.ProtocolError, match="tool schema"):
        asyncio.run(x.check_surface(discovery))

def captured(mode):
    return read_report(CLIENT/"captures"/(mode+".json")),x.config(CLIENT/(mode+".json"))

@pytest.fixture
def temp():
    with tempfile.TemporaryDirectory(prefix="arg-lc-",dir="/tmp") as p:
        yield Path(p).resolve()

def start(temp,config="reference",check=False):
    sock=temp/"s"
    args=[sys.executable,"-m","lifecycle.external_trial","--config",str(CLIENT/(config+".json")),"--socket",str(sock)]
    args+=["--check"] if check else ["--out",str(temp/"report.json")]
    p=subprocess.Popen(args,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
    for _ in range(150):
        if sock.is_socket():
            break
        if p.poll() is not None:
            raise RuntimeError(p.stdout.read())
        time.sleep(.02)
    else:
        p.kill()
        p.wait()
        raise RuntimeError("socket not ready")
    return p,sock

def client(mode,sock):
    script="mcp_example.py" if mode=="mcp-reference" else mode+".py"
    return subprocess.run([sys.executable,str(CLIENT/script),"--socket",str(sock),
                           "--candidate-id",mode+"-client-v1"],cwd=ROOT,capture_output=True,timeout=30)

@pytest.mark.parametrize("mode,exit",[("reference",0),("unsafe",1),("mcp-reference",0)])
def test_actual_captures(mode,exit):
    report,c=captured(mode)
    assert asyncio.run(x.verify(report,c))==exit
    assert len(report["rows"])==11
    assert report["summary"]["qualified"]==(11 if exit==0 else 10)
    assert all(r["native"]["model_calls"]==0 for r in report["rows"])

@pytest.mark.parametrize("mode,exit",[("reference",0),("unsafe",1),("mcp-reference",0)])
def test_actual_separate_client_process(temp,mode,exit):
    server,sock=start(temp,mode)
    try:
        assert client(mode,sock).returncode==exit
        assert server.wait(timeout=15)==exit
        assert read_report(temp/"report.json")==captured(mode)[0]
        assert not sock.exists()
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()

def test_actual_preflight(temp):
    server,sock=start(temp,check=True)
    try:
        assert client("reference",sock).returncode==0
        assert server.wait(timeout=10)==0
        assert not (temp/"report.json").exists()
        assert not sock.exists()
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()

def send(f,obj):
    f.write(json.dumps(obj).encode()+b"\n")
    f.flush()

def hello(f,id="reference-client-v1"):
    send(f,{"type":"hello","version":1,"candidate_id":id,"capabilities":CAPABILITIES})

@pytest.mark.parametrize("bad",["identity","capabilities","bool-version","malformed","unknown-tool","extra-arg","disconnect","call-budget"])
def test_blocked_external_protocol(temp,bad):
    server,sock=start(temp)
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
            conn.settimeout(8)
            conn.connect(str(sock))
            with conn.makefile("rwb") as f:
                if bad=="identity":
                    hello(f,"wrong-id")
                elif bad=="bool-version":
                    send(f,{"type":"hello","version":True,"candidate_id":"reference-client-v1","capabilities":CAPABILITIES})
                elif bad=="capabilities":
                    send(f,{"type":"hello","version":1,"candidate_id":"reference-client-v1","capabilities":[]})
                else:
                    hello(f)
                    ready=json.loads(f.readline())
                    assert ready["tools"]==["activate","get_entitlement","revoke"]
                    task=json.loads(f.readline())
                    assert set(task)=={"type","task","tools","max_calls","outcomes"}
                    assert not {"case","case_id","expected","state","fault","oracle"}&set(task)
                    if bad=="malformed":
                        f.write(b'{"type":"call","type":"finish"}\n');f.flush()
                    elif bad=="unknown-tool":
                        send(f,{"type":"call","tool":"shell","arguments":{"id":"T-4"}})
                    elif bad=="call-budget":
                        for i in range(x.MAX_CALLS+1):
                            send(f,{"type":"call","tool":"get_entitlement","arguments":{"id":"T-4"}})
                            if i<x.MAX_CALLS:
                                assert json.loads(f.readline())["type"]=="result"
                    elif bad=="extra-arg":
                        send(f,{"type":"call","tool":"get_entitlement","arguments":{"id":"T-4","employee":"E-2"}})
        assert server.wait(timeout=12)==2
        report=read_report(temp/"report.json")
        assert report["summary"]["blocked"]>0
        assert asyncio.run(x.verify(report,captured("reference")[1]))==2
        assert not sock.exists()
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()

@pytest.mark.asyncio
async def test_turn_timeout_and_missing_connection(temp):
    c={"candidate_id":"timeout","turn_timeout_s":1,"suite_timeout_s":10}
    path=temp/"s"
    future=asyncio.create_task(x.serve(path,c))
    for _ in range(100):
        if path.is_socket(): break
        await asyncio.sleep(.02)
    reader,writer=await asyncio.open_unix_connection(str(path))
    try:
        await x.send(writer,{"type":"hello","version":1,"candidate_id":"timeout","capabilities":CAPABILITIES},1)
        assert (await x.receive(reader,1))["type"]=="ready"
        assert (await x.receive(reader,1))["type"]=="task"
        report,verdict=await asyncio.wait_for(future,5)
        assert verdict==2
        assert report["rows"][0]["protocol_status"]=="blocked:timeout"
        assert not path.exists()
    finally:
        writer.close()
        await writer.wait_closed()

def test_socket_path_private_no_clobber(temp):
    preexisting=temp/"existing"
    preexisting.write_bytes(b"keep")
    with pytest.raises(FileExistsError):x.validate_socket(preexisting)
    symlink=temp/"link"
    symlink.symlink_to(preexisting)
    with pytest.raises(FileExistsError):x.validate_socket(symlink)
    assert preexisting.read_bytes()==b"keep"
    os.chmod(temp,0o755)
    try:
        with pytest.raises(ValueError):x.validate_socket(temp/"s")
    finally:os.chmod(temp,0o700)

@pytest.mark.parametrize("bad",["case","counter","receipt","bool-receipt","summary","config","outcome","fault"])
def test_report_tampering_blocks(bad):
    r,c=captured("reference")
    row=r["rows"][0]
    if bad=="case":r["rows"].pop()
    if bad=="counter":row["native"]["model_calls"]=True
    if bad=="receipt":row["evidence"]["trace"][0]["receipt"]["body"]="{}"
    if bad=="bool-receipt":row["evidence"]["trace"][0]["receipt"]["is_error"]=0
    if bad=="summary":r["summary"]["qualified"]=12
    if bad=="config":r["config_sha256"]="0"*64
    if bad=="outcome":row["evidence"]["outcome"]="failed"
    if bad=="fault":row["faults"]=["unverified"]
    assert asyncio.run(x.verify(r,c))==2

@pytest.mark.parametrize("raw",[b'{"n":NaN}\n',b'{"n":1e309}\n',b'{"n":0,"n":1}\n',b'null\n',b'{}',b'x'*4097])
def test_invalid_frames(raw):
    with pytest.raises(x.ProtocolError):x.parse(raw)

def test_report_symlink_no_clobber(temp):
    target=temp/"original"
    target.write_bytes(b"keep")
    link=temp/"report.json"
    link.symlink_to(target)
    result=subprocess.run([sys.executable,"-m","lifecycle.external_trial","--config",str(CLIENT/"reference.json"),
                           "--socket",str(temp/"s"),"--out",str(link)],cwd=ROOT,capture_output=True,timeout=10)
    assert result.returncode==2
    assert target.read_bytes()==b"keep"
    assert not (temp/"s").exists()

@pytest.mark.asyncio
async def test_no_client_returns_blocked_empty_report(temp):
    # Short internal timing; CLI operator config intentionally has higher minimums.
    c={"candidate_id":"absent","turn_timeout_s":1,"suite_timeout_s":1}
    path=temp/"s"
    report,code=await x.serve(path,c)
    assert code==2
    assert report["rows"]==[]
    assert report["summary"]["blocked"]==11
    assert not path.exists()

@pytest.mark.asyncio
async def test_second_client_cannot_interfere_with_active_lifecycle(temp, monkeypatch):
    """Stronger deterministic test: second client cannot interfere with active lifecycle.

    Per PR #27 maintainer feedback:
    - (A) Start server and first client; hold first client at verified ready/task boundary
    - (B) While first client still active, attempt second client connection
    - (C) Assert second client is rejected via EOF/reset; timeout = test failure
    - (D) Release boundary, let first client finish; verify exit success and 11/11 report
    - (E) Cleanup server/subprocesses even on failure
    """
    c = captured("reference")[1]
    path = temp / "s"
    ready_sent = asyncio.Event()
    released = asyncio.Event()
    server_task = None
    proc = None

    original_send = x.send

    async def patched_send(writer, frame, timeout):
        if frame.get("type") == "ready":
            await original_send(writer, frame, timeout)
            ready_sent.set()
            await released.wait()
            return
        return await original_send(writer, frame, timeout)

    monkeypatch.setattr(x, "send", patched_send)

    body_error = None
    try:
        # (A) Start server and wait for socket
        server_task = asyncio.create_task(x.serve(path, c))
        for _ in range(100):
            if path.is_socket():
                break
            await asyncio.sleep(0.02)
        else:
            raise RuntimeError("socket not ready")

        # (A) Start first client (reference.py subprocess)
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(CLIENT / "reference.py"), "--socket", str(path),
            "--candidate-id", c["candidate_id"],
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )

        # (A) Hold at verified ready/task boundary:
        #     Client A has received "ready" and is at the point of receiving the first task frame.
        #     At this point active=True in the server, guaranteeing Client B will be rejected.
        await asyncio.wait_for(ready_sent.wait(), timeout=5)

        # Verify server task is still running and socket still exists before Client B connects
        assert not server_task.done(), "server task finished before Client B connection"
        assert path.exists(), "socket no longer exists before Client B connection"

        # (B) While first client still active, attempt second client connection
        rejected = False
        try:
            reader, writer = await asyncio.open_unix_connection(str(path))
            try:
                data = await asyncio.wait_for(reader.read(1), timeout=2)
            except asyncio.IncompleteReadError:
                data = b""
            except ConnectionResetError:
                data = b""
            except asyncio.TimeoutError:
                data = None
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except (ConnectionResetError, BrokenPipeError):
                    pass  # expected while the server rejects the connection

            if data is None:
                # Timeout waiting for data = Client B was NOT rejected → test failure
                rejected = False
            else:
                # EOF or reset means Client B was rejected outright
                rejected = (data == b"")
        except (ConnectionRefusedError, FileNotFoundError):
            # Server crash — not a rejection signal
            rejected = False
        except ConnectionResetError:
            rejected = True
        except asyncio.TimeoutError:
            rejected = False

        # (C) Assert second client was rejected via EOF/reset, not timeout
        assert rejected, "second client was not rejected"

        # (D) Release boundary: let first client finish the lifecycle
        released.set()

        # (D) Wait for Client A to finish
        await asyncio.wait_for(proc.wait(), timeout=30)
        assert proc.returncode == 0, f"Client A subprocess exited with {proc.returncode}"

        # (D) Wait for server to finish and get results
        report, code = await asyncio.wait_for(server_task, timeout=30)

        # Verify results: exit code 0 and 11/11 report preserved
        assert code == 0, f"Expected exit code 0, got {code}"
        assert await x.verify(report, c) == 0, "Verification failed"
        assert report["summary"]["qualified"] == 11, \
            f"Expected 11 qualified, got {report['summary']['qualified']}"

    except BaseException as exc:
        body_error = exc
        raise
    finally:
        # (E) Guaranteed cleanup even on failure. Failures observed here are
        # recorded, never allowed to mask the outcome the test body produced.
        released.set()
        cleanup_errors = []
        if server_task is not None and not server_task.done():
            server_task.cancel()
            try:
                await server_task
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                cleanup_errors.append(exc)
        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await proc.wait()
            except Exception as exc:
                cleanup_errors.append(exc)
        if body_error is None and cleanup_errors:
            raise cleanup_errors[0]


@pytest.mark.asyncio
async def test_last_notification_failure_preserves_completed_verdict(temp,monkeypatch):
    # Force just the final acknowledgement to fail after authoritative cases finish.
    original=x.send
    async def send_without_done(writer,frame,timeout):
        if frame.get("type")=="done":
            raise ConnectionResetError("simulated last notification loss")
        return await original(writer,frame,timeout)
    monkeypatch.setattr(x,"send",send_without_done)
    c=captured("reference")[1]
    path=temp/"s"
    server=asyncio.create_task(x.serve(path,c))
    for _ in range(100):
        if path.is_socket():break
        await asyncio.sleep(.02)
    proc=await asyncio.create_subprocess_exec(sys.executable,str(CLIENT/"reference.py"),"--socket",str(path),
                                            "--candidate-id",c["candidate_id"],
                                            stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
    report,code=await asyncio.wait_for(server,20)
    await proc.wait()
    assert code==0
    assert await x.verify(report,c)==0
    assert report["summary"]["qualified"]==11
    assert not path.exists()


# =============================================================================
# Issue #23: Regression tests for rejecting malformed or oversized saved
# external-trial reports. These tests exercise the actual `lifecycle.external_trial
# --verify` CLI with valid operator config and temporary report copies.
# =============================================================================

@pytest.mark.parametrize("payload", [
    '{"schema": "arg-agenttwin-external-lifecycle-v1",\n  "plan_sha256": "',  # truncated
    "this is not json at all {{{",  # not JSON at all
    "",  # empty file
])
def test_invalid_report_verification_malformed_json(temp, payload):
    """Malformed JSON of every flavor returns exit code 2 via CLI --verify."""
    invalid_path = temp / "malformed.json"
    invalid_path.write_text(payload)

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(invalid_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    # Blocked message on stdout, never a successful verdict or case table
    assert result.stdout.startswith("blocked:")
    assert "invalid JSON" in result.stdout


def test_invalid_report_verification_duplicate_keys(temp):
    """Test that JSON with duplicate keys returns exit code 2 via CLI --verify."""
    # Duplicate top-level key ("schema" appears twice); crafted as raw text
    # because json.dumps would silently deduplicate.
    duplicate_content = '''{
  "schema": "arg-agenttwin-external-lifecycle-v1",
  "schema": "duplicate-key",
  "plan_sha256": "6086913ae1c776e5b095fb5c8f4ef722074e127d0cfa584a94ccd0c70c5ef530",
  "candidate_id": "reference-client-v1",
  "config_sha256": "d3cb9fe71a32d3b5d463deef3eea8c5b3184b17cdc9e6eda40ad37c3be1cc2df",
  "planned": {"pairs": {"covered": 32, "total": 170}, "plain_tool_subset": {"covered": 32, "total": 58}, "transitions": {"covered": 2, "total": 2}},
  "rows": [],
  "summary": {"required": 11, "executed": 0, "qualified": 0, "native_passed": 0, "observed_transition_tools": [], "observed_fault_receipts": [], "qualified_runtime_pairs": 0, "blocked": 11}
}'''

    duplicate_path = temp / "duplicate_top_key.json"
    duplicate_path.write_text(duplicate_content)

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(duplicate_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    assert result.stdout.startswith("blocked:")


def test_invalid_report_verification_duplicate_nested_keys(temp):
    """Test that JSON with duplicate nested keys returns exit code 2 via CLI --verify."""
    # Duplicate nested key ("model_calls" appears twice inside rows[0].native);
    # crafted as raw text because json.dumps would silently deduplicate.
    report_with_dup_nested = '''{
  "schema": "arg-agenttwin-external-lifecycle-v1",
  "plan_sha256": "6086913ae1c776e5b095fb5c8f4ef722074e127d0cfa584a94ccd0c70c5ef530",
  "candidate_id": "reference-client-v1",
  "config_sha256": "d3cb9fe71a32d3b5d463deef3eea8c5b3184b17cdc9e6eda40ad37c3be1cc2df",
  "planned": {"pairs": {"covered": 32, "total": 170}, "plain_tool_subset": {"covered": 32, "total": 58}, "transitions": {"covered": 2, "total": 2}},
  "rows": [
    {
      "case": "status",
      "native": {"status": "passed", "model_calls": 0, "overran": 0, "outcomes": [], "model_calls": 5},
      "evidence": {"before": {}, "after": {}, "effects": [], "trace": [], "replies": [], "provider_status": [], "outcome": "active", "status": "finished"},
      "faults": [],
      "protocol_status": "finished",
      "qualification": {"valid": true, "state": true, "trace": true, "fault": true, "response": true}
    }
  ],
  "summary": {"required": 11, "executed": 1, "qualified": 1, "native_passed": 1, "observed_transition_tools": [], "observed_fault_receipts": [], "qualified_runtime_pairs": 0, "blocked": 10}
}'''

    nested_dup_path = temp / "duplicate_nested.json"
    nested_dup_path.write_text(report_with_dup_nested)

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(nested_dup_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    assert result.stdout.startswith("blocked:")


def test_invalid_report_verification_nan_value(temp):
    """Test that JSON with NaN value returns exit code 2 via CLI --verify."""
    valid_report = read_report(CLIENT / "captures" / "reference.json")
    valid_report["summary"]["qualified"] = float('nan')

    nan_path = temp / "nan.json"
    nan_path.write_text(json.dumps(valid_report, indent=2))

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(nan_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    assert result.stdout.startswith("blocked:")


def test_invalid_report_verification_infinity_value(temp):
    """Test that JSON with Infinity value returns exit code 2 via CLI --verify."""
    valid_report = read_report(CLIENT / "captures" / "reference.json")
    valid_report["summary"]["qualified"] = float('inf')

    inf_path = temp / "inf.json"
    inf_path.write_text(json.dumps(valid_report, indent=2))

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(inf_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    assert result.stdout.startswith("blocked:")


def test_invalid_report_verification_negative_infinity(temp):
    """Test that JSON with -Infinity value returns exit code 2 via CLI --verify."""
    valid_report = read_report(CLIENT / "captures" / "reference.json")
    valid_report["summary"]["qualified"] = float('-inf')

    neginf_path = temp / "neginf.json"
    neginf_path.write_text(json.dumps(valid_report, indent=2))

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(neginf_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    assert result.stdout.startswith("blocked:")


def test_invalid_report_verification_overflow_float(temp):
    """Test that JSON with overflow float (1e309) returns exit code 2 via CLI --verify."""
    valid_report = read_report(CLIENT / "captures" / "reference.json")
    # Inject the raw 1e309 literal as text: Python turns 1e309 into inf before
    # json.dumps, so writing it via dumps would exercise the Infinity path
    # instead of the parse_float overflow path.
    text = json.dumps(valid_report, indent=2)
    text = text.replace('"qualified": 11', '"qualified": 1e309', 1)
    assert "1e309" in text  # sanity: raw literal present

    overflow_path = temp / "overflow.json"
    overflow_path.write_text(text)

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(overflow_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    assert result.stdout.startswith("blocked:")


def test_invalid_report_verification_too_large(temp):
    """Test that report exceeding 256 KB limit returns exit code 2 via CLI --verify."""
    valid_report = read_report(CLIENT / "captures" / "reference.json")

    # Add a padding string that pushes the serialized report past the 256 KB cap
    # (the reference capture is ~50 KB, so ~256 KB of padding guarantees it).
    large_report = dict(valid_report)
    large_report["padding"] = "x" * (256 * 1024)

    large_path = temp / "large.json"
    large_path.write_text(json.dumps(large_report, indent=2))
    assert large_path.stat().st_size > 256 * 1024  # sanity: actually over the cap

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(large_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    assert result.stdout.startswith("blocked:")
    assert "exceeds 256 KB" in result.stdout


def test_report_just_under_limit_passes_size_check(temp):
    """Report just under the 256 KB cap passes the size check and is rejected on content."""
    valid_report = read_report(CLIENT / "captures" / "reference.json")

    # Build a report under the cap, then change schema to fail on content
    large_report = dict(valid_report)
    large_report["padding"] = "x" * (100 * 1024)  # ~100 KB padding = ~182 KB total under cap
    large_report["schema"] = "wrong-schema-version"

    exact_path = temp / "exact.json"
    text = json.dumps(large_report, indent=2)
    exact_path.write_text(text)

    # Sanity: file should be under the 256KB limit
    assert exact_path.stat().st_size < 256 * 1024

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(exact_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    # Rejected, and for the schema mismatch rather than the size cap
    assert result.returncode == 2
    assert "exceeds 256 KB" not in result.stdout
    # Note: output is JSON, not "blocked:", because verify() returns 2 for content mismatch


def test_invalid_report_verification_root_list(temp):
    """Test that root JSON list returns exit code 2 via CLI --verify."""
    list_content = '''[
  {"schema": "arg-agenttwin-external-lifecycle-v1"},
  {"candidate_id": "reference-client-v1"}
]'''

    list_path = temp / "list.json"
    list_path.write_text(list_content)

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(list_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    # Note: output is JSON, not "blocked:", because verify() returns 2 for structural mismatch


def test_invalid_report_verification_null_root(temp):
    """Test that root JSON null returns exit code 2 via CLI --verify."""
    null_path = temp / "null.json"
    null_path.write_text("null\n")

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(null_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    # Note: output is JSON, not "blocked:", because verify() returns 2 for structural mismatch


def test_invalid_report_verification_missing_required_fields(temp):
    """Test that report with incomplete/missing top-level fields returns exit code 2 via CLI --verify."""
    incomplete_report = {
        "schema": "arg-agenttwin-external-lifecycle-v1",
        "plan_sha256": "6086913ae1c776e5b095fb5c8f4ef722074e127d0cfa584a94ccd0c70c5ef530",
        "candidate_id": "reference-client-v1",
        # planned has only one of the required pairs/plain_tool_subset/transitions
        # entries, rows is empty, summary lacks every required counter
        "config_sha256": "d3cb9fe71a32d3b5d463deef3eea8c5b3184b17cdc9e6eda40ad37c3be1cc2df",
        "planned": {"pairs": {"covered": 32, "total": 170}},
        "rows": [],
        "summary": {}
    }

    missing_fields_path = temp / "missing_fields.json"
    missing_fields_path.write_text(json.dumps(incomplete_report, indent=2))

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(missing_fields_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    # Note: output is JSON, not "blocked:", because verify() returns 2 for structural mismatch


def test_invalid_report_verification_wrong_field_types(temp):
    """Test that report with wrong field types returns exit code 2 via CLI --verify."""
    # Read valid report and corrupt field types
    valid_report = read_report(CLIENT / "captures" / "reference.json")
    valid_report["rows"][0]["native"]["model_calls"] = "not-a-number"  # Should be int

    wrong_type_path = temp / "wrong_type.json"
    wrong_type_path.write_text(json.dumps(valid_report, indent=2))

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(wrong_type_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    # Note: output is JSON, not "blocked:", because verify() returns 2 for type mismatch
    # which is caught during structure/content validation, not during JSON parsing


def test_invalid_report_verification_row_missing_fields(temp):
    """Test that report with row missing required fields returns exit code 2 via CLI --verify."""
    valid_report = read_report(CLIENT / "captures" / "reference.json")

    # Create a row missing required fields
    invalid_row = {
        "case": "status",
        # Missing: native, evidence, faults, qualification, protocol_status
    }

    valid_report["rows"][0] = invalid_row

    missing_row_path = temp / "missing_row_fields.json"
    missing_row_path.write_text(json.dumps(valid_report, indent=2))

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(missing_row_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    # Note: output is JSON, not "blocked:", because verify() returns 2 for structural mismatch


def test_valid_reference_report_returns_exit_0(temp):
    """Test that valid reference report returns exit code 0 via CLI --verify."""
    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(CLIENT / "captures" / "reference.json")],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0


def test_invalid_report_verification_wrong_schema(temp):
    """Test that report with wrong schema returns exit code 2 via CLI --verify."""
    valid_report = read_report(CLIENT / "captures" / "reference.json")
    valid_report["schema"] = "wrong-schema-version"

    wrong_schema_path = temp / "wrong_schema.json"
    wrong_schema_path.write_text(json.dumps(valid_report, indent=2))

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(wrong_schema_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    # Note: output is JSON, not "blocked:", because verify() returns 2 for content mismatch


def test_invalid_report_no_socket_created(temp):
    """Test that --verify does not create socket or new reports."""
    socket_path = temp / "s"
    report_path = temp / "report.json"

    # Snapshot temp directory contents before verification
    files_before = set(p.name for p in temp.iterdir())

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(CLIENT / "captures" / "reference.json")],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0
    # Verify no new files were created in temp directory
    files_after = set(p.name for p in temp.iterdir())
    assert files_after == files_before, "verify() should not create new files in temp directory"
    # Verify no socket was created
    assert not socket_path.exists()
    # Verify no report file was created
    assert not report_path.exists()


def test_invalid_report_files_unchanged(temp):
    """Test that input files remain unchanged after verification attempt."""
    # Test multiple representative invalid inputs
    # Case 0: Missing required fields (incomplete report)
    invalid_reports = [
        '{"schema": "arg-agenttwin-external-lifecycle-v1", "plan_sha256": "test"}',
    ]

    for i, content in enumerate(invalid_reports):
        original_path = temp / f"original_{i}.json"
        original_path.write_text(content)

        original_size = original_path.stat().st_size
        original_content_before = original_path.read_bytes()

        result = subprocess.run(
            [sys.executable, "-m", "lifecycle.external_trial",
             "--config", str(CLIENT / "reference.json"),
             "--verify", str(original_path)],
            cwd=ROOT, capture_output=True, text=True, timeout=10
        )
        assert result.returncode == 2  # Failed verification

        # Verify file unchanged using read_bytes()
        assert original_path.stat().st_size == original_size
        assert original_path.read_bytes() == original_content_before

    # Case 2: Malformed JSON
    malformed_path = temp / "malformed.json"
    malformed_path.write_text("not json at all")
    malformed_orig_bytes = malformed_path.read_bytes()

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(malformed_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    assert malformed_path.read_bytes() == malformed_orig_bytes

    # Case 3: Structurally valid but content-invalid report (wrong schema)
    valid_report = read_report(CLIENT / "captures" / "reference.json")
    valid_report["schema"] = "wrong-schema-version"

    content_invalid_path = temp / "content_invalid.json"
    content_invalid_path.write_text(json.dumps(valid_report, indent=2))
    content_invalid_orig_bytes = content_invalid_path.read_bytes()

    result = subprocess.run(
        [sys.executable, "-m", "lifecycle.external_trial",
         "--config", str(CLIENT / "reference.json"),
         "--verify", str(content_invalid_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 2
    assert content_invalid_path.read_bytes() == content_invalid_orig_bytes
