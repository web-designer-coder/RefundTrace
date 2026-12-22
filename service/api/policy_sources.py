"""Read a cited, currently applicable policy page in the requesting tenant."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path

from service.auth import CurrentActor
from service.models import ID
from service.policy_search import lock_corpus

router = APIRouter(prefix="/v1/policy-sources", tags=["Policy citations"])


@router.get("/{document_id}/pages/{page_number}")
def get_page(document_id: ID, page_number: Annotated[int, Path(ge=1)], actor: CurrentActor):
    actor.require("reviewer", "approver", "admin")
    lock_corpus(actor.conn, actor.tenant)
    result = actor.conn.execute(
        """SELECT d.id AS document_id,d.document_key,d.title,d.version,d.effective_from,
           p.page_number,p.extracted_text
           FROM current_policy_documents d
           JOIN policy_page p ON (p.tenant_id,p.document_id)=(d.tenant_id,d.id)
           WHERE d.tenant_id=%s AND d.id=%s AND p.page_number=%s AND p.readable""",
        (actor.tenant, document_id, page_number),
    ).fetchone()
    if result is None:
        raise HTTPException(
            404, "The cited policy page is unavailable. Run the investigation again."
        )
    return result
