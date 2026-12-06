"""Home Services specialist agent: provider discovery, availability, pending bookings, and cancellation."""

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
from app.tools.booking_tools import cancel_booking, get_booking_history
from app.tools.provider_tools import check_availability, search_providers

HOME_SERVICE_KEYWORDS: dict[str, str] = {
    "ac repair": "AC Repair",
    "ac ": "AC Repair",
    "air conditioner": "AC Repair",
    "اے سی": "AC Repair",
    "electrician": "Electrician",
    "electrical": "Electrician",
    "wiring": "Electrician",
    "bijli": "Electrician",
    "بجلی": "Electrician",
    "الیکٹریشن": "Electrician",
    "plumber": "Plumber",
    "plumbing": "Plumber",
    "leak": "Plumber",
    "pipe": "Plumber",
    "paani": "Plumber",
    "nal ": "Plumber",
    "پلمبر": "Plumber",
    "deep cleaning": "Deep Cleaning",
    "cleaning": "Deep Cleaning",
    "cleaner": "Deep Cleaning",
    "safai": "Deep Cleaning",
    "صفائی": "Deep Cleaning",
    "carpenter": "Carpenter",
    "woodwork": "Carpenter",
    "furniture": "Carpenter",
    "barhai": "Carpenter",
    "بڑھئی": "Carpenter",
    "pest control": "Pest Control",
    "pest": "Pest Control",
    "termite": "Pest Control",
    "keere": "Pest Control",
}


def _detect_home_service_name(text: str) -> str | None:
    lowered = f" {text.lower()} "
    for kw, service_name in HOME_SERVICE_KEYWORDS.items():
        if kw in lowered:
            return service_name
    return None


