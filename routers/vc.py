from fastapi import APIRouter, Depends, HTTPException, status
from models.inventory import RequestIssueResponse, Request
from models.stock import CountsResponse
from models.enums import RequestStatus
from typing import List

router = APIRouter(prefix="/vc", tags=["VC"])


def build_request_response(request: Request) -> RequestIssueResponse:
    return RequestIssueResponse(
        request_id=str(request.id),
        campus_name=request.campus_name,
        date_of_request=request.date_of_request,
        status=request.status.value,
        reason=request.reason,
        items=[{"item_name": item.item_name, "qty": item.qty} for item in request.items or []],
        issued=[
            {"item_name": issue.item_name, "qty": issue.qty, "Item_Type": issue.Item_Type}
            for issue in request.issued or []
        ]
    )

@router.get("/all_requests", response_model=List[RequestIssueResponse])
async def get_all_requests():
    requests = await Request.find_all(fetch_links=True).sort("date_of_request").to_list()
    return [build_request_response(r) for r in requests]


@router.get("/all_approved", response_model=List[RequestIssueResponse])
async def get_all_approved():
    requests = await Request.find(Request.status == RequestStatus.APPROVED, fetch_links=True).to_list()
    return [build_request_response(r) for r in requests]

@router.get("/all_rejected", response_model=List[RequestIssueResponse])
async def get_all_rejected():
    requests = await Request.find(Request.status == RequestStatus.REJECTED, fetch_links=True).to_list()
    return [build_request_response(r) for r in requests]

@router.get("/all_pending", response_model=List[RequestIssueResponse])
async def get_all_pending():
    requests = await Request.find(Request.status == RequestStatus.PENDING, fetch_links=True).to_list()
    return [build_request_response(r) for r in requests]

@router.get("/counts", response_model=CountsResponse)
async def get_counts():
    approved_count = await Request.find(Request.status == RequestStatus.APPROVED).count()
    rejected_count = await Request.find(Request.status == RequestStatus.REJECTED).count()
    pending_count = await Request.find(Request.status == RequestStatus.PENDING).count()

    return CountsResponse(
        Approved=approved_count,
        Rejected=rejected_count,
        Pending=pending_count
    )
