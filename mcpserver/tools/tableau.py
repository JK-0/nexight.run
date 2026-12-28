"""
Tableau tools.

Connection: uses TABLEAU_SERVER_URL / TABLEAU_SITE / TABLEAU_TOKEN_NAME /
TABLEAU_TOKEN_SECRET / TABLEAU_API_VERSION env vars by default.
Callers can pass explicit credentials to connect to a different Tableau server.

Authentication: Personal Access Token (PAT).

Dependencies: pip install tableauserverclient
"""

import base64
import json
import os


def _get_tableau_server(
    server_url: str = "",
    site: str = "",
    token_name: str = "",
    token_secret: str = "",
    api_version: str = "",
):
    """
    Return an authenticated (server, auth_session) tuple.
    Falls back to env vars when args are empty.
    Caller is responsible for calling server.auth.sign_out(auth_session) when done.
    """
    import tableauserverclient as TSC

    _server_url = server_url or os.getenv("TABLEAU_SERVER_URL", "")
    _site = site if site != "" else os.getenv("TABLEAU_SITE", "")
    _token_name = token_name or os.getenv("TABLEAU_TOKEN_NAME", "")
    _token_secret = token_secret or os.getenv("TABLEAU_TOKEN_SECRET", "")
    _api_version = api_version or os.getenv("TABLEAU_API_VERSION", "3.19")

    tableau_auth = TSC.PersonalAccessTokenAuth(_token_name, _token_secret, site_id=_site)
    server = TSC.Server(_server_url, use_server_version=False)
    server.version = _api_version
    server.auth.sign_in(tableau_auth)
    return server


