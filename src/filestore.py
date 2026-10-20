"""JSON-file BaseStore for LOCAL prototype runs only. Mimics the platform-injected
store (get_store) so interruption/resume across processes can be tested offline.
Not part of the production agent."""
import asyncio
import json
import os
from datetime import datetime, timezone

from langgraph.store.base import (BaseStore, GetOp, Item, ListNamespacesOp, PutOp,
                                  SearchItem, SearchOp)


class FileStore(BaseStore):
    def __init__(self, path: str):
        self.path = path
        self._lock = asyncio.Lock()
        if not os.path.exists(path):
            self._write({})

    def _read(self) -> dict:
        with open(self.path) as f:
            return json.load(f)

    def _write(self, d: dict) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f)
        os.replace(tmp, self.path)

    @staticmethod
    def _k(ns, key) -> str:
        return "/".join(ns) + "::" + key

    @staticmethod
    def _item(ns, key, value):
        now = datetime.now(timezone.utc)
        return Item(namespace=tuple(ns) if isinstance(ns, (list, tuple)) else tuple(ns.split("/")),
                    key=key, value=value, created_at=now, updated_at=now)

    def batch(self, ops):  # sync path unused by the async prototype
        raise NotImplementedError("FileStore is async-only in the prototype")

    async def abatch(self, ops):
        results = []
        async with self._lock:
            data = self._read()
            for op in ops:
                if isinstance(op, GetOp):
                    rec = data.get(self._k(op.namespace, op.key))
                    results.append(self._item(op.namespace, op.key, rec) if rec is not None else None)
                elif isinstance(op, PutOp):
                    if op.value is None:
                        data.pop(self._k(op.namespace, op.key), None)  # deletion supported
                    else:
                        data[self._k(op.namespace, op.key)] = dict(op.value)
                    results.append(None)
                elif isinstance(op, SearchOp):
                    prefix = "/".join(op.namespace_prefix)
                    items = []
                    for k, v in data.items():
                        ns, _, key = k.rpartition("::")
                        if not prefix or ns == prefix or ns.startswith(prefix + "/"):
                            if op.filter and not all(v.get(fk) == fv for fk, fv in op.filter.items()):
                                continue
                            it = self._item(ns, key, v)
                            items.append(SearchItem(namespace=it.namespace, key=it.key, value=it.value,
                                                    created_at=it.created_at, updated_at=it.updated_at,
                                                    score=None))
                    items.sort(key=lambda i: i.key)
                    results.append(items[op.offset: op.offset + op.limit])
                elif isinstance(op, ListNamespacesOp):
                    results.append([])  # unused in prototype
                else:
                    results.append(None)
            self._write(data)
        return results
