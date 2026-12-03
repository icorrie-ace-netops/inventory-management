"""
Tests for the restocking endpoints (candidates, place order, list orders).
"""
from datetime import datetime, timedelta

import pytest

import mock_data


@pytest.fixture(autouse=True)
def clear_restock_orders():
    """Submitted orders live in a module-level list, so empty it around every test."""
    mock_data.restock_orders.clear()
    yield
    mock_data.restock_orders.clear()


def get_candidates(client):
    response = client.get("/api/restocking/candidates")
    assert response.status_code == 200
    return response.json()


def place_order(client, items, budget=100000):
    return client.post("/api/restocking/orders", json={"items": items, "budget": budget})


class TestRestockCandidates:
    """Test suite for GET /api/restocking/candidates."""

    def test_candidate_structure(self, client):
        """Every candidate carries the fields the Restocking tab needs."""
        candidates = get_candidates(client)
        assert len(candidates) > 0

        expected = {
            "item_sku", "item_name", "trend", "period", "current_demand",
            "forecasted_demand", "growth_pct", "stock_on_hand", "unit_cost",
            "lead_time_days", "shortfall", "shortfall_cost", "has_backlog", "priority_rank",
        }
        for candidate in candidates:
            assert expected <= set(candidate)

    def test_shortfall_is_never_negative(self, client):
        """Shortfall is forecast minus stock, floored at zero."""
        for c in get_candidates(client):
            assert c["shortfall"] == max(0, c["forecasted_demand"] - c["stock_on_hand"])
            assert c["shortfall"] >= 0
            assert c["shortfall_cost"] == pytest.approx(c["shortfall"] * c["unit_cost"], abs=0.01)

    def test_priority_ranks_are_sequential(self, client):
        """Ranks run 1..N in the order the list is returned."""
        ranks = [c["priority_rank"] for c in get_candidates(client)]
        assert ranks == list(range(1, len(ranks) + 1))

    def test_items_with_no_shortfall_rank_last(self, client):
        """Items that need nothing never sit ahead of an item that does."""
        shortfalls = [c["shortfall"] for c in get_candidates(client)]
        seen_zero = False
        for shortfall in shortfalls:
            if shortfall == 0:
                seen_zero = True
            else:
                assert not seen_zero, "an item with a shortfall ranked after one without"

    def test_backlog_items_rank_before_other_items(self, client):
        """Among items that need restocking, those with open backlog come first."""
        needing = [c for c in get_candidates(client) if c["shortfall"] > 0]
        flags = [c["has_backlog"] for c in needing]
        assert flags == sorted(flags, reverse=True)
        assert any(flags), "expected at least one backlog item in the sample data"

    def test_every_candidate_is_a_demand_forecast_item(self, client):
        """Candidates come from the demand forecast, not the whole inventory."""
        forecast_skus = {f["item_sku"] for f in client.get("/api/demand").json()}
        assert {c["item_sku"] for c in get_candidates(client)} <= forecast_skus


class TestPlaceRestockOrder:
    """Test suite for POST /api/restocking/orders."""

    def test_place_order_computes_totals_and_lead_time(self, client):
        """Total, lead time and delivery date are derived from the catalog."""
        by_sku = {c["item_sku"]: c for c in get_candidates(client)}
        a, b = by_sku["FLT-405"], by_sku["MTR-304"]  # fastest and slowest lead times

        response = place_order(client, [
            {"item_sku": a["item_sku"], "quantity": 10},
            {"item_sku": b["item_sku"], "quantity": 2},
        ])
        assert response.status_code == 201

        order = response.json()
        expected_total = round(10 * a["unit_cost"] + 2 * b["unit_cost"], 2)
        assert order["total_value"] == pytest.approx(expected_total)
        assert order["status"] == "Submitted"
        assert order["order_number"].startswith("RST-")
        assert len(order["items"]) == 2

        # The order arrives when its slowest item does
        assert order["lead_time_days"] == max(a["lead_time_days"], b["lead_time_days"])
        placed = datetime.fromisoformat(order["order_date"])
        delivery = datetime.fromisoformat(order["expected_delivery"])
        assert delivery - placed == timedelta(days=order["lead_time_days"])

    def test_client_cannot_set_prices(self, client):
        """Extra price fields in the request are ignored; the catalog price wins."""
        candidate = get_candidates(client)[0]
        response = client.post("/api/restocking/orders", json={
            "items": [{"item_sku": candidate["item_sku"], "quantity": 1, "unit_cost": 0.01}],
            "budget": 100000,
        })
        assert response.status_code == 201
        assert response.json()["items"][0]["unit_cost"] == candidate["unit_cost"]

    def test_empty_order_is_rejected(self, client):
        assert place_order(client, []).status_code == 400

    def test_non_positive_quantity_is_rejected(self, client):
        sku = get_candidates(client)[0]["item_sku"]
        assert place_order(client, [{"item_sku": sku, "quantity": 0}]).status_code == 400
        assert place_order(client, [{"item_sku": sku, "quantity": -5}]).status_code == 400

    def test_non_positive_budget_is_rejected(self, client):
        sku = get_candidates(client)[0]["item_sku"]
        assert place_order(client, [{"item_sku": sku, "quantity": 1}], budget=0).status_code == 400

    def test_duplicate_sku_is_rejected(self, client):
        sku = get_candidates(client)[0]["item_sku"]
        response = place_order(client, [
            {"item_sku": sku, "quantity": 1},
            {"item_sku": sku, "quantity": 2},
        ])
        assert response.status_code == 400

    def test_over_budget_is_rejected(self, client):
        candidate = get_candidates(client)[0]
        quantity = 10
        cost = quantity * candidate["unit_cost"]

        response = place_order(client, [{"item_sku": candidate["item_sku"], "quantity": quantity}], budget=cost - 1)
        assert response.status_code == 400
        assert "budget" in response.json()["detail"].lower()

        # Exactly on budget is allowed
        response = place_order(client, [{"item_sku": candidate["item_sku"], "quantity": quantity}], budget=cost)
        assert response.status_code == 201

    def test_unknown_sku_returns_404(self, client):
        assert place_order(client, [{"item_sku": "NOPE-000", "quantity": 1}]).status_code == 404

    def test_rejected_orders_are_not_stored(self, client):
        place_order(client, [])
        place_order(client, [{"item_sku": "NOPE-000", "quantity": 1}])
        assert client.get("/api/restocking/orders").json() == []


class TestListRestockOrders:
    """Test suite for GET /api/restocking/orders."""

    def test_starts_empty(self, client):
        response = client.get("/api/restocking/orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_placed_orders_appear_newest_first(self, client):
        sku = get_candidates(client)[0]["item_sku"]
        first = place_order(client, [{"item_sku": sku, "quantity": 1}]).json()
        second = place_order(client, [{"item_sku": sku, "quantity": 2}]).json()

        orders = client.get("/api/restocking/orders").json()
        assert [o["order_number"] for o in orders] == [second["order_number"], first["order_number"]]
        assert first["order_number"] != second["order_number"]
