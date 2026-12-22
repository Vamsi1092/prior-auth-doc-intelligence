import uuid

from fastapi import APIRouter

from priorauth.api.deps import SessionDep
from priorauth.api.schemas import DocumentOut, SegmentList, SegmentOut
from priorauth.services import documents

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("/{document_id}/segments", response_model=SegmentList)
def get_segments(document_id: uuid.UUID, session: SessionDep) -> SegmentList:
    document = documents.get_document(session, document_id)
    segments = documents.get_segments(session, document_id)
    return SegmentList(
        document=DocumentOut.model_validate(document),
        segments=[
            SegmentOut(
                id=s.id,
                ordinal=s.ordinal,
                page_number=s.page_number,
                section_label=s.section_label,
                text=s.canonical_text,
                doc_char_start=s.doc_char_start,
                doc_char_end=s.doc_char_end,
                text_hash=s.text_hash,
            )
            for s in segments
        ],
    )
