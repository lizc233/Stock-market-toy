from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class MySqlSettings:
    host: str
    port: int
    database: str
    user: str
    password: str

    @classmethod
    def from_env(cls) -> "MySqlSettings":
        return cls(
            host=os.getenv("MYSQL_HOST", "127.0.0.1"),
            port=int(os.getenv("MYSQL_PORT", "3306")),
            database=os.getenv("MYSQL_DATABASE", "a_share_research"),
            user=os.getenv("MYSQL_USER", "root"),
            password=os.getenv("MYSQL_PASSWORD", ""),
        )

    def public_dict(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "port": self.port,
            "database": self.database,
            "user": self.user,
        }


class ResearchRepository:
    def __init__(self, settings: MySqlSettings | None = None) -> None:
        self.settings = settings or MySqlSettings.from_env()

    def _connect(self):
        try:
            import pymysql
        except ImportError as exc:
            raise RuntimeError(
                "MySQL support is not installed. Run: pip install -e '.[web,cn,research]'"
            ) from exc

        return pymysql.connect(
            host=self.settings.host,
            port=self.settings.port,
            user=self.settings.user,
            password=self.settings.password,
            database=self.settings.database,
            charset="utf8mb4",
            autocommit=False,
            cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=5,
            read_timeout=10,
            write_timeout=10,
        )

    def ping(self) -> None:
        with self._connect() as connection:
            connection.ping(reconnect=False)

    def ensure_schema(self) -> None:
        schema_path = Path(__file__).resolve().parents[1] / "sql" / "mysql_schema.sql"
        statements = [
            statement.strip()
            for statement in schema_path.read_text(encoding="utf-8").split(";")
            if statement.strip()
        ]
        with self._connect() as connection:
            with connection.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement)
            connection.commit()

    def list_groups(self) -> list[dict[str, Any]]:
        sql = """
            SELECT
                g.id,
                g.name,
                g.sort_order,
                g.created_at,
                COUNT(i.id) AS item_count
            FROM watchlist_groups AS g
            LEFT JOIN watchlist_items AS i ON i.group_id = g.id
            GROUP BY g.id, g.name, g.sort_order, g.created_at
            ORDER BY g.sort_order, g.id
        """
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(sql)
            return list(cursor.fetchall())

    def create_group(self, name: str) -> dict[str, Any]:
        sql = """
            INSERT INTO watchlist_groups (name, sort_order)
            SELECT %s, COALESCE(MAX(sort_order), -1) + 1 FROM watchlist_groups
        """
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    cursor.execute(sql, (name,))
                    group_id = cursor.lastrowid
                    cursor.execute(
                        "SELECT id, name, sort_order, created_at FROM watchlist_groups WHERE id = %s",
                        (group_id,),
                    )
                    result = cursor.fetchone()
                connection.commit()
                return result
            except Exception:
                connection.rollback()
                raise

    def delete_group(self, group_id: int) -> bool:
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM watchlist_groups WHERE id = %s", (group_id,))
                    deleted = cursor.rowcount > 0
                connection.commit()
                return deleted
            except Exception:
                connection.rollback()
                raise

    def list_items(self, group_id: int) -> list[dict[str, Any]]:
        sql = """
            SELECT id, group_id, symbol, name, market, asset_type, sort_order, notes, created_at
            FROM watchlist_items
            WHERE group_id = %s
            ORDER BY sort_order, id
        """
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(sql, (group_id,))
            return list(cursor.fetchall())

    def add_item(
        self,
        group_id: int,
        symbol: str,
        name: str,
        market: str,
        asset_type: str,
        notes: str,
    ) -> dict[str, Any]:
        sql = """
            INSERT INTO watchlist_items
                (group_id, symbol, name, market, asset_type, sort_order, notes)
            SELECT %s, %s, %s, %s, %s, COALESCE(MAX(sort_order), -1) + 1, %s
            FROM watchlist_items
            WHERE group_id = %s
            ON DUPLICATE KEY UPDATE
                name = VALUES(name),
                market = VALUES(market),
                asset_type = VALUES(asset_type),
                notes = VALUES(notes),
                id = LAST_INSERT_ID(id)
        """
        values = (group_id, symbol, name, market, asset_type, notes, group_id)
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    cursor.execute(sql, values)
                    item_id = cursor.lastrowid
                    cursor.execute(
                        """
                        SELECT id, group_id, symbol, name, market, asset_type,
                               sort_order, notes, created_at
                        FROM watchlist_items WHERE id = %s
                        """,
                        (item_id,),
                    )
                    result = cursor.fetchone()
                connection.commit()
                return result
            except Exception:
                connection.rollback()
                raise

    def delete_item(self, item_id: int) -> bool:
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM watchlist_items WHERE id = %s", (item_id,))
                    deleted = cursor.rowcount > 0
                connection.commit()
                return deleted
            except Exception:
                connection.rollback()
                raise

    def reorder_items(self, group_id: int, item_ids: list[int]) -> None:
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT id FROM watchlist_items WHERE group_id = %s ORDER BY id",
                        (group_id,),
                    )
                    existing = {row["id"] for row in cursor.fetchall()}
                    if existing != set(item_ids) or len(existing) != len(item_ids):
                        raise ValueError("item_ids must contain every item in the group exactly once")
                    cursor.executemany(
                        "UPDATE watchlist_items SET sort_order = %s WHERE id = %s AND group_id = %s",
                        [(index, item_id, group_id) for index, item_id in enumerate(item_ids)],
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def save_news_articles(self, articles: list[dict[str, Any]]) -> int:
        articles = [item for item in articles if item.get("published_at") is not None]
        if not articles:
            return 0
        sql = """
            INSERT INTO research_news_articles
                (content_hash, source, title, summary, url, published_at, topics, sentiment)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                summary = VALUES(summary),
                url = VALUES(url),
                topics = VALUES(topics),
                sentiment = VALUES(sentiment)
        """
        values = [
            (
                item["content_hash"],
                item["source"],
                item["title"],
                item["summary"],
                item.get("url", ""),
                item["published_at"],
                json.dumps(item.get("topics", []), ensure_ascii=False),
                item.get("sentiment", "中性"),
            )
            for item in articles
        ]
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    affected = cursor.executemany(sql, values)
                    cursor.execute(
                        "DELETE FROM research_news_articles WHERE published_at < DATE_SUB(NOW(), INTERVAL 30 DAY)"
                    )
                connection.commit()
                return affected
            except Exception:
                connection.rollback()
                raise

    def save_topic_heat(self, trade_date: date, topics: list[dict[str, Any]]) -> None:
        if not topics:
            return
        sql = """
            INSERT INTO research_topic_heat_daily
                (trade_date, topic, news_count, source_count, discussion_count,
                 heat_score, sentiment_score)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                news_count = VALUES(news_count),
                source_count = VALUES(source_count),
                discussion_count = VALUES(discussion_count),
                heat_score = VALUES(heat_score),
                sentiment_score = VALUES(sentiment_score)
        """
        values = [
            (
                trade_date,
                item["topic"],
                item["news_count"],
                item["source_count"],
                item["discussion_count"],
                item["heat_score"],
                item["sentiment_score"],
            )
            for item in topics
        ]
        with self._connect() as connection:
            try:
                with connection.cursor() as cursor:
                    cursor.executemany(sql, values)
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def topic_heat_baselines(self, topics: list[str], before_date: date) -> dict[str, float]:
        if not topics:
            return {}
        placeholders = ", ".join(["%s"] * len(topics))
        sql = f"""
            SELECT topic, AVG(heat_score) AS baseline
            FROM research_topic_heat_daily
            WHERE topic IN ({placeholders})
              AND trade_date < %s
              AND trade_date >= DATE_SUB(%s, INTERVAL 7 DAY)
            GROUP BY topic
        """
        values = [*topics, before_date, before_date]
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(sql, values)
            return {row["topic"]: float(row["baseline"]) for row in cursor.fetchall()}

