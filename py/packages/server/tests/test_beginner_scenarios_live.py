"""Collect a real-model transcript for semantic grading of each beginner case.

Run with AODEV_GUIDE_EVAL_MODEL set to a supported local Ollama model and -s for
the per-case JSON records. The test validates
the evaluation harness and records model failures for an independent semantic
review. A passing pytest run does not certify the model's answers.
"""

from __future__ import annotations

import json
import os
import time

import pytest
from aodev_inference.ollama.backend import OllamaBackend
from aodev_server.skill_discovery import discover_built_in_skills
from test_beginner_scenarios import (
    BACKEND,
    BUILT_IN_ROOTS,
    SCENARIOS,
    STEP_LIMIT,
    FixtureCatalog,
    offered_skills,
    read_trace,
    run_case,
)

MODEL = os.getenv("AODEV_GUIDE_EVAL_MODEL")
BASE_URL = "http://127.0.0.1:11434"
OPTIONS = {"temperature": 0, "num_ctx": 8192, "num_predict": 700}
CASE_TIME_LIMIT = 120


class EvaluationBackend(FixtureCatalog, OllamaBackend):
    def __init__(self):
        super().__init__(
            backend_id=BACKEND,
            base_url=BASE_URL,
            model=MODEL,
            think=False,
            options=OPTIONS,
            keep_alive="10m",
            read_timeout=45,
        )
        self.requests = []

    async def stream(self, request):
        self.requests.append(request)
        async for chunk in super().stream(request):
            yield chunk


@pytest.mark.live
@pytest.mark.skipif(not MODEL, reason="set AODEV_GUIDE_EVAL_MODEL to run local inference")
@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda item: item.id)
async def test_beginner_scenario_live(scenario, tmp_path):
    backend = EvaluationBackend()
    start = time.monotonic()
    turn, messages = await run_case(scenario, tmp_path, backend, MODEL, CASE_TIME_LIMIT)
    offered = offered_skills(backend.requests[0]) if backend.requests else {}
    trace = read_trace(messages)
    installed = {
        item.skill.id: item.skill.body for item in discover_built_in_skills(BUILT_IN_ROOTS)
    }
    loaded = [
        name
        for call, result in trace
        if call.name == "load_skill"
        for name, skill_id in offered.items()
        if skill_id in installed
        and call.arguments.get("skill_id") == skill_id
        and result == installed[skill_id]
    ]
    final = messages[-1] if turn["status"] == "finished" and messages else None
    answer = final.text if final is not None and final.role == "assistant" else ""
    record = {
        "case": scenario.id,
        "required": scenario.required,
        "model": MODEL,
        "backend": BACKEND,
        "options": OPTIONS,
        "think": False,
        "max_steps": STEP_LIMIT,
        "time_limit": CASE_TIME_LIMIT,
        "seconds": round(time.monotonic() - start, 2),
        "status": turn["status"],
        "reason": turn.get("reason"),
        "detail": turn.get("detail"),
        "expected_guide": scenario.guide,
        "offered": list(offered),
        "loaded": loaded,
        "calls": [
            {
                "tool": call.name,
                "args": dict(call.arguments),
                "result": None if call.name == "load_skill" else result,
            }
            for call, result in trace
        ],
        "answer": answer,
    }
    print("GUIDE_EVAL " + json.dumps(record, ensure_ascii=False), flush=True)
    assert backend.requests, "the real backend never received the prompt"
    assert scenario.guide in offered
