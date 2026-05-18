"""Baseline measurement harness for hermes-webui (Step 1, no-tool path)."""
import argparse
import http.client
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

HOST = os.environ.get("HERMES_BASELINE_HOST", "127.0.0.1")
PORT = int(os.environ.get("HERMES_BASELINE_PORT", "8787"))
RESULTS_DIR = Path(os.environ.get(
    "HERMES_BASELINE_RESULTS_DIR",
    str(Path(__file__).parent / "results"),
))
CONTAINER_NAME = os.environ.get("HERMES_BASELINE_CONTAINER", "")


def _conn(timeout: float = 30.0) -> http.client.HTTPConnection:
    return http.client.HTTPConnection(HOST, PORT, timeout=timeout)


def _post_json(path: str, body: dict, timeout: float = 30.0):
    c = _conn(timeout=timeout)
    try:
        data = json.dumps(body).encode()
        c.request("POST", path, body=data,
                  headers={"Content-Type": "application/json",
                           "Content-Length": str(len(data))})
        r = c.getresponse()
        raw = r.read().decode("utf-8", errors="replace")
        try:
            return r.status, (json.loads(raw) if raw else {})
        except Exception:
            return r.status, {"_raw": raw[:500]}
    finally:
        c.close()


def wait_health(deadline_s: int = 60) -> bool:
    start = time.monotonic()
    while time.monotonic() - start < deadline_s:
        try:
            c = _conn(timeout=5)
            c.request("GET", "/health")
            r = c.getresponse()
            body = r.read(1024).decode("utf-8", errors="replace")
            c.close()
            if r.status == 200:
                print(f"[harness] /health OK in {time.monotonic()-start:.1f}s: {body[:120]}",
                      flush=True)
                return True
        except Exception:
            pass
        time.sleep(1.0)
    print(f"[harness] /health did NOT come up within {deadline_s}s",
          file=sys.stderr, flush=True)
    return False


def _extract(obj: dict, *keys) -> str | None:
    for k in keys:
        v = obj.get(k)
        if v:
            return v
    nested = obj.get("session")
    if isinstance(nested, dict):
        for k in keys:
            v = nested.get(k)
            if v:
                return v
    return None


def _new_session(workspace: str = "/workspace") -> str:
    status, obj = _post_json("/api/session/new", {"workspace": workspace})
    if status != 200:
        raise RuntimeError(f"session/new status={status} body={obj}")
    sid = _extract(obj, "session_id", "id", "sid")
    if not sid:
        raise RuntimeError(f"session/new returned no id: {obj}")
    return sid


def _start_chat(session_id: str, message: str = "ping") -> str:
    status, obj = _post_json("/api/chat/start",
                             {"session_id": session_id, "message": message})
    if status != 200:
        raise RuntimeError(f"chat/start status={status} body={obj}")
    stream_id = _extract(obj, "stream_id")
    if not stream_id:
        raise RuntimeError(f"chat/start returned no stream_id: {obj}")
    return stream_id


def _stream_consume(stream_id: str, deadline_s: float = 30.0) -> dict:
    c = _conn(timeout=deadline_s)
    c.connect()
    t0 = time.perf_counter_ns()
    c.request("GET", f"/api/chat/stream?stream_id={stream_id}",
              headers={"Accept": "text/event-stream"})
    r = c.getresponse()
    first_byte = r.read(1)
    t_first = time.perf_counter_ns()
    ttfb_ns = t_first - t0
    env_echo = None
    tokens = 0
    ended = False
    buf = bytearray(first_byte)
    deadline = time.monotonic() + deadline_s
    try:
        while time.monotonic() < deadline:
            chunk = r.read(4096)
            if not chunk:
                break
            buf.extend(chunk)
            while b"\n\n" in buf:
                evt, _, rest = buf.partition(b"\n\n")
                buf = bytearray(rest)
                event_name = None
                data_line = None
                for line in evt.split(b"\n"):
                    if line.startswith(b"event: "):
                        event_name = line[7:].decode("utf-8", errors="replace").strip()
                    elif line.startswith(b"data: "):
                        data_line = line[6:]
                if data_line:
                    try:
                        payload = json.loads(data_line)
                    except Exception:
                        payload = None
                    if isinstance(payload, dict):
                        inner = payload.get("text") if isinstance(payload.get("text"), dict) else payload
                        if inner.get("baseline_env_echo") and env_echo is None:
                            env_echo = inner
                        elif inner.get("baseline_token"):
                            tokens += 1
                if event_name in ("stream_end", "error", "cancel", "done"):
                    ended = True
                    break
            if ended:
                break
    finally:
        c.close()
    total_ns = time.perf_counter_ns() - t0
    return {"ttfb_ns": ttfb_ns, "total_ns": total_ns,
            "env_echo": env_echo, "tokens": tokens, "ended": ended}


