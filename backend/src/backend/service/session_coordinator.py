"""Session-scoped coordinator subprocess and ReAct-style agent dispatch."""
import asyncio
import json
import multiprocessing
import os
from typing import Any

from backend.service.openrouter_chat_service import generate_openrouter_reply

_processes: dict[str, tuple[multiprocessing.Process, Any, Any]] = {}
_MAX_STEPS = 3


def _coordinator_worker(requests: Any, responses: Any, supervisor_instructions: str) -> None:
    """Long-lived OS process; shared session state lives in this process."""
    state: dict[str, Any] = {"observations": []}
    
    while True:
        item = requests.get()
        if item is None:
            return
        state["observations"].clear()
        state["hotel_id"] = item["hotel_id"]
        state["catalog"] = item["catalog"]
        state["messages"] = item["messages"]

        # The model determines routing from descriptions; private chain-of-thought
        # is neither requested nor persisted. Structured action records are kept.
        system = {"role": "user", "content":
            f"Agent catalog: {json.dumps(state['catalog'], ensure_ascii=False)}\n"
            f"Guest conversation: {json.dumps(state['messages'], ensure_ascii=False)}"}
            
        responses.put({"reply": "", "state": state, "system": system,
                       "supervisor_instructions": supervisor_instructions})


async def _model(messages: list[dict[str, str]]) -> str:
    return await generate_openrouter_reply(messages)


async def coordinator_reply(db: Any, hotel_id: int, session_id: str,
                            messages: list[dict[str, str]]) -> str:
    collection = db["agents"]
    cursor = collection.find({"status": "live", "$or": [
        {"agent_type": {"$in": ["default", "supervisor"]}},
        {"agent_type": "specialized", "hotel_id": hotel_id},
    ]}).sort("name", 1)

    agents = await cursor.to_list(length=100)
    supervisor = next((a for a in agents if a.get("name", "").strip().casefold() == "supervisor"
                       and a.get("agent_type") == "supervisor"), None)
    if supervisor is None or not str(supervisor.get("instructions", "")).strip():
        raise RuntimeError("A live Supervisor agent with instructions is required.")
    catalog = [{k: a.get(k) for k in ("name", "description", "instructions", "agent_type", "tools")}
               for a in agents]
    
    key = f"{hotel_id}:{session_id}"
    entry = _processes.get(key)
    if not entry or not entry[0].is_alive():
        ctx = multiprocessing.get_context("spawn")
        requests, responses = ctx.Queue(), ctx.Queue()
        proc = ctx.Process(target=_coordinator_worker,
                           args=(requests, responses, supervisor["instructions"]), daemon=True)
        proc.start()
        entry = (proc, requests, responses)
        _processes[key] = entry
        await db["chat_sessions"].update_one({"hotel_id": hotel_id, "session_id": session_id},
            {"$set": {"coordinator": {"pid": proc.pid, "status": "running"}}}, upsert=True)
        
    proc, requests, responses = entry
    requests.put({"hotel_id": hotel_id, "catalog": catalog, "messages": messages})
    payload = await asyncio.to_thread(responses.get)
    decision = await _model([
        {"role": "user", "content": payload["supervisor_instructions"]},
        payload["system"],
    ])
    
    # ReAct action: dispatch to catalog-selected agent; worker runs in a thread.
    lines = decision.splitlines()
    try:
        directive = json.loads(lines[0])
    except (ValueError, IndexError):
        directive = None
    if isinstance(directive, dict) and directive.get("delegate"):
        agent = next((a for a in agents if a.get("name") == directive["delegate"]), None)
        if agent:
            worker_messages = [{"role": "user", "content":
                f"Instructions: {agent.get('instructions','')}\nTask: {directive.get('task','')}\n"
                f"Tools available by description (approved only): {json.dumps([t for t in agent.get('tools',[]) if t.get('approval_status') == 'approved'])}"}]
            observation = await asyncio.to_thread(lambda: asyncio.run(_model(worker_messages)))
            # One bounded observation/action cycle; coordinator writes guest answer.
            return await _model([{"role": "user", "content": f"Guest conversation: {json.dumps(messages)}\nAgent result: {observation}\nWrite the final guest reply."}])
    return "\n".join(lines[1:]).strip() or decision
