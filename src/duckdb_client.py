import duckdb
import threading
from typing import List, Dict, Any, Optional, Callable
from config import config


class DuckDBClient:
    def __init__(self):
        self.db_path = config["duckdb"]["db_path"]
        self.table_name = config["duckdb"]["table_name"]
        self._local = threading.local()
        self._init_database()

    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        if not hasattr(self._local, 'conn'):
            self._local.conn = duckdb.connect(self.db_path)
        return self._local.conn

    def _init_database(self) -> None:
        conn = duckdb.connect(self.db_path)
        try:
            conn.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.table_name} (
                    symbol VARCHAR,
                    timestamp TIMESTAMP,
                    price DOUBLE,
                    volume BIGINT,
                    factors MAP(VARCHAR, DOUBLE),
                    PRIMARY KEY (symbol, timestamp)
                )
            """)
            conn.execute(f"CREATE INDEX IF NOT EXISTS idx_symbol_timestamp ON {self.table_name}(symbol, timestamp)")
        finally:
            conn.close()

    def register_udf(self, name: str, func: Callable, return_type: str, parameters: List[str]) -> None:
        self.conn.create_function(name, func, parameters=parameters, return_type=return_type)

    def insert_factor_data(self, data: List[Dict[str, Any]]) -> None:
        if not data:
            return
        
        self.conn.executemany(f"""
            INSERT OR REPLACE INTO {self.table_name}
            (symbol, timestamp, price, volume, factors)
            VALUES (?, ?, ?, ?, ?)
        """, [(
            d["symbol"],
            d["timestamp"],
            d["price"],
            d["volume"],
            d["factors"]
        ) for d in data])

    def query_factors(
        self,
        symbol: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
        factor_names: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        query = f"SELECT * FROM {self.table_name} WHERE symbol = ?"
        params = [symbol]

        if start:
            query += " AND timestamp >= ?"
            params.append(start)
        if end:
            query += " AND timestamp <= ?"
            params.append(end)

        query += " ORDER BY timestamp ASC"

        result = self.conn.execute(query, params).fetchall()
        columns = [desc[0] for desc in self.conn.description]

        return [dict(zip(columns, row)) for row in result]

    def get_recent_ticks(self, symbol: str, limit: int = 100) -> List[Dict[str, Any]]:
        result = self.conn.execute(f"""
            SELECT * FROM {self.table_name}
            WHERE symbol = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, [symbol, limit]).fetchall()
        
        columns = [desc[0] for desc in self.conn.description]
        return [dict(zip(columns, row)) for row in reversed(result)]

    def close(self) -> None:
        if hasattr(self._local, 'conn'):
            self._local.conn.close()


duckdb_client = DuckDBClient()