def _delete_session(session_id: str) -> None:
    try:
        _post_json("/api/session/delete", {"session_id": session_id}, timeout=5)
    except Exception:
        pass


def _percentile(samples, p):
    if not samples:
        return None
    s = sorted(samples)
    k = max(0, min(len(s) - 1, int(round(p * (len(s) - 1)))))
    return s[k]


def cmd_ttfb(args):
    if not wait_health():
        return 2
    samples_ms = []
    fails = []
    for i in range(args.turns):
        sid = None
        try:
            sid = _new_session()
            stream_id = _start_chat(sid, f"ping-{i}")
            res = _stream_consume(stream_id, deadline_s=15)
            if i >= args.warmup:
                samples_ms.append(res["ttfb_ns"] / 1e6)
        except Exception as e:
            fails.append({"turn": i, "error": repr(e)[:200]})
            if len(fails) <= 5:
                print(f"[ttfb] turn {i} failed: {e!r}", file=sys.stderr, flush=True)
        finally:
            if sid:
                _delete_session(sid)
    out = {
        "workload": "ttfb",
        "turns": args.turns, "warmup": args.warmup,
        "samples_collected": len(samples_ms),
        "samples_failed": len(fails),
        "p50_ms": _percentile(samples_ms, 0.50),
        "p95_ms": _percentile(samples_ms, 0.95),
        "p99_ms": _percentile(samples_ms, 0.99),
        "mean_ms": (statistics.mean(samples_ms) if samples_ms else None),
        "first_5_failures": fails[:5],
    }
    _write(args.out, out)
    return 0 if samples_ms else 1


def cmd_ceiling(args):
    if not wait_health():
        return 2
    ramp = [int(x) for x in args.ramp.split(",")]
    hold = int(args.hold)
    per_step = []
    last_clean = 0
    first_dirty = None
    for n in ramp:
        symptoms = 0
        turns = 0
        examples = []
        lk = threading.Lock()
        deadline = time.monotonic() + hold

        def _loop(_slot):
            nonlocal symptoms, turns
            while time.monotonic() < deadline:
                sid = None
                try:
                    sid = _new_session()
                    exp = {
                        "TERMINAL_CWD": "/workspace",
                        "HERMES_SESSION_KEY": sid,
                        "HERMES_HOME": os.environ.get("HERMES_HOME", "/home/hermeswebui/.hermes"),
                    }
                    stream_id = _start_chat(sid, "ping")
                    res = _stream_consume(stream_id, deadline_s=10)
                    with lk:
                        turns += 1
                        ee = res.get("env_echo") or {}
                        if (ee.get("TERMINAL_CWD") != exp["TERMINAL_CWD"]
                                or ee.get("HERMES_SESSION_KEY") != exp["HERMES_SESSION_KEY"]
                                or ee.get("HERMES_HOME") != exp["HERMES_HOME"]):
                            symptoms += 1
                            if len(examples) < 3:
                                examples.append({"session_id": sid, "expected": exp,
                                                 "observed": ee})
                except Exception:
                    pass
                finally:
                    if sid:
                        _delete_session(sid)

        with ThreadPoolExecutor(max_workers=max(n, 1)) as ex:
            futs = [ex.submit(_loop, slot) for slot in range(n)]
            for f in as_completed(futs):
                f.result()
        step = {"n": n, "hold_seconds": hold, "turns": turns,
                "symptoms": symptoms, "examples": examples}
        per_step.append(step)
        print(f"[ceiling] n={n} turns={turns} symptoms={symptoms}", flush=True)
        if symptoms == 0:
            last_clean = n
        else:
            first_dirty = n
            break
    out = {"workload": "ceiling", "ramp": ramp, "hold_seconds": hold,
           "tolerance": 0, "last_clean_n": last_clean,
           "first_dirty_n": first_dirty, "per_step": per_step}
    _write(args.out, out)
    return 0


