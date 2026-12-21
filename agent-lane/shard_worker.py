#!/usr/bin/env python3
"""GitHub Actions lane shard worker — standalone, stdlib only, $0, no secrets.

Runs on a GitHub Actions runner (or locally for simulation). Reads one task
shard JSON, executes each task in its OWN subprocess (bounded concurrency),
writes a result bundle JSON with per-task pid + start/end timestamps so the
coordinator can prove how many workers truly overlapped in time.

Safety: critical actions are DENIED here as well as at shard build time.
No network, no secrets, no file writes outside the result bundle path.
Results are UNTRUSTED until the local independent verifier recomputes them.
"""
import argparse, ast, hashlib, json, math, operator, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

CRITICAL = {"send", "publish", "spend", "charge", "live_trade", "download",
            "delete", "pay", "deploy_production", "deploy", "post", "trade"}
SAFE_TOOLS = {"calc", "text_stats", "hash_text", "checklist"}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
       ast.USub: operator.neg, ast.UAdd: operator.pos}

def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)

def sha(obj):
    return hashlib.sha256(canon(obj).encode()).hexdigest()

def calc(expr):
    tree = ast.parse(str(expr), mode="eval")
    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            if isinstance(n.op, ast.Pow) and abs(ev(n.right)) > 12:
                raise ValueError("exponent cap")
            return OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS: return OPS[type(n.op)](ev(n.operand))
        raise ValueError("only arithmetic allowed")
    out = ev(tree)
    if not math.isfinite(out): raise ValueError("non-finite result")
    return out

def text_stats(text):
    text = str(text or ""); words = re.findall(r"[A-Za-z0-9']+", text)
    sents = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    return {"chars": len(text), "words": len(words), "sentences": len(sents),
            "avg_word_len": round(sum(len(w) for w in words) / len(words), 2) if words else 0,
            "unique_words": len({w.lower() for w in words})}

def run_tool(tool, args):
    if tool in CRITICAL:
        raise PermissionError(f"DENY critical action {tool!r} without signed Boss approval")
    if tool not in SAFE_TOOLS:
        raise PermissionError(f"DENY tool {tool!r} not in safe allowlist")
    if tool == "calc": return {"value": calc(args["expr"])}
    if tool == "text_stats": return text_stats(args["text"])
    if tool == "hash_text": return {"sha256": hashlib.sha256(str(args["text"]).encode()).hexdigest()}
    if tool == "checklist":
        items = list(args.get("items") or []); done = [i for i in items if i]
        return {"total": len(items), "done": len(done),
                "pct": round(100 * len(done) / len(items), 1) if items else 0}
    raise AssertionError(tool)

def single(task_json):
    """Execute one task in this (sub)process; print one JSON evidence line."""
    task = json.loads(task_json)
    t0 = time.time()
    # work_seconds simulates a real handler's duration so overlap is measurable;
    # it is labelled in the shard, never claimed as intelligence/inference.
    time.sleep(min(float(task.get("work_seconds", 0)), 5.0))
    try:
        if sha({k: task[k] for k in ("task_id", "agent_def_id", "tool", "args")}) != task["payload_hash"]:
            raise ValueError("payload hash mismatch — shard tampered or corrupt")
        output = run_tool(task["tool"], task["args"])
        result = {"task_id": task["task_id"], "agent_def_id": task["agent_def_id"],
                  "status": "COMPLETED", "output": output, "output_hash": sha(output),
                  "pid": os.getpid(), "started": t0, "ended": time.time()}
    except Exception as e:  # denied/failed tasks are evidence too, never hidden
        result = {"task_id": task.get("task_id"), "agent_def_id": task.get("agent_def_id"),
                  "status": "DENIED" if isinstance(e, PermissionError) else "FAILED",
                  "error": str(e)[:300], "pid": os.getpid(),
                  "started": t0, "ended": time.time()}
    print(json.dumps(result))
    return 0 if result["status"] == "COMPLETED" else 2

def run_shard(shard_path, out_path, concurrency=2):
    with open(shard_path) as f: shard = json.load(f)
    body = {k: shard[k] for k in ("shard_id", "lane", "tasks")}
    if sha(body) != shard["shard_hash"]:
        raise SystemExit("shard hash mismatch — refusing to run")
    if shard.get("critical_policy") != "DENY":
        raise SystemExit("shard critical_policy must be DENY")
    def dispatch(task):
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--single",
                            json.dumps(task)], capture_output=True, text=True, timeout=60)
        return json.loads(p.stdout.strip().splitlines()[-1])
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, min(concurrency, 4))) as ex:
        results = list(ex.map(dispatch, shard["tasks"]))
    bundle = {"shard_id": shard["shard_id"], "lane": shard["lane"],
              "runner_pid": os.getpid(), "hostname": os.uname().nodename,
              "concurrency": concurrency, "started": t0, "ended": time.time(),
              "results": sorted(results, key=lambda r: r["task_id"])}
    bundle["bundle_hash"] = sha({k: bundle[k] for k in ("shard_id", "results")})
    with open(out_path, "w") as f: json.dump(bundle, f, indent=1)
    done = sum(r["status"] == "COMPLETED" for r in results)
    print(json.dumps({"shard_id": shard["shard_id"], "completed": done,
                      "total": len(results), "bundle": out_path}))
    return 0 if done == len(results) else 2

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--single"); ap.add_argument("--shard"); ap.add_argument("--out")
    ap.add_argument("--concurrency", type=int, default=2)
    a = ap.parse_args()
    if a.single: sys.exit(single(a.single))
    sys.exit(run_shard(a.shard, a.out, a.concurrency))
