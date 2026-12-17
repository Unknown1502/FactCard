"""Agent B: contradiction & uncertainty auditor."""
from __future__ import annotations

from dataclasses import dataclass

from app.agents import prompts
from app.agents.llm import LLMClient
from app.agents.runner import run_structured
from app.agents.schemas import AuditOutput


@dataclass
class PromptClaim:
    alias: str        # C1
    claim_id: str
    category: str
    status: str
    competitor: str
    source_title: str
    source_type: str
    retrieved: str
    published: str | None
    stale: bool
    claim_text: str
    quote: str
    review_status: str


def claims_block(claims: list[PromptClaim]) -> str:
    rows = []
    for c in claims:
        meta = f"competitor: {c.competitor}; page: {c.source_type} '{c.source_title}'; retrieved {c.retrieved}"
        if c.published:
            meta += f"; page dated {c.published}"
        if c.stale:
            meta += "; SOURCE MAY BE OUTDATED"
        rows.append(f'{c.alias} [{c.category}] [{c.status}] ({meta}; founder review: {c.review_status})\n'
                    f'  claim: {c.claim_text}\n  quote: "{c.quote}"')
    return "\n".join(rows)


def challenges_block(challenges: list[dict]) -> str:
    if not challenges:
        return "FOUNDER CHALLENGES: none\n"
    lines = [f"- [{c['kind']}] {('(about ' + c['claim_alias'] + ') ') if c.get('claim_alias') else ''}{c['text']}" for c in challenges]
    return "FOUNDER CHALLENGES (trusted context about priorities; not evidence about the competitor)\n" + "\n".join(lines) + "\n"


def audit(client: LLMClient, founder: str, claims: list[PromptClaim], challenges: list[dict], revision: int):
    user = (f"{founder}\n{challenges_block(challenges)}\nVALIDATED CLAIMS (quotes verified against stored sources by software)\n"
            f"{claims_block(claims)}\n\nTASK: Audit these claims for conflicts, conditions, outdated or insufficient evidence, and assess the "
            f"founder's hypothesis part by part. Reference claims only by their C-number.")
    return run_structured(client, "CONFLICT_AUDITOR", f"revision-{revision}", prompts.CONFLICT_AUDITOR_SYSTEM, user, AuditOutput)