def cmd_steady(args):
    if not wait_health():
        return 2
    n = int(args.sessions)
    interval = float(args.interval)
    window = int(args.window)
    warmup = int(args.warmup)
    container = CONTAINER_NAME or _detect_container()
    samples = []
    lk = threading.Lock()
    stop = threading.Event()

    def _stats_loop():
        while not stop.is_set():
            try:
                raw = subprocess.check_output(
                    ["docker", "stats", "--no-stream", "--format", "{{json .}}", container],
                    timeout=5).decode().strip()
                if raw:
                    row = json.loads(raw.split("\n")[0])
                    with lk:
                        samples.append({"t": time.time(), "raw": row})
            except Exception:
                pass
            stop.wait(1.0)

    t_stats = threading.Thread(target=_stats_loop, daemon=True)
    t_stats.start()
    stop_loop = threading.Event()
    total_s = warmup + window

    def _loop(_slot):
        end = time.monotonic() + total_s
        while not stop_loop.is_set() and time.monotonic() < end:
            sid = None
            try:
                sid = _new_session()
                stream_id = _start_chat(sid, "ping")
                _stream_consume(stream_id, deadline_s=10)
            except Exception:
                pass
            finally:
                if sid:
                    _delete_session(sid)
            time.sleep(interval)

    print(f"[steady] running n={n} warmup={warmup}s window={window}s", flush=True)
    with ThreadPoolExecutor(max_workers=n) as ex:
        futs = [ex.submit(_loop, slot) for slot in range(n)]
        time.sleep(warmup)
        with lk:
            samples.clear()
        time.sleep(window)
        stop_loop.set()
        for f in as_completed(futs):
            f.result()
    stop.set()
    mems, cpus = [], []
    for s in samples:
        raw = s.get("raw", {})
        try:
            mems.append(_parse_mem(raw.get("MemUsage", "").split("/")[0].strip()))
        except Exception:
            pass
        try:
            cpus.append(float(raw.get("CPUPerc", "").rstrip("%")))
        except Exception:
            pass
    out = {
        "workload": "steady",
        "n_sessions": n, "interval_seconds": interval,
        "warmup_seconds": warmup, "window_seconds": window,
        "samples": len(samples), "container": container,
        "mem_rss_bytes_mean": (statistics.mean(mems) if mems else None),
        "mem_rss_bytes_p95": _percentile(mems, 0.95),
        "mem_per_session_bytes": (statistics.mean(mems) / n if mems else None),
        "cpu_pct_mean": (statistics.mean(cpus) if cpus else None),
        "cpu_per_session_pct": (statistics.mean(cpus) / n if cpus else None),
        "source": "docker stats (host)",
    }
    _write(args.out, out)
    return 0


def _parse_mem(s):
    s = s.strip()
    for unit, mult in [("TiB", 1024**4), ("GiB", 1024**3), ("MiB", 1024**2),
                        ("KiB", 1024), ("TB", 1000**4), ("GB", 1000**3),
                        ("MB", 1000**2), ("kB", 1000), ("B", 1)]:
        if s.endswith(unit):
            try:
                return int(float(s[:-len(unit)].strip()) * mult)
            except Exception:
                return 0
    try:
        return int(s)
    except Exception:
        return 0


def _detect_container():
    try:
        out = subprocess.check_output(["docker", "ps", "--format", "{{.Names}}"],
                                      timeout=5).decode().strip().split("\n")
        for name in out:
            if "hermes-webui" in name:
                return name
    except Exception:
        pass
    return "hermes-webui-hermes-webui-1"


def cmd_compile(args):
    sha = args.commit_sha
    ttfb = _read_or_none(RESULTS_DIR / "ttfb.json")
    ceiling = _read_or_none(RESULTS_DIR / "ceiling.json")
    steady = _read_or_none(RESULTS_DIR / "steady.json")
    out = {
        "schema_version": 1,
        "commit_sha": sha,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "topology": {"compose_file": "docker-compose.yml",
                     "override_file": "tests/baseline/docker/compose.baseline.override.yml",
                     "containers": 1},
        "environment": {"kernel": _safe_cmd(["uname", "-r"]),
                        "docker_version": _safe_cmd(["docker", "--version"]),
                        "host_cpu_count": os.cpu_count()},
        "mock": {"module": "tests.baseline.mock_adapter:MockAIAgent",
                 "token_count": int(os.environ.get("HERMES_BASELINE_TOKEN_COUNT", "64")),
                 "first_token_delay_ms": float(os.environ.get("HERMES_BASELINE_FIRST_TOKEN_MS", "5")),
                 "inter_token_delay_ms": float(os.environ.get("HERMES_BASELINE_INTER_TOKEN_MS", "8"))},
        "scope_caveat": ("WebUI HTTP+SSE+queue overhead, no-tool path. "
                         "Tool routing, approval injection, journaling, "
                         "and real agent throughput are out of scope."),
        "results": {"ttfb": ttfb, "ceiling_195": ceiling, "steady_state": steady},
    }
    Path(args.out + ".json").write_text(json.dumps(out, indent=2, default=str))
    Path(args.out + ".md").write_text(_render_md(out))
    print(f"[compile] wrote {args.out}.json and {args.out}.md", flush=True)
    return 0