class HomeServicesAgent:
    """Specialist agent for discovering and booking/cancelling home services."""

    name = "home_services_agent"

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

        # 1. Cancel booking flow
        booking_id = extract_booking_id(message)
        wants_cancel = any(kw in lowered for kw in ("cancel", "mansookh", "منسوخ"))
        if wants_cancel and booking_id:
            res = cancel_booking(db, booking_id=booking_id, customer_id=customer_id, reason="User requested cancellation")
            tool_calls.append({"tool": "cancel_booking", "args": {"booking_id": booking_id}, "success": res["success"]})
            if res["success"]:
                fallback = (
                    f"Booking {booking_id} cancel kar di gayi hai aur iska time slot release ho gaya hai."
                    if ru_mode
                    else f"Booking {booking_id} has been cancelled and its time slot has been released."
                )
            else:
                fallback = (
                    f"Booking {booking_id} cancel nahi ho saki: {res['error']}"
                    if ru_mode
                    else f"Could not cancel booking {booking_id}: {res['error']}"
                )
            gen = self.llm.generate(
                system_prompt=(
                    f"Summarize the booking cancellation result accurately in {preferred_language} "
                    "(use natural Pakistani Roman Urdu in Latin script if Roman Urdu is selected) without inventing details."
                ),
                user_prompt=f"User: {message}\nResult: {res}",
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
                data={"cancellation": res},
                errors=[] if res["success"] else [res["error"]],
            )
        if wants_cancel and not booking_id:
            if not customer_id:
                return AgentResult(
                    agent_name=self.name,
                    reply=(
                        "Booking cancel karne ke liye bara-e-karam pehle sign in karein."
                        if ru_mode
                        else "Please sign in first so I can look up and cancel your booking."
                    ),
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                )
            history = get_booking_history(db, customer_id=customer_id, limit=5)
            tool_calls.append({"tool": "get_booking_history", "args": {"customer_id": customer_id}, "count": len(history)})
            active = [b for b in history if b["status"] in ("Confirmed", "Pending")]
            if not active:
                reply = (
                    "Aap ke account mein is waqt koi active booking cancel karne ke liye mojood nahi hai."
                    if ru_mode
                    else "You do not have any active bookings to cancel right now."
                )
            else:
                items = "\n".join(
                    f"- {b['booking_id']}: {b['service_name']} ({b['provider_name']}) — {b['scheduled_for']} ({b['status']})"
                    for b in active
                )
                reply = (
                    f"Bara-e-karam batayein aap kaunsi booking cancel karna chahte hain (maslan `Cancel {active[0]['booking_id']}`):\n{items}"
                    if ru_mode
                    else f"Please specify which booking ID you want to cancel (for example `Cancel {active[0]['booking_id']}`):\n{items}"
                )
            return AgentResult(
                agent_name=self.name,
                reply=reply,
                llm_mode="fallback",
                tool_calls=tool_calls,
                data={"bookings": active},
            )

        # 2. Booking history flow
        if any(
            kw in lowered
            for kw in (
                "history",
                "my bookings",
                "past bookings",
                "previous bookings",
                "meri booking",
                "booking dikhao",
                "booking ka status",
                "status kya hai",
                "booking status",
                "بکنگ",
            )
        ):
            if not customer_id:
                return AgentResult(
                    agent_name=self.name,
                    reply="Please sign in so I can look up your bookings.",
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                )
            history = get_booking_history(db, customer_id=customer_id, limit=5)
            tool_calls.append({"tool": "get_booking_history", "args": {"customer_id": customer_id}, "count": len(history)})
            is_registered_user = customer_id.startswith("U")
            if not history:
                if ru_mode:
                    fallback = "Abhi aap ki koi booking mojood nahi hai. Aap kisi service ke liye provider search kar sakte hain."
                else:
                    fallback = (
                        "No bookings yet. Start by finding a service."
                        if is_registered_user
                        else f"No bookings found for customer {customer_id}."
                    )
            else:
                if is_registered_user:
                    lines = [
                        f"- {b['service_name']} ({b['provider_name']}) — {b['scheduled_for']}"
                        f"{' at ' + b['scheduled_slot'] if b.get('scheduled_slot') else ''} "
                        f"({b['status']}, PKR {b['quoted_price_pkr']})"
                        for b in history
                    ]
                    fallback = (
                        "Aap ki haaliya bookings:\n" + "\n".join(lines)
                        if ru_mode
                        else "Your recent bookings:\n" + "\n".join(lines)
                    )
                else:
                    lines = [
                        f"- {b['booking_id']}: {b['service_name']} with {b['provider_name']} on {b['scheduled_for']} "
                        f"({b['status']}, PKR {b['quoted_price_pkr']})"
                        for b in history
                    ]
                    fallback = (
                        f"{customer_id} ki haaliya bookings:\n" + "\n".join(lines)
                        if ru_mode
                        else f"Recent bookings for {customer_id}:\n" + "\n".join(lines)
                    )
            gen = self.llm.generate(
                system_prompt=f"Summarize only the exact booking records provided. Reply naturally in {preferred_language} without exposing internal IDs.",
                user_prompt=f"User: {message}\nBookings: {history}",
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
                data={"bookings": history},
            )

        area = extract_area(message, default_area=preferred_area)
        service_name = _detect_home_service_name(message)
        provider_id = extract_provider_id(message)
        target_date = extract_date(message)
        target_slot = extract_slot(message)

        # 3. Direct availability check when provider_id is given
        if provider_id and any(kw in lowered for kw in ("availab", "slot", "free", "open", "schedule")) and "book" not in lowered:
            avail = check_availability(db, provider_id=provider_id, date=target_date, slot=target_slot)
            tool_calls.append({"tool": "check_availability", "args": {"provider_id": provider_id, "date": target_date, "slot": target_slot}})
            if not avail["found"]:
                return AgentResult(
                    agent_name=self.name,
                    reply=avail["error"],
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                    errors=[avail["error"]],
                )
            slots_preview = [f"{s['date']} {s['slot']}" for s in avail["available_slots"][:8]]
            if ru_mode:
                fallback = (
                    f"{avail['provider_name']} ({provider_id}) ke available slots: "
                    + (", ".join(slots_preview) if slots_preview else "Koi open slot mojood nahi hai.")
                )
            else:
                fallback = (
                    f"Available slots for {avail['provider_name']} ({provider_id}): "
                    + (", ".join(slots_preview) if slots_preview else "No open slots found.")
                )
            return AgentResult(
                agent_name=self.name,
                reply=fallback,
                llm_mode="fallback",
                tool_calls=tool_calls,
                data={"availability": avail},
            )

        # 4. Search matching providers in SQLite
        providers = search_providers(
            db,
            category="Home Services",
            service_name=service_name,
            area=area,
            verified_only=True,
            limit=5,
        )
        if not providers and provider_id:
            providers = search_providers(db, query=provider_id, limit=5)

        tool_calls.append(
            {
                "tool": "search_providers",
                "args": {"category": "Home Services", "service_name": service_name, "area": area},
                "count": len(providers),
            }
        )

        # 5. Prepare booking confirmation (never commit directly!)
        wants_book = any(kw in lowered for kw in ("book", "schedule", "reserve", "hire"))
        if wants_book:
            if not customer_id:
                return AgentResult(
                    agent_name=self.name,
                    reply=(
                        "Booking confirm karne ke liye bara-e-karam pehle sign in karein."
                        if ru_mode
                        else "Please sign in so I can prepare your booking confirmation."
                    ),
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                    data={"providers": providers},
                )
            chosen_pid = provider_id or (providers[0]["provider_id"] if providers else None)
            if not chosen_pid:
                return AgentResult(
                    agent_name=self.name,
                    reply=(
                        f"{area + ' mein ' if area else ''}koi matching verified Home Services provider nahi mila."
                        if ru_mode
                        else f"I could not find a matching verified Home Services provider{' in ' + area if area else ''}."
                    ),
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                )
            if not area:
                return AgentResult(
                    agent_name=self.name,
                    reply=(
                        "Bara-e-karam Karachi ka area batayein jahan service chahiye (maslan DHA, Clifton, PECHS, Gulshan-e-Iqbal)?"
                        if ru_mode
                        else "Which Karachi area should the provider visit (e.g., DHA, Clifton, PECHS, Gulshan-e-Iqbal)?"
                    ),
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                    data={"providers": providers},
                )

            avail = check_availability(db, provider_id=chosen_pid, date=target_date, slot=target_slot)
            tool_calls.append({"tool": "check_availability", "args": {"provider_id": chosen_pid, "date": target_date, "slot": target_slot}})
            if not avail["found"] or not avail["available_slots"]:
                alt_avail = check_availability(db, provider_id=chosen_pid)
                alt_preview = [f"{s['date']} {s['slot']}" for s in alt_avail.get("available_slots", [])[:5]]
                return AgentResult(
                    agent_name=self.name,
                    reply=(
                        f"That slot is unavailable for {chosen_pid}. "
                        + (f"Open slots: {', '.join(alt_preview)}." if alt_preview else "No open slots remain.")
                    ),
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                    data={"availability": alt_avail},
                )

            chosen_date = target_date or avail["available_slots"][0]["date"]
            chosen_slot = target_slot or avail["available_slots"][0]["slot"]
            if not target_date or not target_slot:
                slots_preview = [f"{s['date']} {s['slot']}" for s in avail["available_slots"][:6]]
                reply_slots = (
                    (
                        f"{avail['provider_name']} ({chosen_pid}) {area} mein service dete hain. "
                        f"Booking tayyar karne ke liye date aur time slot batayein. "
                        f"Available slots: {', '.join(slots_preview)}."
                    )
                    if ru_mode
                    else (
                        f"I found {avail['provider_name']} ({chosen_pid}) serving {area}. "
                        f"Please specify a date and time slot to prepare your booking. "
                        f"Open slots include: {', '.join(slots_preview)}."
                    )
                )
                return AgentResult(
                    agent_name=self.name,
                    reply=reply_slots,
                    llm_mode="fallback",
                    tool_calls=tool_calls,
                    data={"providers": providers, "availability": avail},
                )

            pending = create_pending_booking_confirmation(
                db=db,
                conversation_id=conversation_id,
                customer_id=customer_id,
                provider_id=chosen_pid,
                date=chosen_date,
                slot=chosen_slot,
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
                fallback = (
                    "Aap ki booking summary confirmation ke liye tayyar hai:\n"
                    f"- Service: {summary['service_name']}\n"
                    f"- Provider: {summary['provider_name']}\n"
                    f"- Area: {summary['area']}\n"
                    f"- Slot: {summary['date']} at {summary['slot']}\n"
                    f"- Estimated Price: PKR {summary['quoted_price_pkr']}\n"
                    "Booking final karne ke liye neeche confirm karein."
                )
            else:
                fallback = (
                    "Your booking summary is ready for confirmation:\n"
                    f"- Service: {summary['service_name']}\n"
                    f"- Provider: {summary['provider_name']}\n"
                    f"- Area: {summary['area']}\n"
                    f"- Slot: {summary['date']} at {summary['slot']}\n"
                    f"- Estimated Price: PKR {summary['quoted_price_pkr']}\n"
                    "Please confirm below to finalize your booking."
                )
            return AgentResult(
                agent_name=self.name,
                reply=fallback,
                llm_mode="fallback",
                tool_calls=tool_calls,
                pending_confirmation=pending,
                data={"providers": providers},
            )

        # 6. Default: Provider discovery response
        if not providers:
            no_match_msg = (
                f"{area + ' mein ' if area else ''}is query ke liye koi verified Home Services provider nahi mila."
                if ru_mode
                else f"No verified Home Services providers matched your query{' in ' + area if area else ''}."
            )
            return AgentResult(
                agent_name=self.name,
                reply=no_match_msg,
                llm_mode="fallback",
                tool_calls=tool_calls,
            )

        lines = []
        for p in providers[:3]:
            avail = check_availability(db, provider_id=p["provider_id"])
            sample_slots = [f"{s['date']} {s['slot']}" for s in avail.get("available_slots", [])[:2]]
            lines.append(
                f"- {p['provider_name']} ({p['provider_id']}) — {p['service_name']}, "
                f"PKR {p['min_price_pkr']}-{p['max_price_pkr']}, Rating {p['rating_avg']} "
                f"({p['review_count']} reviews), Sample slots: {', '.join(sample_slots) or 'None'}"
            )
        if ru_mode:
            fallback = (
                (f"{area} mein " if area else "")
                + "verified Home Services providers yeh hain:\n"
                + "\n".join(lines)
            )
        else:
            fallback = "Here are verified Home Services providers" + (f" in {area}" if area else "") + ":\n" + "\n".join(lines)
        gen = self.llm.generate(
            system_prompt=(
                f"Present only the verified providers, prices, and slots listed below. "
                f"Reply naturally in {preferred_language}, preserving service names, provider IDs, and PKR amounts. Do not invent any data."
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
