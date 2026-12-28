# Workflow: docs/06-chat-workflow.md → "Agent Architecture > Database Connector"
import base64
import requests
from sqlalchemy import create_engine, inspect, text
import pandas as pd


def _get_snowflake_oauth_token(config):
    """Get OAuth access token for Snowflake using password grant."""
    credentials = f"{config['oauth_client_id']}:{config['oauth_client_secret']}"
    auth_header = f"Basic {base64.b64encode(credentials.encode()).decode()}"
    username = config['user'].split('@')[0] if '@' in config['user'] else config['user']
    role = config.get('role') or None
    scope = f"session:role:{role}" if role else "session:role-any"
    resp = requests.post(
        url=config['oauth_url'],
        headers={'Authorization': auth_header, 'Content-Type': 'application/x-www-form-urlencoded'},
        data=f"grant_type=password&username={username}&password={config['password']}&scope={scope}",
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()['access_token']


def get_engine(connection):
    """Create SQLAlchemy engine from Connection model."""
    config = connection.config
    conn_type = connection.connection_type

    if conn_type == 'postgres':
        url = (
            f"postgresql://{config['user']}:{config['password']}"
            f"@{config['host']}:{config.get('port', 5432)}/{config['database']}"
        )
        if config.get('sslmode'):
            url += f"?sslmode={config['sslmode']}"
    elif conn_type == 'mysql':
        url = (
            f"mysql+pymysql://{config['user']}:{config['password']}"
            f"@{config['host']}:{config.get('port', 3306)}/{config['database']}"
        )
    elif conn_type == 'snowflake':
        if config.get('oauth_url'):
            token = _get_snowflake_oauth_token(config)
            from snowflake.sqlalchemy import URL
            url = URL(
                account=config['account'],
                database=config['database'],
                schema=config.get('schema', 'PUBLIC'),
                warehouse=config.get('warehouse', ''),
                role=config.get('role', ''),
            )
            return create_engine(url, connect_args={
                'authenticator': 'oauth',
                'token': token,
            })
        else:
            url = (
                f"snowflake://{config['user']}:{config['password']}"
                f"@{config['account']}/{config['database']}/{config.get('schema', 'PUBLIC')}"
                f"?warehouse={config.get('warehouse', '')}"
            )
    else:
        raise ValueError(f"Unsupported connection type: {conn_type}")

    return create_engine(url)


def introspect_schema(connection):
    """Auto-fetch table names and columns. Returns dict for schema_metadata."""
    engine = get_engine(connection)
    inspector = inspect(engine)
    schema_name = connection.config.get('schema')
    schema = {}

    for table_name in inspector.get_table_names(schema=schema_name):
        columns = []
        for col in inspector.get_columns(table_name, schema=schema_name):
            columns.append({
                'name': col['name'],
                'type': str(col['type']),
                'nullable': col.get('nullable', True),
            })
        schema[table_name] = columns

    return schema


def execute_sql(connection, sql_query):
    """Run SQL and return results as dict with columns, rows, row_count."""
    engine = get_engine(connection)
    df = pd.read_sql(text(sql_query), engine)
    rows = df.head(100).to_dict('records')
    for row in rows:
        for key, val in row.items():
            if hasattr(val, 'isoformat'):
                row[key] = val.isoformat()
            elif pd.isna(val):
                row[key] = None
    return {
        'columns': list(df.columns),
        'rows': rows,
        'row_count': len(df),
    }
