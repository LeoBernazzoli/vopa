import uuid

import pytest

from backend.models.document import Document
from backend.models.document_image_asset import DocumentImageAsset
from backend.services.visual_asset_resolver import resolve_visual_asset_ref


class _FakeMinioResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    async def read(self) -> bytes:
        return self._payload

    def close(self) -> None:
        return None

    def release_conn(self) -> None:
        return None


@pytest.mark.asyncio
async def test_resolve_visual_asset_ref_uses_document_image_asset_id_as_lookup(
    db,
    test_user,
    mock_minio,
    monkeypatch,
):
    document = Document(
        user_id=test_user.id,
        org_id=test_user.zitadel_org_id,
        filename="visual.pdf",
        original_filename="visual.pdf",
        mime_type="application/pdf",
        size_bytes=2048,
        minio_path=f"{test_user.id}/documents/{uuid.uuid4()}/visual.pdf",
        status="ready",
    )
    db.add(document)
    await db.commit()
    await db.refresh(document)

    image = DocumentImageAsset(
        document_id=document.id,
        user_id=test_user.id,
        image_id="img-raw-001",
        page=3,
        image_index=0,
        heading="Schema MFA",
        sha256="a" * 64,
        minio_path="images/mfa.png",
        mime_type="image/png",
        width=640,
        height=360,
        analysis_status="ready",
        analysis_confidence=0.93,
        description_short="Schema MFA sintetico",
        candidate_entities=["Login", "MFA"],
    )
    db.add(image)
    await db.commit()
    await db.refresh(image)

    mock_minio.get_object.return_value = _FakeMinioResponse(b"png-bytes")

    async def fake_get_image_url(_minio, _path):
        return "http://minio.local/presigned"

    monkeypatch.setattr("backend.services.visual_asset_resolver.get_image_url", fake_get_image_url)

    ref = type(
        "VisualRef",
        (),
        {
            "document_image_asset_id": str(image.id),
            "caption": "Caption override",
            "alt_text": "Alt override",
            "source_heading": "Heading override",
        },
    )()

    resolved = await resolve_visual_asset_ref(
        db=db,
        minio=mock_minio,
        ref_or_id=ref,
        include_bytes=True,
        include_presigned_url=True,
    )

    assert resolved.document_image_asset_id == str(image.id)
    assert resolved.image_id == "img-raw-001"
    assert resolved.source_document_id == str(document.id)
    assert resolved.caption == "Caption override"
    assert resolved.alt_text == "Alt override"
    assert resolved.source_heading == "Heading override"
    assert resolved.presigned_url == "http://minio.local/presigned"
    assert resolved.bytes_data == b"png-bytes"
