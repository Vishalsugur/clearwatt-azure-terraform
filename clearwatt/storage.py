"""Where the data goes: Azure Blob Storage in the cloud, a local folder for development and tests."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Protocol

import pandas as pd

from clearwatt.config import Settings

CONTAINERS = ("raw", "clean", "rejected", "runs")


class Store(Protocol):
    def write_bytes(self, container: str, path: str, data: bytes) -> str: ...


class LocalStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def write_bytes(self, container: str, path: str, data: bytes) -> str:
        target = self.root / container / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)


class BlobStore:
    """Writes with the Function's managed identity, so no storage keys live in the code."""

    def __init__(self, account_url: str):
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobServiceClient

        self.client = BlobServiceClient(account_url=account_url, credential=DefaultAzureCredential())

    def write_bytes(self, container: str, path: str, data: bytes) -> str:
        blob = self.client.get_blob_client(container=container, blob=path)
        blob.upload_blob(data, overwrite=True)
        return blob.url


def store_from_settings(settings: Settings) -> Store:
    if settings.local_data_dir:
        return LocalStore(settings.local_data_dir)
    return BlobStore(settings.data_account_url)  # type: ignore[arg-type]


def parquet_bytes(frame: pd.DataFrame) -> bytes:
    buffer = io.BytesIO()
    frame.to_parquet(buffer, index=False)
    return buffer.getvalue()


def json_bytes(obj: object) -> bytes:
    return json.dumps(obj, ensure_ascii=False, default=str, indent=2).encode("utf-8")
