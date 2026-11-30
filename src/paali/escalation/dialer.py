"""Placing an escalation call: through the SIP trunk, or by ringing the browser demo.

The policy is checked here, right before dialling, whatever the scheduler decided: only a
registered contact on the allowlist (or any registered contact when DIAL_ANY_NUMBER is set
for production) is ever dialled. A refused call is logged as such, and the ladder moves on.
"""

import json
import logging
from typing import Protocol

from livekit import api

from paali.domain.events import EscalationCallOutcome
from paali.log.plantlog import PlantLog
from paali.settings import Settings

logger = logging.getLogger(__name__)

ESCALATION_FLOW = "escalation_call"


class Dials(Protocol):
    async def dial(self, log: PlantLog, call_id: str) -> None: ...


class BrowserDialer:
    """The try-it page: the call 'rings' in the supervisor panel; answering joins the agent."""

    async def dial(self, log: PlantLog, call_id: str) -> None:
        return None


class SipDialer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def dial(self, log: PlantLog, call_id: str) -> None:
        call = log.state.calls[call_id]
        phone = await log.store.phone(log.plant_id, call.person_id)
        if (
            not phone
            or not self._settings.may_dial(phone)
            or not self._settings.sip_outbound_trunk_id
        ):
            await log.record(
                EscalationCallOutcome(
                    call_id=call_id,
                    outcome="refused_by_policy",
                    detail="no number, not on the allowlist, or no trunk",
                ),
                actor="system:dialer",
            )
            return
        s = self._settings
        room = f"paali-call-{call_id}"
        async with api.LiveKitAPI(
            s.livekit_url,
            s.livekit_api_key.get_secret_value(),
            s.livekit_api_secret.get_secret_value(),
        ) as lk:
            await lk.agent_dispatch.create_dispatch(
                api.CreateAgentDispatchRequest(
                    agent_name=s.agent_name,
                    room=room,
                    metadata=json.dumps(
                        {
                            "flow": ESCALATION_FLOW,
                            "plant_id": log.plant_id,
                            "call_id": call_id,
                            "dial": True,
                        }
                    ),
                )
            )
        logger.info("escalation_dispatched call=%s", call_id)
