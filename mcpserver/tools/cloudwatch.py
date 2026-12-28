"""
CloudWatch Logs tools.

Connection: uses AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_CLOUDWATCH_REGION
env vars by default. Set AWS_PROFILE to use a named AWS credentials profile instead
of explicit keys (e.g. AWS_PROFILE=dev-ciiam). Callers can also pass explicit
credentials or a profile name to target a different account.

Functions are defined at module level so they can be imported and tested directly.
register(mcp) attaches them to the MCP server instance.
"""

import json
import os
import time
from collections import Counter

import boto3


def _get_logs_client(
    aws_access_key_id: str = "",
    aws_secret_access_key: str = "",
    aws_region: str = "",
    aws_profile: str = "",
):
    """
    Build a CloudWatch Logs boto3 client.
    Falls back to env vars (or IAM role on ECS) when credential args are empty.
    Set aws_profile (or AWS_PROFILE env var) to use a named credentials profile.
    Pass explicit values to connect to a different AWS account.
    """
    profile = aws_profile or os.getenv("AWS_PROFILE") or None
    session = boto3.Session(
        profile_name=profile,
        aws_access_key_id=aws_access_key_id or os.getenv("AWS_ACCESS_KEY_ID") or None,
        aws_secret_access_key=aws_secret_access_key or os.getenv("AWS_SECRET_ACCESS_KEY") or None,
        region_name=aws_region or os.getenv("AWS_CLOUDWATCH_REGION") or os.getenv("AWS_REGION") or None,
    )
    return session.client("logs")


def _millis_ago(minutes: int) -> int:
    return int((time.time() - minutes * 60) * 1000)


def list_log_groups(
    prefix: str = "",
    aws_access_key_id: str = "",
    aws_secret_access_key: str = "",
    aws_region: str = "",
    aws_profile: str = "",
) -> str:
    """List available CloudWatch log groups.

    Args:
        prefix: Optional prefix to filter log groups (e.g. '/aws/lambda/' or '/poc/')
        aws_access_key_id: AWS access key. Leave empty to use server default.
        aws_secret_access_key: AWS secret key. Leave empty to use server default.
        aws_region: AWS region. Leave empty to use server default.
        aws_profile: AWS credentials profile name. Leave empty to use AWS_PROFILE env var.
    """
    client = _get_logs_client(aws_access_key_id, aws_secret_access_key, aws_region, aws_profile)
    kwargs = {}
    if prefix:
        kwargs["logGroupNamePrefix"] = prefix

    groups = []
    paginator = client.get_paginator("describe_log_groups")
    for page in paginator.paginate(**kwargs):
        for group in page.get("logGroups", []):
            groups.append(
                {
                    "name": group["logGroupName"],
                    "stored_bytes": group.get("storedBytes", 0),
                    "retention_days": group.get("retentionInDays", "Never expire"),
                }
            )

    if not groups:
        return "No log groups found" + (f" with prefix '{prefix}'" if prefix else "")

    return json.dumps(groups, indent=2)


def get_log_streams(
    log_group: str,
    limit: int = 10,
    aws_access_key_id: str = "",
    aws_secret_access_key: str = "",
    aws_region: str = "",
    aws_profile: str = "",
) -> str:
    """List recent log streams in a CloudWatch log group, ordered by last event time.

    Args:
        log_group: The log group name (e.g. '/aws/lambda/my-function')
        limit: Maximum number of streams to return (default 10, max 50)
        aws_access_key_id: AWS access key. Leave empty to use server default.
        aws_secret_access_key: AWS secret key. Leave empty to use server default.
        aws_region: AWS region. Leave empty to use server default.
        aws_profile: AWS credentials profile name. Leave empty to use AWS_PROFILE env var.
    """
    client = _get_logs_client(aws_access_key_id, aws_secret_access_key, aws_region, aws_profile)
    limit = min(limit, 50)

    response = client.describe_log_streams(
        logGroupName=log_group,
        orderBy="LastEventTime",
        descending=True,
        limit=limit,
    )

    streams = []
    for stream in response.get("logStreams", []):
        streams.append(
            {
                "name": stream["logStreamName"],
                "last_event": stream.get("lastEventTimestamp", "N/A"),
                "stored_bytes": stream.get("storedBytes", 0),
            }
        )

    if not streams:
        return f"No log streams found in '{log_group}'"

    return json.dumps(streams, indent=2)


