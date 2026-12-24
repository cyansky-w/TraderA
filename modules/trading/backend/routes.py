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

    @routes.post("/selection/refresh")
    async def refresh(request: Request):
        ws = request.headers.get("x-talyx-workspace")
        if ws not in service.windows() or ws not in service.selected or service.current.mode != "live_sim":
            return JSONResponse({"error":"请选择期货图表"}, status_code=409)
        await service.resolve(ws,service.selected[ws])
        async with service.lock:
            target = service.targets.get(ws)
            if target in service.streams and service.streams[target][2].status=="disconnected":
                service.stop_stream(target)
                service.failures.pop(target,None)
                await service.reconcile()
        return {}

    @routes.post("/demo/control")
    async def control(body: Control, request: Request):
        try:
            return await service.control(request.headers.get("x-talyx-workspace"),body)
        except (ContractError, ValueError, TimeoutError) as err:
            return JSONResponse({"error":str(err) or "行情确认超时，请重试"},status_code=409)
    return routes