def register(mcp):
    """Register all Tableau tools onto the shared MCP instance."""

    @mcp.tool()
    def list_tableau_projects(
        tb_server_url: str = "",
        tb_site: str = "",
        tb_token_name: str = "",
        tb_token_secret: str = "",
    ) -> str:
        """List all projects on the Tableau site.

        Args:
            tb_server_url: Tableau server URL. Leave empty to use server default.
            tb_site: Tableau site content URL. Leave empty to use server default.
            tb_token_name: PAT name. Leave empty to use server default.
            tb_token_secret: PAT secret. Leave empty to use server default.
        """
        import tableauserverclient as TSC

        server = _get_tableau_server(tb_server_url, tb_site, tb_token_name, tb_token_secret)
        try:
            all_projects, _ = server.projects.get()
            result = [
                {"id": p.id, "name": p.name, "description": p.description}
                for p in all_projects
            ]
            return json.dumps(result, indent=2, default=str)
        finally:
            server.auth.sign_out()

    @mcp.tool()
    def list_tableau_workbooks(
        project_name: str = "",
        tb_server_url: str = "",
        tb_site: str = "",
        tb_token_name: str = "",
        tb_token_secret: str = "",
    ) -> str:
        """List workbooks on the Tableau site, optionally filtered by project name.

        Args:
            project_name: Filter by project name (case-insensitive). Leave empty to list all.
            tb_server_url: Tableau server URL. Leave empty to use server default.
            tb_site: Tableau site content URL. Leave empty to use server default.
            tb_token_name: PAT name. Leave empty to use server default.
            tb_token_secret: PAT secret. Leave empty to use server default.
        """
        server = _get_tableau_server(tb_server_url, tb_site, tb_token_name, tb_token_secret)
        try:
            all_workbooks, _ = server.workbooks.get()
            if project_name:
                all_workbooks = [
                    w for w in all_workbooks
                    if w.project_name and w.project_name.lower() == project_name.lower()
                ]
            result = [
                {
                    "id": w.id,
                    "name": w.name,
                    "project": w.project_name,
                    "owner_id": w.owner_id,
                    "updated_at": w.updated_at,
                    "webpage_url": w.webpage_url,
                }
                for w in all_workbooks
            ]
            return json.dumps(result, indent=2, default=str)
        finally:
            server.auth.sign_out()

    @mcp.tool()
    def get_tableau_workbook(
        workbook_id: str,
        tb_server_url: str = "",
        tb_site: str = "",
        tb_token_name: str = "",
        tb_token_secret: str = "",
    ) -> str:
        """Get full details of a Tableau workbook including its views.

        Args:
            workbook_id: Workbook ID (use list_tableau_workbooks to find it).
            tb_server_url: Tableau server URL. Leave empty to use server default.
            tb_site: Tableau site content URL. Leave empty to use server default.
            tb_token_name: PAT name. Leave empty to use server default.
            tb_token_secret: PAT secret. Leave empty to use server default.
        """
        server = _get_tableau_server(tb_server_url, tb_site, tb_token_name, tb_token_secret)
        try:
            workbook = server.workbooks.get_by_id(workbook_id)
            server.workbooks.populate_views(workbook)
            result = {
                "id": workbook.id,
                "name": workbook.name,
                "project": workbook.project_name,
                "owner_id": workbook.owner_id,
                "updated_at": workbook.updated_at,
                "webpage_url": workbook.webpage_url,
                "views": [
                    {"id": v.id, "name": v.name, "content_url": v.content_url}
                    for v in workbook.views
                ],
            }
            return json.dumps(result, indent=2, default=str)
        finally:
            server.auth.sign_out()

    @mcp.tool()
    def list_tableau_views(
        workbook_id: str = "",
        tb_server_url: str = "",
        tb_site: str = "",
        tb_token_name: str = "",
        tb_token_secret: str = "",
    ) -> str:
        """List views (sheets/dashboards) on the site, optionally filtered by workbook.

        Args:
            workbook_id: Filter to views in this workbook. Leave empty to list all views on the site.
            tb_server_url: Tableau server URL. Leave empty to use server default.
            tb_site: Tableau site content URL. Leave empty to use server default.
            tb_token_name: PAT name. Leave empty to use server default.
            tb_token_secret: PAT secret. Leave empty to use server default.
        """
        server = _get_tableau_server(tb_server_url, tb_site, tb_token_name, tb_token_secret)
        try:
            if workbook_id:
                workbook = server.workbooks.get_by_id(workbook_id)
                server.workbooks.populate_views(workbook)
                views = workbook.views
            else:
                views, _ = server.views.get()
            result = [
                {
                    "id": v.id,
                    "name": v.name,
                    "content_url": v.content_url,
                    "owner_id": getattr(v, "owner_id", None),
                    "updated_at": getattr(v, "updated_at", None),
                }
                for v in views
            ]
            return json.dumps(result, indent=2, default=str)
        finally:
            server.auth.sign_out()

    @mcp.tool()
    def get_tableau_view_image(
        view_id: str,
        resolution: str = "high",
        tb_server_url: str = "",
        tb_site: str = "",
        tb_token_name: str = "",
        tb_token_secret: str = "",
    ) -> str:
        """Get a PNG screenshot of a Tableau view as a base64-encoded string.

        Args:
            view_id: View ID (use list_tableau_views to find it).
            resolution: Image resolution — "high" (default) or "low".
            tb_server_url: Tableau server URL. Leave empty to use server default.
            tb_site: Tableau site content URL. Leave empty to use server default.
            tb_token_name: PAT name. Leave empty to use server default.
            tb_token_secret: PAT secret. Leave empty to use server default.
        """
        import tableauserverclient as TSC

        server = _get_tableau_server(tb_server_url, tb_site, tb_token_name, tb_token_secret)
        try:
            view = server.views.get_by_id(view_id)
            image_req = TSC.ImageRequestOptions(imageresolution=resolution)
            server.views.populate_image(view, image_req)
            encoded = base64.b64encode(view.image).decode("utf-8")
            return json.dumps({"view_id": view_id, "format": "png", "image_base64": encoded})
        finally:
            server.auth.sign_out()

    @mcp.tool()
    def query_tableau_view_data(
        view_id: str,
        max_rows: int = 1000,
        tb_server_url: str = "",
        tb_site: str = "",
        tb_token_name: str = "",
        tb_token_secret: str = "",
    ) -> str:
        """Fetch the underlying CSV data from a Tableau view.

        Args:
            view_id: View ID (use list_tableau_views to find it).
            max_rows: Maximum rows to return (default 1000).
            tb_server_url: Tableau server URL. Leave empty to use server default.
            tb_site: Tableau site content URL. Leave empty to use server default.
            tb_token_name: PAT name. Leave empty to use server default.
            tb_token_secret: PAT secret. Leave empty to use server default.
        """
        import tableauserverclient as TSC

        server = _get_tableau_server(tb_server_url, tb_site, tb_token_name, tb_token_secret)
        try:
            view = server.views.get_by_id(view_id)
            csv_req = TSC.CSVRequestOptions(maxage=-1)
            server.views.populate_csv(view, csv_req)
            csv_bytes = b"".join(view.csv)
            lines = csv_bytes.decode("utf-8").splitlines()
            # Cap rows (header + max_rows data rows)
            if len(lines) > max_rows + 1:
                lines = lines[: max_rows + 1]
                truncated = True
            else:
                truncated = False
            return json.dumps(
                {
                    "view_id": view_id,
                    "row_count": len(lines) - 1,
                    "truncated": truncated,
                    "csv": "\n".join(lines),
                },
                indent=2,
            )
        finally:
            server.auth.sign_out()

    @mcp.tool()
    def list_tableau_datasources(
        project_name: str = "",
        tb_server_url: str = "",
        tb_site: str = "",
        tb_token_name: str = "",
        tb_token_secret: str = "",
    ) -> str:
        """List published data sources on the Tableau site.

        Args:
            project_name: Filter by project name (case-insensitive). Leave empty to list all.
            tb_server_url: Tableau server URL. Leave empty to use server default.
            tb_site: Tableau site content URL. Leave empty to use server default.
            tb_token_name: PAT name. Leave empty to use server default.
            tb_token_secret: PAT secret. Leave empty to use server default.
        """
        server = _get_tableau_server(tb_server_url, tb_site, tb_token_name, tb_token_secret)
        try:
            all_datasources, _ = server.datasources.get()
            if project_name:
                all_datasources = [
                    d for d in all_datasources
                    if d.project_name and d.project_name.lower() == project_name.lower()
                ]
            result = [
                {
                    "id": d.id,
                    "name": d.name,
                    "type": d.datasource_type,
                    "project": d.project_name,
                    "updated_at": d.updated_at,
                    "certified": getattr(d, "certified", False),
                }
                for d in all_datasources
            ]
            return json.dumps(result, indent=2, default=str)
        finally:
            server.auth.sign_out()