def tail_logs(
    log_group: str,
    minutes: int = 15,
    filter_pattern: str = "",
    aws_access_key_id: str = "",
    aws_secret_access_key: str = "",
    aws_region: str = "",
    aws_profile: str = "",
) -> str:
    """Fetch recent log events from a CloudWatch log group.

    Args:
        log_group: The log group name (e.g. '/aws/lambda/my-function')
        minutes: How far back to look in minutes (default 15, max 1440 = 24h)
        filter_pattern: Optional CloudWatch filter pattern
                        (e.g. '"ERROR"' or '{ $.level = "ERROR" }')
        aws_access_key_id: AWS access key. Leave empty to use server default.
        aws_secret_access_key: AWS secret key. Leave empty to use server default.
        aws_region: AWS region. Leave empty to use server default.
        aws_profile: AWS credentials profile name. Leave empty to use AWS_PROFILE env var.
    """
    client = _get_logs_client(aws_access_key_id, aws_secret_access_key, aws_region, aws_profile)
    minutes = min(minutes, 1440)
    start_time = _millis_ago(minutes)

    kwargs = {
        "logGroupName": log_group,
        "startTime": start_time,
        "limit": 100,
        "interleaved": True,
    }
    if filter_pattern:
        kwargs["filterPattern"] = filter_pattern

    events = []
    response = client.filter_log_events(**kwargs)
    for event in response.get("events", []):
        events.append(
            {
                "timestamp": event.get("timestamp"),
                "stream": event.get("logStreamName", ""),
                "message": event.get("message", "").strip(),
            }
        )

    if not events:
        return (
            f"No log events found in '{log_group}' in the last {minutes} minutes"
            + (f" matching '{filter_pattern}'" if filter_pattern else "")
        )

    return json.dumps(events, indent=2)


def search_errors(
    log_group: str,
    minutes: int = 30,
    aws_access_key_id: str = "",
    aws_secret_access_key: str = "",
    aws_region: str = "",
    aws_profile: str = "",
) -> str:
    """Find ERROR and CRITICAL level log entries in a CloudWatch log group.

    Args:
        log_group: The log group name (e.g. '/aws/lambda/my-function')
        minutes: How far back to look in minutes (default 30, max 1440 = 24h)
        aws_access_key_id: AWS access key. Leave empty to use server default.
        aws_secret_access_key: AWS secret key. Leave empty to use server default.
        aws_region: AWS region. Leave empty to use server default.
        aws_profile: AWS credentials profile name. Leave empty to use AWS_PROFILE env var.
    """
    client = _get_logs_client(aws_access_key_id, aws_secret_access_key, aws_region, aws_profile)
    minutes = min(minutes, 1440)
    start_time = _millis_ago(minutes)

    filter_pattern = '?"ERROR" ?"CRITICAL" ?"Traceback" ?"Exception"'

    events = []
    response = client.filter_log_events(
        logGroupName=log_group,
        startTime=start_time,
        filterPattern=filter_pattern,
        limit=50,
        interleaved=True,
    )
    for event in response.get("events", []):
        events.append(
            {
                "timestamp": event.get("timestamp"),
                "stream": event.get("logStreamName", ""),
                "message": event.get("message", "").strip(),
            }
        )

    if not events:
        return f"No errors found in '{log_group}' in the last {minutes} minutes"

    return json.dumps(
        {"total_errors": len(events), "errors": events},
        indent=2,
    )


def count_by_level(
    log_group: str,
    minutes: int = 30,
    aws_access_key_id: str = "",
    aws_secret_access_key: str = "",
    aws_region: str = "",
    aws_profile: str = "",
) -> str:
    """Count log entries by severity level (DEBUG, INFO, WARN, ERROR, CRITICAL).

    Args:
        log_group: The log group name (e.g. '/aws/lambda/my-function')
        minutes: How far back to look in minutes (default 30, max 1440 = 24h)
        aws_access_key_id: AWS access key. Leave empty to use server default.
        aws_secret_access_key: AWS secret key. Leave empty to use server default.
        aws_region: AWS region. Leave empty to use server default.
        aws_profile: AWS credentials profile name. Leave empty to use AWS_PROFILE env var.
    """
    client = _get_logs_client(aws_access_key_id, aws_secret_access_key, aws_region, aws_profile)
    minutes = min(minutes, 1440)
    start_time = _millis_ago(minutes)

    all_events = []
    kwargs = {
        "logGroupName": log_group,
        "startTime": start_time,
        "limit": 500,
        "interleaved": True,
    }

    response = client.filter_log_events(**kwargs)
    all_events.extend(response.get("events", []))

    while "nextToken" in response and len(all_events) < 2000:
        kwargs["nextToken"] = response["nextToken"]
        response = client.filter_log_events(**kwargs)
        all_events.extend(response.get("events", []))

    if not all_events:
        return f"No log events found in '{log_group}' in the last {minutes} minutes"

    levels = ["CRITICAL", "ERROR", "WARNING", "WARN", "INFO", "DEBUG", "VERBOSE"]
    counter = Counter()

    for event in all_events:
        msg = event.get("message", "").upper()
        matched = False
        for level in levels:
            if level in msg:
                normalized = "WARNING" if level == "WARN" else level
                counter[normalized] += 1
                matched = True
                break
        if not matched:
            counter["OTHER"] += 1

    result = {
        "time_range_minutes": minutes,
        "total_events": len(all_events),
        "by_level": dict(counter.most_common()),
    }

    return json.dumps(result, indent=2)


def register(mcp):
    """Register all CloudWatch tools onto the shared MCP instance."""
    mcp.tool()(list_log_groups)
    mcp.tool()(get_log_streams)
    mcp.tool()(tail_logs)
    mcp.tool()(search_errors)
    mcp.tool()(count_by_level)