def _render_md(rep):
    ttfb = rep["results"].get("ttfb") or {}
    ceiling = rep["results"].get("ceiling_195") or {}
    steady = rep["results"].get("steady_state") or {}
    return (
        f"# Baseline — {rep['commit_sha']}\n\n"
        f"**Captured**: {rep['captured_at_utc']}\n"
        f"**Topology**: {rep['topology']['compose_file']} + override\n"
        f"**Scope caveat**: {rep['scope_caveat']}\n\n"
        f"## TTFB (no-tool path)\n"
        f"- p50: {ttfb.get('p50_ms')} ms\n"
        f"- p95: {ttfb.get('p95_ms')} ms\n"
        f"- p99: {ttfb.get('p99_ms')} ms\n"
        f"- samples collected: {ttfb.get('samples_collected')}\n"
        f"- samples failed: {ttfb.get('samples_failed')}\n\n"
        f"## #195 concurrent-session ceiling\n"
        f"- last clean N: {ceiling.get('last_clean_n')}\n"
        f"- first dirty N: {ceiling.get('first_dirty_n')}\n"
        f"- ramp: {ceiling.get('ramp')}\n\n"
        f"## Steady-state ({steady.get('n_sessions')} sessions × {steady.get('window_seconds')}s)\n"
        f"- mem RSS mean (bytes): {steady.get('mem_rss_bytes_mean')}\n"
        f"- mem per session (bytes): {steady.get('mem_per_session_bytes')}\n"
        f"- CPU mean (%): {steady.get('cpu_pct_mean')}\n"
        f"- CPU per session (%): {steady.get('cpu_per_session_pct')}\n\n"
        f"## Environment\n"
        f"- kernel: {rep['environment']['kernel']}\n"
        f"- docker: {rep['environment']['docker_version']}\n"
        f"- host CPUs: {rep['environment']['host_cpu_count']}\n\n"
        f"## Mock\n"
        f"- module: {rep['mock']['module']}\n"
        f"- token_count: {rep['mock']['token_count']}\n"
        f"- first_token_delay_ms: {rep['mock']['first_token_delay_ms']}\n"
        f"- inter_token_delay_ms: {rep['mock']['inter_token_delay_ms']}\n"
    )


def _safe_cmd(cmd):
    try:
        return subprocess.check_output(cmd, timeout=5).decode().strip()
    except Exception:
        return "?"


def _read_or_none(p):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def _write(path_str, data):
    p = Path(path_str)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, default=str))
    print(f"[harness] wrote {p}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("wait-health"); sp.add_argument("--deadline", type=int, default=60)
    sp = sub.add_parser("ttfb"); sp.add_argument("--turns", type=int, default=300); sp.add_argument("--warmup", type=int, default=50); sp.add_argument("--out", required=True)
    sp = sub.add_parser("ceiling"); sp.add_argument("--ramp", default="1,2,4,8,16,32,64"); sp.add_argument("--hold", type=int, default=60); sp.add_argument("--out", required=True)
    sp = sub.add_parser("steady"); sp.add_argument("--sessions", type=int, default=8); sp.add_argument("--interval", type=float, default=2.0); sp.add_argument("--warmup", type=int, default=30); sp.add_argument("--window", type=int, default=300); sp.add_argument("--out", required=True)
    sp = sub.add_parser("compile"); sp.add_argument("--commit-sha", required=True); sp.add_argument("--out", required=True)
    args = ap.parse_args()
    if args.cmd == "wait-health":
        return 0 if wait_health(args.deadline) else 2
    return {"ttfb": cmd_ttfb, "ceiling": cmd_ceiling,
            "steady": cmd_steady, "compile": cmd_compile}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
