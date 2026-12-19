from fastapi import Request

from src.audit.recorder import ClientInfo
from src.rate_limit import client_address


def get_client_info(request: Request) -> ClientInfo:
    return ClientInfo(
        ip=client_address(request), user_agent=request.headers.get("user-agent")
    )
