from unittest.mock import AsyncMock, MagicMock
from fastapi.testclient import TestClient

from backend.main import app
from backend.api import agent_routes


client = TestClient(app)


def test_list_default_agents_unauthorized():
    response = client.get("/api/control-panel/agents/default")
    assert response.status_code == 401


def test_list_default_agents_success(monkeypatch):
    collection = MagicMock()
    cursor = MagicMock()
    cursor.sort.return_value = cursor

    db_agents = [
        {
            "_id": "mock_id_1",
            "hotel_id": None,
            "agent_type": "default",
            "name": "Availability Check Agent",
            "description": "Finds free room types for requested dates.",
            "instructions": "Query PMS for room availability.",
            "status": "live",
            "tools": [
                {
                    "tool_name": "check_availability",
                    "tool_description": "Queries hotel PMS availability",
                    "function_location": "backend.tools.pms.check_availability",
                    "approval_status": "approved",
                }
            ],
        },
        {
            "_id": "mock_id_2",
            "hotel_id": None,
            "agent_type": "default",
            "name": "Booking Agent",
            "description": "Handles booking reservations.",
            "instructions": "Create reservation in PMS.",
            "status": "live",
            "tools": [
                {
                    "tool_name": "create_booking",
                    "tool_description": "Creates booking in PMS",
                    "function_location": "backend.tools.pms.create_booking",
                    "approval_status": "approved",
                }
            ],
        },
    ]

    cursor.to_list = AsyncMock(return_value=db_agents)
    collection.find.return_value = cursor

    mock_db = {"agents": collection}
    monkeypatch.setattr(agent_routes.db_manager, "db", mock_db)
    monkeypatch.setattr(
        agent_routes,
        "fetch_logged_user_hotels",
        AsyncMock(return_value=[{"hotelID": 1, "hotelName": "Test Grand"}]),
    )

    response = client.get(
        "/api/control-panel/agents/default",
        headers={"Authorization": "Bearer mock-token-123"},
    )
    assert response.status_code == 200

    # Ensure collection.find was invoked with agent_type == 'default'
    collection.find.assert_called_once_with({"agent_type": "default"})

    data = response.json()
    assert len(data) == 2

    names = [agent["name"] for agent in data]
    assert "Availability Check Agent" in names
    assert "Booking Agent" in names

    booking_agent = next(a for a in data if a["name"] == "Booking Agent")
    assert booking_agent["agent_type"] == "default"
    assert len(booking_agent["tools"]) == 1
    assert booking_agent["tools"][0]["tool_name"] == "create_booking"


def test_list_specialized_agents_unauthorized():
    response = client.get("/api/control-panel/agents/specialized")
    assert response.status_code == 401


def test_list_specialized_agents_success(monkeypatch):
    collection = MagicMock()
    cursor = MagicMock()
    cursor.sort.return_value = cursor

    db_agents = [
        {
            "_id": "mock_spec_1",
            "hotel_id": 42,
            "agent_type": "specialized",
            "name": "Spa Concierge Agent",
            "description": "Handles wellness appointments for guests.",
            "instructions": "Help guests schedule spa treatments.",
            "status": "live",
            "tools": [
                {
                    "tool_name": "book_spa_treatment",
                    "tool_description": "Books spa appointment in spa system",
                    "function_location": "backend.tools.spa.book_treatment",
                    "approval_status": "approved",
                }
            ],
        }
    ]

    cursor.to_list = AsyncMock(return_value=db_agents)
    collection.find.return_value = cursor

    mock_db = {"agents": collection}
    monkeypatch.setattr(agent_routes.db_manager, "db", mock_db)
    monkeypatch.setattr(
        agent_routes,
        "fetch_logged_user_hotels",
        AsyncMock(return_value=[{"hotelID": 42, "hotelName": "Resort & Spa"}]),
    )

    response = client.get(
        "/api/control-panel/agents/specialized?hotel_id=42",
        headers={"Authorization": "Bearer mock-token-123"},
    )
    assert response.status_code == 200

    collection.find.assert_called_once_with({"agent_type": "specialized", "hotel_id": 42})

    data = response.json()
    assert len(data) == 1
    agent = data[0]
    assert agent["name"] == "Spa Concierge Agent"
    assert agent["agent_type"] == "specialized"
    assert agent["hotel_id"] == 42
    assert len(agent["tools"]) == 1
    assert agent["tools"][0]["tool_name"] == "book_spa_treatment"

