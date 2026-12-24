from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from typing import Literal
from talyx_sdk import ContractError
from talyx_sdk.declare import Model


class Control(Model):
    sessionId: str
    command: Literal["next","reset","retry","status"]
    scenario: str = ""
    stepId: str


def router(service):
    routes = FastAPI()

    @routes.post("/demo/control")
    async def control(body: Control, request: Request):
        try:
            return await service.control(request.headers.get("x-talyx-workspace"),body)
        except (ContractError, ValueError, TimeoutError) as err:
            return JSONResponse({"error":str(err) or "行情确认超时，请重试"},status_code=409)
    return routes
