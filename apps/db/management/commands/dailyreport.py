"""
Daily usage + traffic report for the Nexight Azure Container Apps deployment.

Azure equivalent of invoice-m/daily_report (a GCP Cloud Function). It emails:

  • Free-tier usage — requests / CPU / memory for yesterday and month-to-date,
    each with an ASCII progress bar against the ACA Consumption free grant.
  • Per-app usage table — same numbers split across nexight-web / nexight-mcp.
  • Traffic audit — per-status-code distribution (with meanings), real-page /
    noise / non-human rates, a scanner-dominated flag, and (from Log Analytics)
    the top requested paths and top user agents, plus hardening NOTES.

Data sources:
  • Azure Monitor metrics (`Requests`, `Replicas`) via azure-monitor-query —
    drives request count, status-code distribution (`statusCode` dimension) and
    vCPU-sec / GiB-sec: running-replica minutes x the app's allocated CPU/memory.
    With min-replicas 0, Azure bills every running replica second as active.
    Same method as .github/scripts/free_tier_guard.py, so the two agree.
    Cost Management is deliberately not used: free usage never appears in
    billing data, so it reads ~0 until the grant is already exhausted.
  • Log Analytics (gunicorn access logs in `ContainerAppConsoleLogs_CL`) via
    LogsQueryClient — drives top paths + top user agents. ACA + gunicorn don't
    expose Cloud-Run-style per-request logs, so the web image emits a parseable
    `ACCESSLOG ...` line per request (see Dockerfile) which this query parses.
    Needs LOG_ANALYTICS_WORKSPACE_ID set and the job identity granted
    "Log Analytics Reader"; the section degrades gracefully when either is absent.

Run:
    python manage.py dailyreport
    python manage.py dailyreport --dry-run     # print to stdout, don't email

Deployed as a scheduled ACA Job (cron 30 2 * * * = 08:00 IST) — see
docs/08-azure-deployment.md Part C. Auth to Azure uses DefaultAzureCredential
(managed identity in the job; az login locally).
"""

import os
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand

# ACA Consumption free monthly grant (per subscription) — mirrors the GCP limits.
FREE_GRANT = {
    "requests": 2_000_000,   # requests / month
    "cpu": 180_000,          # vCPU-seconds / month
    "memory": 360_000,       # GiB-seconds / month
}

# Container Apps to include. cpu/mem (vCPU / GiB per replica) are only a fallback:
# the live allocation is read from Azure, and these match deploy.yml.
APPS = [
    {"name": "nexight-web", "cpu": 0.25, "mem": 0.5},
    {"name": "nexight-mcp", "cpu": 0.25, "mem": 0.5},
]

# Only the web app emits gunicorn ACCESSLOG lines, so the path/UA audit reads it.
WEB_APP = "nexight-web"

# Per-status-code meanings (ported from invoice-m/daily_report).
STATUS_MEANINGS = {
    200: "Real pages served",
    201: "Created",
    204: "No content",
    301: "Permanent redirects",
    302: "http -> https redirects",
    304: "Not modified (cached)",
    400: "Bad request",
    401: "Unauthorized",
    403: "Blocked",
    404: "Scanner probes for non-existent paths",
    405: "Method not allowed",
    429: "Rate-limited",
    500: "Server error",
    502: "Bad gateway",
    503: "Service unavailable",
    504: "Gateway timeout",
}

# A top user agent that is both high-volume and a "uniform" headless Chrome UA
# (Chrome/NNN.0.0.0) is a classic bot signature — flag it.
UNIFORM_CHROME_RE = re.compile(r"Chrome/\d+\.0\.0\.0")

HR = "─" * 46


def status_bar(used, limit):
    pct = min(used / limit * 100, 100) if limit else 0
    filled = int(pct / 10)
    return f"[{'█' * filled}{'░' * (10 - filled)}] {pct:.1f}%"


def status_class_counts(by_code):
    """Collapse a {code: count} map into 2xx/3xx/4xx/5xx totals."""
    counts = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0}
    for code, n in by_code.items():
        cls = f"{code // 100}xx"
        if cls in counts:
            counts[cls] += n
    return counts


