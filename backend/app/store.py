"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3
from typing import Any

from app.seed import SEED_ROWS


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            # 跨模块的实物身份核对凭证：馆藏核对回执、编号更正申请（含幂等记录）。
            db.execute(
                "CREATE TABLE IF NOT EXISTS docs (kind TEXT PRIMARY KEY, payload TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, records = active
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    # ---- 凭证文档（核对回执 / 更正申请）----

    @staticmethod
    def _read_docs(db, kind):
        row = db.execute("SELECT payload FROM docs WHERE kind=?", (kind,)).fetchone()
        return json.loads(row[0]) if row else []

    def docs(self, kind: str) -> list[dict[str, Any]]:
        """读取一类凭证；若当前处于模块写事务中，复用其连接以读到未提交变更。"""
        active = self.active.get()
        if active is not None:
            return self._read_docs(active[0], kind)
        with closing(self.connect()) as db:
            return self._read_docs(db, kind)

    def save_docs(self, kind: str, records: list[dict[str, Any]]) -> None:
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO docs(kind, payload) VALUES (?,?) "
                "ON CONFLICT(kind) DO UPDATE SET payload=excluded.payload",
                (kind, json.dumps(records, ensure_ascii=False)),
            )

    @contextmanager
    def edit_docs(self, kind: str):
        """凭证列表的独立写事务，用法与 edit(module) 相同。"""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self._read_docs(db, kind)
            token = self.active.set((db, f"doc:{kind}", records))
            try:
                yield records
                db.execute(
                    "INSERT INTO docs(kind, payload) VALUES (?,?) "
                    "ON CONFLICT(kind) DO UPDATE SET payload=excluded.payload",
                    (kind, json.dumps(records, ensure_ascii=False)),
                )
            finally:
                self.active.reset(token)

    def append_doc(self, kind: str, record: dict[str, Any]) -> None:
        """追加一条凭证；若外层已有模块写事务，则加入同一事务保证原子提交。"""
        active = self.active.get()
        if active is None:
            with self.edit_docs(kind) as records:
                records.append(record)
            return
        db = active[0]
        records = self._read_docs(db, kind)
        records.append(record)
        db.execute(
            "INSERT INTO docs(kind, payload) VALUES (?,?) "
            "ON CONFLICT(kind) DO UPDATE SET payload=excluded.payload",
            (kind, json.dumps(records, ensure_ascii=False)),
        )

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
