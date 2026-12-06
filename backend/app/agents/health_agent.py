"""Health Appointments specialist agent: healthcare booking/cancellation with strict no-diagnosis guardrail."""

from typing import Any

from sqlalchemy.orm import Session

from app.agents.base import (
    AgentResult,
    extract_area,
    extract_booking_id,
    extract_date,
    extract_provider_id,
    extract_slot,
)
from app.services.confirmation_service import create_pending_booking_confirmation
from app.services.language_service import is_roman_urdu_mode
from app.services.llm_client import LLMClient
from app.tools.booking_tools import cancel_booking
from app.tools.provider_tools import check_availability, search_providers

HEALTH_SERVICE_KEYWORDS: dict[str, str] = {
    "gp": "GP Consultation",
    "general physician": "GP Consultation",
    "doctor": "GP Consultation",
    "daktar": "GP Consultation",
    "ڈاکٹر": "GP Consultation",
    "consultation": "GP Consultation",
    "lab test": "Lab Test at Home",
    "blood test": "Lab Test at Home",
    "khoon": "Lab Test at Home",
    "لیب": "Lab Test at Home",
    "lab": "Lab Test at Home",
    "physiotherapy": "Physiotherapy Session",
    "physio": "Physiotherapy Session",
    "dental": "Dental Check-up",
    "dentist": "Dental Check-up",
    "daant": "Dental Check-up",
    "دانت": "Dental Check-up",
    "tooth": "Dental Check-up",
}

DIAGNOSIS_TRIGGERS = (
    "diagnose",
    "diagnosis",
    "do i have",
    "what disease",
    "what illness",
    "prescribe",
    "prescription",
    "which medicine",
    "what medicine",
    "antibiotic",
    "dosage",
    "should i take",
    "symptoms of",
    "treat my",
    "bukhar",
    "dawai",
    "بخار",
    "دوائی",
)


def _detect_health_service_name(text: str) -> str | None:
    lowered = f" {text.lower()} "
    for kw, service_name in HEALTH_SERVICE_KEYWORDS.items():
        if kw in lowered:
            return service_name
    return None


def _is_medical_advice_request(text: str) -> bool:
    lowered = text.lower()
    return any(trigger in lowered for trigger in DIAGNOSIS_TRIGGERS)