def format_traffic_audit(date_str, by_code, cls, paths, agents, log_total, paths_note):
    """Render the TRAFFIC AUDIT block, mirroring the reference layout."""
    total = sum(by_code.values()) or sum(cls.values())
    if total == 0:
        return f"{HR}\nTRAFFIC AUDIT — {date_str}  (0 requests, no traffic)\n{HR}"

    non_human = cls["3xx"] + cls["4xx"] + cls["5xx"]
    scanner_dominated = non_human / total > 0.5

    lines = [
        HR,
        f"TRAFFIC AUDIT — {date_str}  ({total:,} requests)",
        HR,
        "",
        "Status-code distribution",
        "  Status    Count       %   Meaning",
        "  ------  -------  ------   --------------------------------------",
    ]
    if by_code:
        for code, count in sorted(by_code.items(), key=lambda kv: -kv[1]):
            pct = count / total * 100
            meaning = STATUS_MEANINGS.get(code, "")
            lines.append(f"  {code:<6}  {count:>7,}  {pct:>5.1f}%   {meaning}")
    else:
        # statusCode dimension unavailable — fall back to the class split.
        for c in ("2xx", "3xx", "4xx", "5xx"):
            if cls[c]:
                lines.append(f"  {c:<6}  {cls[c]:>7,}  {cls[c] / total * 100:>5.1f}%")

    flag = "   ⚠ scanner-dominated" if scanner_dominated else ""
    lines += [
        "",
        f"  Real-page rate (2xx) : {cls['2xx'] / total * 100:>4.1f}%",
        f"  Noise rate (4xx)     : {cls['4xx'] / total * 100:>4.1f}%",
        f"  Non-human total      : {non_human / total * 100:>4.1f}%{flag}",
        "",
        "Top requested paths (top 10)",
    ]
    if paths is None:
        lines.append(f"  ({paths_note})")
    elif not paths:
        lines.append("  (no access-log data in window yet)")
    else:
        for path, count in paths:
            lines.append(f"  {count:>4,}  {path}")

    lines += ["", "Top user agents (top 5)"]
    if agents is None:
        lines.append(f"  ({paths_note})")
    elif not agents:
        lines.append("  (no access-log data in window yet)")
    else:
        denom = log_total or total
        for ua, count in agents:
            ua_flag = ""
            if denom and count / denom > 0.10 and UNIFORM_CHROME_RE.search(ua):
                ua_flag = "   ⚠ uniform UA"
            ua_display = ua if len(ua) <= 60 else ua[:57] + "..."
            lines.append(f"  {count:>4,}  {ua_display}{ua_flag}")

    if scanner_dominated:
        lines += [
            "",
            "NOTES",
            f"  • {non_human / total * 100:.0f}% of traffic never reached a real page.",
            "  • Recommend Azure Front Door WAF or ACA ingress IP restrictions;",
            "    block probes for *.php and bait paths /wp-*, /.env, /.git.",
        ]

    return "\n".join(lines)


