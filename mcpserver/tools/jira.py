"""
Jira tools.

Connection: uses JIRA_SERVER_URL / JIRA_EMAIL / JIRA_API_TOKEN env vars by default.
Callers can pass explicit credentials to connect to a different Jira instance.

Auth modes (auto-detected):
  - Jira Data Center / Server (self-hosted):  set only JIRA_API_TOKEN (Personal Access Token).
    JIRA_EMAIL is not used — PATs are user-scoped on the server side.
  - Jira Cloud (*.atlassian.net):             set both JIRA_EMAIL and JIRA_API_TOKEN.

Dependencies: pip install jira
"""

import json
import os


def _get_jira_client(
    server_url: str = "",
    email: str = "",
    api_token: str = "",
):
    """
    Build a Jira client.
    Falls back to env vars when credential args are empty.
    Pass explicit values to connect to a different Jira instance.

    Auth is chosen automatically:
      - If server URL contains 'atlassian.net' → Cloud basic_auth (email + token)
      - Otherwise → Data Center token_auth (PAT only, no email required)
    """
    from jira import JIRA

    url = server_url or os.getenv("JIRA_SERVER_URL", "")
    token = api_token or os.getenv("JIRA_API_TOKEN", "")

    is_cloud = "atlassian.net" in url

    if is_cloud:
        resolved_email = email or os.getenv("JIRA_EMAIL", "")
        return JIRA(server=url, basic_auth=(resolved_email, token))
    else:
        # Jira Data Center / Server: Personal Access Token auth
        return JIRA(server=url, token_auth=token)


def register(mcp):
    """Register all Jira tools onto the shared MCP instance."""

    @mcp.tool()
    def list_jira_issues(
        project: str,
        status: str = "",
        max_results: int = 50,
        jira_server_url: str = "",
        jira_email: str = "",
        jira_api_token: str = "",
    ) -> str:
        """List Jira issues for a project.

        Args:
            project: Jira project key (e.g. 'MYPROJ')
            status: Filter by status (e.g. 'Open', 'In Progress'). Leave empty for all.
            max_results: Maximum issues to return (default 50)
            jira_server_url: Jira base URL. Leave empty to use server default.
            jira_email: Jira account email (Cloud only). Leave empty to use server default.
            jira_api_token: Jira API token / PAT. Leave empty to use server default.
        """
        client = _get_jira_client(jira_server_url, jira_email, jira_api_token)

        jql = f"project = {project}"
        if status:
            jql += f' AND status = "{status}"'
        jql += " ORDER BY updated DESC"

        issues = client.search_issues(jql, maxResults=max_results)

        result = [
            {
                "key": issue.key,
                "summary": issue.fields.summary,
                "status": issue.fields.status.name,
                "assignee": getattr(issue.fields.assignee, "displayName", "Unassigned"),
                "priority": getattr(issue.fields.priority, "name", "None"),
                "updated": issue.fields.updated,
            }
            for issue in issues
        ]

        if not result:
            return f"No issues found in project '{project}'" + (f" with status '{status}'" if status else "")

        return json.dumps(result, indent=2)

    @mcp.tool()
    def get_jira_issue(
        issue_key: str,
        jira_server_url: str = "",
        jira_email: str = "",
        jira_api_token: str = "",
    ) -> str:
        """Get full details of a specific Jira issue.

        Args:
            issue_key: Jira issue key (e.g. 'MYPROJ-123')
            jira_server_url: Jira base URL. Leave empty to use server default.
            jira_email: Jira account email (Cloud only). Leave empty to use server default.
            jira_api_token: Jira API token / PAT. Leave empty to use server default.
        """
        client = _get_jira_client(jira_server_url, jira_email, jira_api_token)

        issue = client.issue(issue_key)

        return json.dumps(
            {
                "key": issue.key,
                "summary": issue.fields.summary,
                "description": issue.fields.description or "",
                "status": issue.fields.status.name,
                "assignee": getattr(issue.fields.assignee, "displayName", "Unassigned"),
                "reporter": getattr(issue.fields.reporter, "displayName", "Unknown"),
                "priority": getattr(issue.fields.priority, "name", "None"),
                "created": issue.fields.created,
                "updated": issue.fields.updated,
                "labels": issue.fields.labels,
            },
            indent=2,
        )

    @mcp.tool()
    def search_jira_issues(
        jql: str,
        max_results: int = 50,
        jira_server_url: str = "",
        jira_email: str = "",
        jira_api_token: str = "",
    ) -> str:
        """Search Jira issues using a JQL query.

        Args:
            jql: JQL query string (e.g. 'project = MYPROJ AND priority = High')
            max_results: Maximum issues to return (default 50)
            jira_server_url: Jira base URL. Leave empty to use server default.
            jira_email: Jira account email (Cloud only). Leave empty to use server default.
            jira_api_token: Jira API token / PAT. Leave empty to use server default.
        """
        client = _get_jira_client(jira_server_url, jira_email, jira_api_token)

        issues = client.search_issues(jql, maxResults=max_results)

        result = [
            {
                "key": issue.key,
                "summary": issue.fields.summary,
                "status": issue.fields.status.name,
                "assignee": getattr(issue.fields.assignee, "displayName", "Unassigned"),
                "updated": issue.fields.updated,
            }
            for issue in issues
        ]

        if not result:
            return f"No issues found for JQL: {jql}"

        return json.dumps(result, indent=2)
