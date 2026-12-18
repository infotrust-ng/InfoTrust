from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest
from azure.core.exceptions import ResourceNotFoundError

from app.services.azure_storage import AzureBlobStorage
from app.services.storage import ObjectNotFound, StorageError


class _FakeBlob:
    def __init__(self, store, key):
        self.store = store
        self.key = key
        self.url = f"https://acct.blob.core.windows.net/container/{key}"

    def upload_blob(self, data, content_type=None, overwrite=False):
        self.store[self.key] = (data, content_type)

    def download_blob(self):
        if self.key not in self.store:
            raise ResourceNotFoundError("missing")
        data = self.store[self.key][0]

        class Download:
            def readall(self):
                return data

        return Download()

    def get_blob_properties(self):
        if self.key not in self.store:
            raise ResourceNotFoundError("missing")
        data, content_type = self.store[self.key]
        return SimpleNamespace(
            size=len(data),
            content_settings=SimpleNamespace(content_type=content_type),
        )

    def delete_blob(self):
        if self.key not in self.store:
            raise ResourceNotFoundError("missing")
        del self.store[self.key]


class _FakeContainer:
    def __init__(self, store):
        self.store = store

    def get_blob_client(self, key):
        return _FakeBlob(self.store, key)


class _FakeService:
    def __init__(self):
        self.store = {}
        self.account_name = "acct"
        self.url = "https://acct.blob.core.windows.net"
        self.credential = SimpleNamespace(
            account_key=base64.b64encode(b"0" * 32).decode()
        )

    def get_container_client(self, _name):
        return _FakeContainer(self.store)


def test_azure_blob_round_trip_and_sas():
    service = _FakeService()
    storage = AzureBlobStorage(container="election-private", service_client=service)
    storage.put_object("a/b.bin", b"payload", "application/octet-stream")
    assert storage.get_object("a/b.bin") == b"payload"
    assert storage.head_object("a/b.bin") == {
        "content_type": "application/octet-stream",
        "size_bytes": 7,
    }
    url = storage.presigned_url("a/b.bin", 60)
    assert url.startswith("https://acct.blob.core.windows.net/container/a/b.bin?")
    assert "sig=" in url and "sp=r" in url
    storage.delete_object("a/b.bin")
    with pytest.raises(ObjectNotFound):
        storage.get_object("a/b.bin")


def test_azure_blob_requires_connection_configuration():
    with pytest.raises(StorageError):
        AzureBlobStorage(container="election-private")
