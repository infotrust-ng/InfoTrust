"""Azure Blob Storage implementation of the private object-store contract."""

from __future__ import annotations

import datetime as dt
import urllib.parse

from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import BlobSasPermissions, BlobServiceClient, generate_blob_sas

from app.services.storage import (
    DEFAULT_EXPIRY_SECONDS,
    ObjectNotFound,
    StorageError,
)


class AzureBlobStorage:
    """Private-container Blob Storage adapter with short-lived read SAS URLs."""

    def __init__(
        self,
        *,
        connection_string: str = "",
        container: str,
        service_client: BlobServiceClient | None = None,
    ) -> None:
        if service_client is None:
            if not connection_string.strip():
                raise StorageError("AZURE_STORAGE_CONNECTION_STRING is required")
            try:
                service_client = BlobServiceClient.from_connection_string(connection_string)
            except Exception as exc:  # noqa: BLE001 - map vendor error to storage error
                raise StorageError("Azure Blob Storage configuration is invalid") from exc
        if not container.strip():
            raise StorageError("AZURE_STORAGE_CONTAINER is required")
        self._service = service_client
        self.container = container
        self._container_client = service_client.get_container_client(container)
        self._account_name = getattr(service_client, "account_name", None)
        credential = getattr(service_client, "credential", None)
        self._account_key = getattr(credential, "account_key", None)
        self._account_url = getattr(service_client, "url", None)

    def _blob(self, key: str):
        if not key:
            raise StorageError("object key is required")
        return self._container_client.get_blob_client(key)

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        try:
            self._blob(key).upload_blob(data, content_type=content_type, overwrite=True)
        except StorageError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise StorageError("object upload failed") from exc

    def get_object(self, key: str) -> bytes:
        try:
            return self._blob(key).download_blob().readall()
        except ResourceNotFoundError as exc:
            raise ObjectNotFound(key) from exc
        except Exception as exc:  # noqa: BLE001
            raise StorageError("object download failed") from exc

    def head_object(self, key: str) -> dict[str, object]:
        try:
            properties = self._blob(key).get_blob_properties()
        except ResourceNotFoundError as exc:
            raise ObjectNotFound(key) from exc
        except Exception as exc:  # noqa: BLE001
            raise StorageError("object metadata lookup failed") from exc
        content_settings = getattr(properties, "content_settings", None)
        return {
            "content_type": getattr(content_settings, "content_type", None),
            "size_bytes": int(getattr(properties, "size", 0) or 0),
        }

    def delete_object(self, key: str) -> None:
        try:
            self._blob(key).delete_blob()
        except ResourceNotFoundError as exc:
            raise ObjectNotFound(key) from exc
        except Exception as exc:  # noqa: BLE001
            raise StorageError("object deletion failed") from exc

    def presigned_url(self, key: str, expires_seconds: int = DEFAULT_EXPIRY_SECONDS) -> str:
        if not self._account_name or not self._account_key:
            raise StorageError("Azure Blob SAS signing is not configured")
        if expires_seconds <= 0:
            raise StorageError("expires_seconds must be positive")
        blob = self._blob(key)
        start = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
        sas = generate_blob_sas(
            account_name=self._account_name,
            container_name=self.container,
            blob_name=key,
            account_key=self._account_key,
            permission=BlobSasPermissions(read=True),
            expiry=dt.datetime.now(dt.UTC) + dt.timedelta(seconds=expires_seconds),
            start=start,
        )
        return f"{blob.url}?{sas}"

    def close(self) -> None:
        close = getattr(self._service, "close", None)
        if callable(close):
            close()
