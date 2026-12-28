"""
Tool app registry.

Each app module exposes a register(mcp) function that decorates tools
onto the shared FastMCP instance.
"""

from mcpserver.tools import (
    azuresql,
    bigquery,
    cloudwatch,
    cosmosdb,
    dynamodb,
    firestore,
    jira,
    mongodb,
    mysql,
    postgres,
    qdrant,
    realtimedb,
    snowflake,
    tableau,
)

APPS = {
    # Service / log tools
    "cloudwatch": cloudwatch,
    "jira":       jira,
    "tableau":    tableau,
    # Relational databases
    "snowflake":  snowflake,
    "azuresql":   azuresql,
    "bigquery":   bigquery,
    "postgres":   postgres,
    "mysql":      mysql,
    # NoSQL databases
    "cosmosdb":   cosmosdb,
    "mongodb":    mongodb,
    "dynamodb":   dynamodb,
    "firestore":  firestore,
    "realtimedb": realtimedb,
    # Vector store (RAG)
    "qdrant":     qdrant,
}
