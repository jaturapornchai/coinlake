from collections.abc import Sequence
from typing import Any

import clickhouse_connect
from clickhouse_connect.driver.client import Client

from .config import Settings


class ClickHouseStore:
    def __init__(self, settings: Settings) -> None:
        self.client: Client = clickhouse_connect.get_client(
            host=settings.clickhouse_host,
            port=settings.clickhouse_port,
            username=settings.clickhouse_user,
            password=settings.clickhouse_password,
            database=settings.clickhouse_database,
        )

    def insert(
        self, table: str, rows: Sequence[Sequence[Any]], columns: Sequence[str]
    ) -> None:
        if rows:
            self.client.insert(table, rows, column_names=columns)

    def rows(
        self, query: str, parameters: dict[str, Any] | None = None
    ) -> list[tuple[Any, ...]]:
        return list(self.client.query(query, parameters=parameters).result_rows)
