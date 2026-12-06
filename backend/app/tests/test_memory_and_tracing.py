"""Task 9 tests: persistent conversation memory, preferences, booking history, traces, and restart survival."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.loader import ingest_clean_dataset
from app.database.session import init_db
from app.services.chat_service import process_chat_turn
from app.services.llm_client import LLMClient
from app.services.memory_service import get_conversation_detail
from app.services.trace_service import get_traces_for_conversation


def _open_session(db_file):
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    init_db(target_engine=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return engine, Session


def test_memory_preferences_traces_survive_restart(tmp_path):
    """Verify conversation history, preferences, booking history, and traces survive DB engine restart."""
    db_file = tmp_path / "restart_memory.db"
    conv_id = "conv-restart-001"
    offline_llm = LLMClient(api_key="")

    # Boot 1: seed dataset & run Turn 1 setting area and preference
    engine1, Session1 = _open_session(db_file)
    with Session1() as db1:
        ingest_clean_dataset(db1, get_settings().resolved_data_dir)
        t1 = process_chat_turn(
            db1,
            message="I live in Clifton and prefer a female provider for deep cleaning",
            conversation_id=conv_id,
            customer_id="C00001",
            llm_client=offline_llm,
        )
        assert t1["preferred_area"] == "Clifton"
        assert t1["preferences"]["female_provider"] is True
        assert t1["trace_id"].startswith("TRACE-")
    engine1.dispose()

    # Boot 2 (simulated application restart with fresh SQLAlchemy engine & session)
    engine2, Session2 = _open_session(db_file)
    with Session2() as db2:
        # Turn 2 omits area; must remember Clifton from persisted SQLite Conversation
        t2 = process_chat_turn(
            db2,
            message="Now find a GP consultation",
            conversation_id=conv_id,
            llm_client=offline_llm,
        )
        assert t2["preferred_area"] == "Clifton"
        assert "Clifton" in t2["reply"]
        assert t2["completed_intents"] == ["health"]

        # Turn 3 asks for booking history using persisted customer_id C00001
        t3 = process_chat_turn(
            db2,
            message="Show my booking history",
            conversation_id=conv_id,
            llm_client=offline_llm,
        )
        assert t3["customer_id"] == "C00001"
        assert "C00001" in t3["reply"]

        detail = get_conversation_detail(db2, conv_id)
        assert detail is not None
        assert detail["preferred_area"] == "Clifton"
        assert detail["preferences"]["female_provider"] is True
        assert len(detail["messages"]) == 6  # 3 user + 3 assistant
        assert len(detail["booking_history"]) > 0

        traces = get_traces_for_conversation(db2, conv_id)
        assert len(traces) == 3
        for tr in traces:
            assert tr["conversation_id"] == conv_id
            assert tr["duration_ms"] >= 0.0
            assert len(tr["handoffs"]) >= 1
            assert isinstance(tr["tool_calls"], list)
    engine2.dispose()
