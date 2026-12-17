"""Agent C: battlecard synthesizer."""
from __future__ import annotations

import json

from app.agents import prompts
from app.agents.auditor import PromptClaim, challenges_block, claims_block
from app.agents.llm import LLMClient
from app.agents.runner import run_structured
from app.agents.schemas import BattlecardOutput


def synthesize(client: LLMClient, founder: str, claims: list[PromptClaim], audit_summary: dict, challenges: list[dict],
               previous_summary: str | None, revision: int):
    prev = f"\nPREVIOUS BATTLECARD SUMMARY (revision {revision - 1}; revise it in light of the challenges)\n{previous_summary}\n" if previous_summary else ""
    user = (f"{founder}\n{challenges_block(challenges)}{prev}\nAVAILABLE CLAIMS (verified to exist in stored sources; cite by C-number)\n"
            f"{claims_block(claims)}\n\nAUDIT RESULTS (from the auditor stage)\n{json.dumps(audit_summary, ensure_ascii=False, indent=1)}\n\n"
            f"TASK: Write the battlecard. Cite claim IDs for every competitor-specific statement. For where_we_can_differentiate, "
            f"copy founder_fact verbatim from the founder context above.")
    return run_structured(client, "BATTLECARD_SYNTHESIZER", f"revision-{revision}", prompts.BATTLECARD_SYNTHESIZER_SYSTEM, user, BattlecardOutput)