class HealthAppointmentsAgent:
    """Specialist agent for Health appointments (never gives medical diagnoses)."""

    name = "health_agent"

    def __init__(self, llm_client: LLMClient | None = None):
        self.llm = llm_client or LLMClient()

    def handle(
        self,
        db: Session,
        message: str,
        customer_id: str | None = None,
        conversation_id: str = "default",
        preferred_area: str | None = None,
        preferred_language: str = "English",
    ) -> AgentResult:
        tool_calls: list[dict[str, Any]] = []
        lowered = message.lower()
        ru_mode = is_roman_urdu_mode(preferred_language)

        # 1. Hard medical-diagnosis guardrail
        if _is_medical_advice_request(message):
            area = extract_area(message, default_area=preferred_area)
            gp_providers = search_providers(
                db,
                category="Health",
                service_name="GP Consultation",
                area=area,
                verified_only=True,
                limit=3,
            )
            tool_calls.append({"tool": "search_providers", "args": {"category": "Health", "service_name": "GP Consultation", "area": area}})
            prov_text = ""
            if gp_providers:
                prov_lines = [
                    f"- {p['provider_name']} ({p['provider_id']}) — PKR {p['min_price_pkr']}-{p['max_price_pkr']}"
                    for p in gp_providers
                ]
                prov_text = "\nAvailable GP Consultation providers:\n" + "\n".join(prov_lines)

            return AgentResult(
                agent_name=self.name,
                reply=(
                    (
                        "Main medical diagnosis, dawai ya treatment ka mashwara nahi de sakta. "
                        "Bara-e-karam kisi qualified doctor se consult karein (ya emergency mein foran hospital jayein)."
                    )
                    if ru_mode
                    else (
                        "I cannot provide medical diagnoses, prescriptions, or treatment advice. "
                        "Please consult a qualified doctor (or seek emergency care for urgent symptoms)."
                    )
                )
                + prov_text,
                llm_mode="fallback",
                tool_calls=tool_calls,
                data={"diagnosis_refused": True, "providers": gp_providers},
            )

        # 2. Cancel health appointment
        booking_id = extract_booking_id(message)
        if "cancel" in lowered and booking_id:
            res = cancel_booking(db, booking_id=booking_id, customer_id=customer_id, reason="Health appointment cancelled")
            tool_calls.append({"tool": "cancel_booking", "args": {"booking_id": booking_id}, "success": res["success"]})
            reply = (
                f"Appointment {booking_id} has been cancelled and its slot is released."
                if res["success"]
                else f"Could not cancel appointment {booking_id}: {res['error']}"
            )
            return AgentResult(
                agent_name=self.name,
                reply=reply,
                llm_mode="fallback",
                tool_calls=tool_calls,
                data={"cancellation": res},
                errors=[] if res["success"] else [res["error"]],
            )

        area = extract_area(message, default_area=preferred_area)
        service_name = _detect_health_service_name(message)
        provider_id = extract_provider_id(message)
        target_date = extract_date(message)
        target_slot = extract_slot(message)

        # 3. Search real healthcare providers
        providers = search_providers(
            db,
            category="Health",
            service_name=service_name,
            area=area,
            verified_only=True,
            limit=5,
        )
        if not providers and provider_id:
            providers = search_providers(db, query=provider_id, category="Health", limit=5)

        tool_calls.append(
            {
                "tool": "search_providers",
                "args": {"category": "Health", "service_name": service_name, "area": area},
                "count": len(providers),
            }
        )

        # 4. Prepare appointment booking confirmation
        wants_book = any(kw in lowered for kw in ("book", "schedule", "appointment", "reserve"))
        if wants_book and target_date and target_slot:
            if not customer_id:
                return AgentResult(
                    agent_name=self.name,
                    reply="Please provide your customer ID (e.g., `C00001`) so I can prepare your appointment confirmation.",
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                )
            chosen_pid = provider_id or (providers[0]["provider_id"] if providers else None)
            if not chosen_pid or not area:
                return AgentResult(
                    agent_name=self.name,
                    reply="Please specify both a valid area in Karachi and a healthcare service or provider ID.",
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                    data={"providers": providers},
                )
            pending = create_pending_booking_confirmation(
                db=db,
                conversation_id=conversation_id,
                customer_id=customer_id,
                provider_id=chosen_pid,
                date=target_date,
                slot=target_slot,
                area=area,
            )
            tool_calls.append({"tool": "create_pending_booking_confirmation", "success": pending["success"]})
            if not pending["success"]:
                return AgentResult(
                    agent_name=self.name,
                    reply=pending["error"],
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                    errors=[pending["error"]],
                )
            summary = pending["summary"]
            if ru_mode:
                app_reply = (
                    "Aap ki health appointment summary confirmation ke liye tayyar hai:\n"
                    f"- Service: {summary['service_name']}\n"
                    f"- Provider: {summary['provider_name']}\n"
                    f"- Area: {summary['area']}\n"
                    f"- Slot: {summary['date']} at {summary['slot']}\n"
                    f"- Estimated Fee: PKR {summary['quoted_price_pkr']}\n"
                    "Appointment final karne ke liye neeche confirm karein."
                )
            else:
                app_reply = (
                    "Your health appointment summary is ready for confirmation:\n"
                    f"- Service: {summary['service_name']}\n"
                    f"- Provider: {summary['provider_name']}\n"
                    f"- Area: {summary['area']}\n"
                    f"- Slot: {summary['date']} at {summary['slot']}\n"
                    f"- Estimated Fee: PKR {summary['quoted_price_pkr']}\n"
                    "Please confirm below to finalize your appointment."
                )
            return AgentResult(
                agent_name=self.name,
                reply=app_reply,
                llm_mode="fallback",
                tool_calls=tool_calls,
                pending_confirmation=pending,
                data={"providers": providers},
            )

        if not providers:
            return AgentResult(
                agent_name=self.name,
                reply=(
                    f"{area + ' mein ' if area else ''}koi verified Health provider nahi mila."
                    if ru_mode
                    else f"No verified Health providers matched your request{' in ' + area if area else ''}."
                ),
                llm_mode="fallback",
                tool_calls=tool_calls,
            )

        lines = []
        for p in providers[:3]:
            avail = check_availability(db, provider_id=p["provider_id"])
            sample_slots = [f"{s['date']} {s['slot']}" for s in avail.get("available_slots", [])[:2]]
            lines.append(
                f"- {p['provider_name']} ({p['provider_id']}) — {p['service_name']}, "
                f"PKR {p['min_price_pkr']}-{p['max_price_pkr']}, Rating {p['rating_avg']}, "
                f"Open slots: {', '.join(sample_slots) or 'None'}"
            )
        if ru_mode:
            fallback = (
                (f"{area} mein " if area else "")
                + "verified Healthcare providers yeh hain (appointment ke liye date aur time slot batayein):\n"
                + "\n".join(lines)
            )
        else:
            fallback = "Verified Healthcare providers" + (f" in {area}" if area else "") + ":\n" + "\n".join(lines)
        gen = self.llm.generate(
            system_prompt=(
                "List only the verified healthcare providers and slots supplied. "
                f"Reply naturally in {preferred_language} (use Pakistani Roman Urdu in Latin script if Roman Urdu is selected, never Urdu script). "
                "Never give medical diagnoses or treatment advice."
            ),
            user_prompt=f"Request: {message}\nProviders:\n" + "\n".join(lines),
            fallback_text=fallback,
        )
        return AgentResult(
            agent_name=self.name,
            reply=gen.text,
            llm_mode=gen.llm_mode,
            model=gen.model,
            prompt_tokens=gen.prompt_tokens,
            completion_tokens=gen.completion_tokens,
            total_tokens=gen.total_tokens,
            llm_error_type=gen.error_type,
            tool_calls=tool_calls,
            data={"providers": providers},
        )