class Command(BaseCommand):
    help = "Email a daily Azure usage + traffic report for the Nexight Container Apps"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="Print the report to stdout instead of emailing")

    def handle(self, *args, **options):
        from azure.identity import DefaultAzureCredential
        from azure.monitor.query import MetricAggregationType, MetricsQueryClient

        sub = os.environ.get("AZURE_SUBSCRIPTION_ID", "")
        rg = os.environ.get("AZURE_RESOURCE_GROUP", "nexight-rg")
        if not sub:
            self.stderr.write("AZURE_SUBSCRIPTION_ID not set; cannot query Azure Monitor.")
            return

        cred = DefaultAzureCredential()
        client = MetricsQueryClient(cred)

        now = datetime.now(timezone.utc)
        yest_end = now.replace(hour=0, minute=0, second=0, microsecond=0)
        yest_start = yest_end - timedelta(days=1)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        # Measurements that failed; the report must not present these as zero usage.
        failed = []

        def resource_uri(app):
            return (f"/subscriptions/{sub}/resourceGroups/{rg}"
                    f"/providers/Microsoft.App/containerApps/{app}")

        # --- request count (no dimension) ------------------------------------
        def requests_total(uri, start, end):
            try:
                resp = client.query_resource(
                    uri, metric_names=["Requests"], timespan=(start, end),
                    granularity=timedelta(hours=6),
                    aggregations=[MetricAggregationType.TOTAL],
                )
                total = 0
                for m in resp.metrics:
                    for ts in m.timeseries:
                        for pt in ts.data:
                            total += pt.total or 0
                return int(total)
            except Exception as e:  # noqa: BLE001
                self.stderr.write(f"  requests query failed for {uri}: {e}")
                failed.append(f"requests ({uri.rsplit('/', 1)[-1]})")
                return 0

        # --- request count split by exact status code ------------------------
        def requests_by_status(uri, start, end):
            counts = Counter()
            try:
                resp = client.query_resource(
                    uri, metric_names=["Requests"], timespan=(start, end),
                    granularity=timedelta(days=1),
                    aggregations=[MetricAggregationType.TOTAL],
                    filter="statusCode eq '*'",
                )
                for m in resp.metrics:
                    for ts in m.timeseries:
                        code = None
                        for md in (ts.metadata_values or []):
                            val = str(getattr(md, "value", "")).strip()
                            if val.isdigit():
                                code = int(val)
                        if code is None:
                            continue
                        for pt in ts.data:
                            counts[code] += int(pt.total or 0)
            except Exception as e:  # noqa: BLE001
                self.stderr.write(f"  status query failed for {uri}: {e}")
            return counts

        # --- request count by status class (fallback when statusCode unsupported)
        def requests_by_class(uri, start, end):
            classes = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0}
            try:
                resp = client.query_resource(
                    uri, metric_names=["Requests"], timespan=(start, end),
                    granularity=timedelta(days=1),
                    aggregations=[MetricAggregationType.TOTAL],
                    filter="statusCodeCategory eq '*'",
                )
                for m in resp.metrics:
                    for ts in m.timeseries:
                        label = ""
                        for md in (ts.metadata_values or []):
                            label = str(getattr(md, "value", "")).lower()
                        bucket = next((c for c in classes if label.startswith(c[0])), None)
                        if not bucket:
                            continue
                        for pt in ts.data:
                            classes[bucket] += int(pt.total or 0)
            except Exception as e:  # noqa: BLE001
                self.stderr.write(f"  status-split query failed for {uri}: {e}")
            return classes

        # --- running time -> vCPU-sec / GiB-sec ------------------------------
        def replica_seconds(uri, start, end):
            """Replica-seconds in the window, from per-minute replica counts."""
            seconds, cur = 0.0, start
            try:
                while cur < end:  # a week at a time keeps responses small
                    stop = min(cur + timedelta(days=7), end)
                    resp = client.query_resource(
                        uri, metric_names=["Replicas"], timespan=(cur, stop),
                        granularity=timedelta(minutes=1),
                        aggregations=[MetricAggregationType.MAXIMUM],
                    )
                    for m in resp.metrics:
                        for ts in m.timeseries:
                            seconds += sum((pt.maximum or 0) * 60 for pt in ts.data)
                    cur = stop
                return seconds
            except Exception as e:  # noqa: BLE001
                self.stderr.write(f"  replicas query failed for {uri}: {e}")
                failed.append(f"CPU/memory ({uri.rsplit('/', 1)[-1]})")
                return 0.0

        def allocation(app):
            """Live (vCPU, GiB) per replica, or the APPS values if unreadable."""
            try:
                import requests as http
                token = cred.get_token("https://management.azure.com/.default").token
                r = http.get(f"https://management.azure.com{resource_uri(app['name'])}",
                             params={"api-version": "2024-03-01"}, timeout=30,
                             headers={"Authorization": f"Bearer {token}"})
                r.raise_for_status()
                res = r.json()["properties"]["template"]["containers"][0]["resources"]
                return float(res["cpu"]), float(res["memory"].removesuffix("Gi"))
            except Exception as e:  # noqa: BLE001
                self.stderr.write(f"  allocation lookup failed for {app['name']}: {e}")
                return app["cpu"], app["mem"]

        allocations = {a["name"]: allocation(a) for a in APPS}

        def usage(start, end):
            per_app = {}
            for a in APPS:
                uri = resource_uri(a["name"])
                seconds = replica_seconds(uri, start, end)
                cpu, mem = allocations[a["name"]]
                per_app[a["name"]] = {
                    "requests": requests_total(uri, start, end),
                    "cpu": seconds * cpu,
                    "memory": seconds * mem,
                }
            agg = {k: sum(p[k] for p in per_app.values())
                   for k in ("requests", "cpu", "memory")}
            return agg, per_app

        # --- top paths + user agents from gunicorn access logs ---------------
        def traffic_logs(start, end):
            """Return (paths, agents, total, note). paths/agents are None when the
            section can't be queried (no workspace id / no permission / table)."""
            ws = os.environ.get("LOG_ANALYTICS_WORKSPACE_ID", "")
            if not ws:
                return None, None, 0, "set LOG_ANALYTICS_WORKSPACE_ID — see docs/08 Part C"
            try:
                from azure.monitor.query import LogsQueryClient, LogsQueryStatus
            except Exception:  # noqa: BLE001
                return None, None, 0, "azure-monitor-query LogsQueryClient unavailable"

            lq = LogsQueryClient(cred)
            base = (
                f'ContainerAppConsoleLogs_CL '
                f'| where ContainerAppName_s == "{WEB_APP}" '
                f'| where Log_s startswith "ACCESSLOG " '
                f"| parse Log_s with \"ACCESSLOG status=\" status \" method=\" method "
                f"\" path=\" path ' ua=\"' ua '\"' "
            )

            def run(query):
                r = lq.query_workspace(ws, query, timespan=(start, end))
                # SUCCESS -> .tables ; PARTIAL -> .partial_data ; FAILURE -> neither
                if getattr(r, "status", None) == LogsQueryStatus.PARTIAL:
                    tables = r.partial_data or []
                else:
                    tables = getattr(r, "tables", None) or []
                if not tables:
                    return []
                return [list(row) for row in tables[0].rows]

            try:
                path_rows = run(base + "| summarize c=count() by path | top 10 by c desc")
                agent_rows = run(base + "| summarize c=count() by ua | top 5 by c desc")
                total_rows = run(base + "| summarize c=count()")
            except Exception as e:  # noqa: BLE001
                self.stderr.write(f"  log-analytics query failed: {e}")
                return None, None, 0, f"Log Analytics query failed: {e}"

            paths = [(str(p), int(c)) for p, c in path_rows]
            agents = [(str(u or "(empty)"), int(c)) for u, c in agent_rows]
            total = int(total_rows[0][0]) if total_rows else 0
            return paths, agents, total, ""

        # ── gather ───────────────────────────────────────────────────────────
        yesterday, yest_per_app = usage(yest_start, yest_end)
        mtd, _ = usage(month_start, now)

        by_code = Counter()
        for a in APPS:
            by_code.update(requests_by_status(resource_uri(a["name"]), yest_start, yest_end))

        if sum(by_code.values()) > 0:
            cls = status_class_counts(by_code)
        else:
            cls = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0}
            for a in APPS:
                for k, v in requests_by_class(resource_uri(a["name"]), yest_start, yest_end).items():
                    cls[k] += v
            by_code = Counter()  # detailed table unavailable; audit uses class split

        paths, agents, log_total, paths_note = traffic_logs(yest_start, yest_end)

        # ── render ─────────────────────────────────────────────────────────
        date_str = yest_end.strftime("%B %d, %Y")
        month_str = now.strftime("%B %Y")

        max_pct = max(mtd[k] / FREE_GRANT[k] * 100 for k in FREE_GRANT)
        if max_pct < 50:
            status = "✅ Well within free tier"
        elif max_pct < 80:
            status = "⚠️  Approaching 80% — monitor usage"
        else:
            status = "🚨 CRITICAL — near or over free tier limit"
        if failed:
            status = ("❓ INCOMPLETE — real usage may be higher; could not read "
                      + ", ".join(sorted(set(failed))))

        split = ""
        if sum(cls.values()) > 0:
            split = f"   (2xx: {cls['2xx']:,}  ·  4xx: {cls['4xx']:,}  ·  3xx: {cls['3xx']:,})"

        app_rows = ["USAGE BY APP (yesterday)",
                    "  App           Requests    vCPU-sec     GiB-sec",
                    "  -----------  ---------  ----------  ----------"]
        for a in APPS:
            p = yest_per_app[a["name"]]
            app_rows.append(
                f"  {a['name']:<11}  {p['requests']:>9,}  {p['cpu']:>10,.1f}  {p['memory']:>10,.1f}"
            )

        audit = format_traffic_audit(date_str, by_code, cls, paths, agents, log_total, paths_note)

        body = f"""
Nexight Daily Statistics — {date_str}
{'=' * 45}

YESTERDAY ({date_str})
  Requests : {yesterday['requests']:>10,}{split}
  CPU      : {yesterday['cpu']:>10,.1f}  vCPU-seconds
  Memory   : {yesterday['memory']:>10,.1f}  GiB-seconds

MONTH-TO-DATE ({month_str})
  Requests : {mtd['requests']:>10,} / {FREE_GRANT['requests']:,}
             {status_bar(mtd['requests'], FREE_GRANT['requests'])}

  CPU      : {mtd['cpu']:>10,.1f} / {FREE_GRANT['cpu']:,} vCPU-sec
             {status_bar(mtd['cpu'], FREE_GRANT['cpu'])}

  Memory   : {mtd['memory']:>10,.1f} / {FREE_GRANT['memory']:,} GiB-sec
             {status_bar(mtd['memory'], FREE_GRANT['memory'])}

STATUS: {status}

{chr(10).join(app_rows)}

{audit}

Apps: {', '.join(a['name'] for a in APPS)}  (vCPU/GiB-seconds = running time x allocated size, including free usage)
Portal: https://portal.azure.com/#@/resource/subscriptions/{sub}/resourceGroups/{rg}/overview
""".strip()

        # Always log the rendered report (shows up in container/Log Analytics
        # logs for audit and so a run can be verified without the email).
        self.stdout.write(body)

        if options["dry_run"]:
            return

        recipient = os.environ.get("REPORT_TO", "hello@nexight.run")
        send_mail(
            subject=f"Nexight Daily Report — {date_str}",
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient],
        )
        self.stdout.write(self.style.SUCCESS(f"Report sent to {recipient}"))
