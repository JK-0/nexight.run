"""Stop the Container Apps before the monthly free grant runs out.

Measures month-to-date (UTC) usage as running-replica minutes x allocated
CPU/memory, from the live `Replicas` metric. Cost Management is NOT usable here:
free usage never appears in billing data, so it reads 0 until charges begin.
With min-replicas 0, Azure bills every running replica second as active usage.

At THRESHOLD of any grant, every app is stopped and tagged with the month. In a
later month, only apps carrying that tag are started, so an app someone stopped
by hand stays stopped. The daily-report job (~0.3% of the grant) is not counted.

Any failed or missing measurement raises, so the workflow goes red.
"""
import argparse
import json
import subprocess
import time
from datetime import datetime, timedelta, timezone

ARM = "https://management.azure.com"
APPS = ("nexight-web", "nexight-mcp")
GRANT = {"vcpu_seconds": 180_000, "gib_seconds": 360_000, "requests": 2_000_000}
THRESHOLD = 0.80
TAG = "free-tier-guard-stopped"


def rest(method, path, body=None):
    cmd = ["az", "rest", "--method", method, "--url", ARM + path, "-o", "json"]
    if body is not None:
        cmd += ["--body", json.dumps(body)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if p.returncode:
        raise RuntimeError(f"{method} {path.split('?')[0]} failed: {p.stderr.strip()[-500:]}")
    return json.loads(p.stdout) if p.stdout.strip() else {}


def metric_sum(app_id, name, aggregation, start, end):
    """Sum per-minute values, a week at a time to keep responses small."""
    total, cur = 0.0, start
    while cur < end:
        stop = min(cur + timedelta(days=7), end)
        span = f"{cur:%Y-%m-%dT%H:%M:%SZ}/{stop:%Y-%m-%dT%H:%M:%SZ}"
        data = rest("get", f"{app_id}/providers/Microsoft.Insights/metrics?api-version=2024-02-01"
                           f"&metricnames={name}&aggregation={aggregation}&interval=PT1M&timespan={span}")
        if not data.get("value"):
            raise RuntimeError(f"no {name} metric returned for {app_id}")
        for series in data["value"][0]["timeseries"]:
            total += sum(point.get(aggregation.lower()) or 0 for point in series["data"])
        cur = stop
    return total


def decide(usage, stopped_tag, running, month):
    """Return 'stop', 'start' or 'none' for one app."""
    over = any(usage[k] >= GRANT[k] * THRESHOLD for k in GRANT)
    if over:
        return "stop" if running else "none"
    if stopped_tag and stopped_tag != month and not running:
        return "start"
    return "none"


def set_tag(app_id, month, operation):
    rest("patch", f"{app_id}/providers/Microsoft.Resources/tags/default?api-version=2021-04-01",
         {"operation": operation, "properties": {"tags": {TAG: month}}})


def wait_settled(app_id):
    """Azure rejects changes while a stop/start is still in progress."""
    for _ in range(30):
        if rest("get", f"{app_id}?api-version=2024-03-01")["properties"]["provisioningState"] != "InProgress":
            return
        time.sleep(5)
    raise RuntimeError("still in progress after waiting")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--subscription", required=True)
    ap.add_argument("--resource-group", default="nexight-rg")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    now = datetime.now(timezone.utc)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month = f"{now:%Y-%m}"
    base = f"/subscriptions/{args.subscription}/resourceGroups/{args.resource_group}/providers/Microsoft.App/containerApps"

    usage, apps = dict.fromkeys(GRANT, 0.0), []
    for name in APPS:
        app = rest("get", f"{base}/{name}?api-version=2024-03-01")
        res = app["properties"]["template"]["containers"][0]["resources"]
        seconds = 60 * metric_sum(app["id"], "Replicas", "Maximum", start, now)
        usage["vcpu_seconds"] += seconds * float(res["cpu"])
        usage["gib_seconds"] += seconds * float(res["memory"].removesuffix("Gi"))
        usage["requests"] += metric_sum(app["id"], "Requests", "Total", start, now)
        apps.append((name, app))
        print(f"{name}: ran {seconds / 3600:.1f} h this month, status {app['properties'].get('runningStatus')}")
    for key, limit in GRANT.items():
        print(f"{key}: {usage[key]:,.0f} of {limit:,} ({usage[key] / limit:.1%})")

    failures = []
    for name, app in apps:
        running = app["properties"].get("runningStatus") != "Stopped"
        action = decide(usage, (app.get("tags") or {}).get(TAG), running, month)
        print(f"{name}: action={action}{' (dry run)' if args.dry_run else ''}")
        if action == "none" or args.dry_run:
            continue
        try:
            if action == "stop":
                # Tag first: a stopped app without the tag would never restart.
                set_tag(app["id"], month, "Merge")
                rest("post", f"{app['id']}/stop?api-version=2024-03-01")
                print(f"::warning title=Free tier guard::{name} stopped until next month")
            else:
                rest("post", f"{app['id']}/start?api-version=2024-03-01")
                wait_settled(app["id"])
                set_tag(app["id"], (app.get("tags") or {})[TAG], "Delete")
                print(f"::notice title=Free tier guard::{name} started")
        except Exception as exc:  # still try the other app
            failures.append(f"{name}: {exc}")
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
