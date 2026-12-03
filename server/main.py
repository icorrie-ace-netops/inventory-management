from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime, timedelta
from typing import List, Optional
from pydantic import BaseModel
from mock_data import inventory_items, orders, demand_forecasts, backlog_items, spending_summary, monthly_spending, category_spending, recent_transactions, purchase_orders, restock_catalog, restock_orders

app = FastAPI(title="Factory Inventory Management System")

# Quarter mapping for date filtering
QUARTER_MAP = {
    'Q1-2025': ['2025-01', '2025-02', '2025-03'],
    'Q2-2025': ['2025-04', '2025-05', '2025-06'],
    'Q3-2025': ['2025-07', '2025-08', '2025-09'],
    'Q4-2025': ['2025-10', '2025-11', '2025-12']
}

def filter_by_month(items: list, month: Optional[str]) -> list:
    """Filter items by month/quarter based on order_date field"""
    if not month or month == 'all':
        return items

    if month.startswith('Q'):
        # Handle quarters
        if month in QUARTER_MAP:
            months = QUARTER_MAP[month]
            return [item for item in items if any(m in item.get('order_date', '') for m in months)]
    else:
        # Direct month match
        return [item for item in items if month in item.get('order_date', '')]

    return items

def apply_filters(items: list, warehouse: Optional[str] = None, category: Optional[str] = None,
                 status: Optional[str] = None) -> list:
    """Apply common filters to a list of items"""
    filtered = items

    if warehouse and warehouse != 'all':
        filtered = [item for item in filtered if item.get('warehouse') == warehouse]

    if category and category != 'all':
        filtered = [item for item in filtered if item.get('category', '').lower() == category.lower()]

    if status and status != 'all':
        filtered = [item for item in filtered if item.get('status', '').lower() == status.lower()]

    return filtered

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data models
class InventoryItem(BaseModel):
    id: str
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    location: str
    last_updated: str

class Order(BaseModel):
    id: str
    order_number: str
    customer: str
    items: List[dict]
    status: str
    order_date: str
    expected_delivery: str
    total_value: float
    actual_delivery: Optional[str] = None
    warehouse: Optional[str] = None
    category: Optional[str] = None

class DemandForecast(BaseModel):
    id: str
    item_sku: str
    item_name: str
    current_demand: int
    forecasted_demand: int
    trend: str
    period: str

class BacklogItem(BaseModel):
    id: str
    order_id: str
    item_sku: str
    item_name: str
    quantity_needed: int
    quantity_available: int
    days_delayed: int
    priority: str
    has_purchase_order: Optional[bool] = False

class PurchaseOrder(BaseModel):
    id: str
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    status: str
    created_date: str
    notes: Optional[str] = None

class CreatePurchaseOrderRequest(BaseModel):
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    notes: Optional[str] = None

# API endpoints
@app.get("/")
def root():
    return {"message": "Factory Inventory Management System API", "version": "1.0.0"}

@app.get("/api/inventory", response_model=List[InventoryItem])
def get_inventory(
    warehouse: Optional[str] = None,
    category: Optional[str] = None
):
    """Get all inventory items with optional filtering"""
    return apply_filters(inventory_items, warehouse, category)

@app.get("/api/inventory/{item_id}", response_model=InventoryItem)
def get_inventory_item(item_id: str):
    """Get a specific inventory item"""
    item = next((item for item in inventory_items if item["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

@app.get("/api/orders", response_model=List[Order])
def get_orders(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get all orders with optional filtering"""
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)
    return filtered_orders

@app.get("/api/orders/{order_id}", response_model=Order)
def get_order(order_id: str):
    """Get a specific order"""
    order = next((order for order in orders if order["id"] == order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.get("/api/demand", response_model=List[DemandForecast])
def get_demand_forecasts():
    """Get demand forecasts"""
    return demand_forecasts

@app.get("/api/backlog", response_model=List[BacklogItem])
def get_backlog():
    """Get backlog items with purchase order status"""
    # Add has_purchase_order flag to each backlog item
    result = []
    for item in backlog_items:
        item_dict = dict(item)
        # Check if this backlog item has a purchase order
        has_po = any(po["backlog_item_id"] == item["id"] for po in purchase_orders)
        item_dict["has_purchase_order"] = has_po
        result.append(item_dict)
    return result

@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get summary statistics for dashboard with optional filtering"""
    # Filter inventory
    filtered_inventory = apply_filters(inventory_items, warehouse, category)

    # Filter orders
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)

    total_inventory_value = sum(item["quantity_on_hand"] * item["unit_cost"] for item in filtered_inventory)
    low_stock_items = len([item for item in filtered_inventory if item["quantity_on_hand"] <= item["reorder_point"]])
    pending_orders = len([order for order in filtered_orders if order["status"] in ["Processing", "Backordered"]])
    total_backlog_items = len(backlog_items)

    return {
        "total_inventory_value": round(total_inventory_value, 2),
        "low_stock_items": low_stock_items,
        "pending_orders": pending_orders,
        "total_backlog_items": total_backlog_items,
        "total_orders_value": sum(order["total_value"] for order in filtered_orders)
    }

@app.get("/api/spending/summary")
def get_spending_summary():
    """Get spending summary statistics"""
    return spending_summary

@app.get("/api/spending/monthly")
def get_monthly_spending():
    """Get monthly spending breakdown"""
    return monthly_spending

@app.get("/api/spending/categories")
def get_category_spending():
    """Get spending by category"""
    return category_spending

@app.get("/api/spending/transactions")
def get_recent_transactions():
    """Get recent transactions"""
    return recent_transactions

@app.get("/api/reports/quarterly")
def get_quarterly_reports():
    """Get quarterly performance reports"""
    # Calculate quarterly statistics from orders
    quarters = {}

    for order in orders:
        order_date = order.get('order_date', '')
        # Determine quarter
        if '2025-01' in order_date or '2025-02' in order_date or '2025-03' in order_date:
            quarter = 'Q1-2025'
        elif '2025-04' in order_date or '2025-05' in order_date or '2025-06' in order_date:
            quarter = 'Q2-2025'
        elif '2025-07' in order_date or '2025-08' in order_date or '2025-09' in order_date:
            quarter = 'Q3-2025'
        elif '2025-10' in order_date or '2025-11' in order_date or '2025-12' in order_date:
            quarter = 'Q4-2025'
        else:
            continue

        if quarter not in quarters:
            quarters[quarter] = {
                'quarter': quarter,
                'total_orders': 0,
                'total_revenue': 0,
                'delivered_orders': 0,
                'avg_order_value': 0
            }

        quarters[quarter]['total_orders'] += 1
        quarters[quarter]['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            quarters[quarter]['delivered_orders'] += 1

    # Calculate averages and fulfillment rate
    result = []
    for q, data in quarters.items():
        if data['total_orders'] > 0:
            data['avg_order_value'] = round(data['total_revenue'] / data['total_orders'], 2)
            data['fulfillment_rate'] = round((data['delivered_orders'] / data['total_orders']) * 100, 1)
        result.append(data)

    # Sort by quarter
    result.sort(key=lambda x: x['quarter'])
    return result

@app.get("/api/reports/monthly-trends")
def get_monthly_trends():
    """Get month-over-month trends"""
    months = {}

    for order in orders:
        order_date = order.get('order_date', '')
        if not order_date:
            continue

        # Extract month (format: YYYY-MM-DD)
        month = order_date[:7]  # Gets YYYY-MM

        if month not in months:
            months[month] = {
                'month': month,
                'order_count': 0,
                'revenue': 0,
                'delivered_count': 0
            }

        months[month]['order_count'] += 1
        months[month]['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            months[month]['delivered_count'] += 1

    # Convert to list and sort
    result = list(months.values())
    result.sort(key=lambda x: x['month'])
    return result

# ---------------------------------------------------------------------------
# Restocking
# ---------------------------------------------------------------------------

class RestockCandidate(BaseModel):
    item_sku: str
    item_name: str
    trend: str
    period: str
    current_demand: int
    forecasted_demand: int
    growth_pct: float
    stock_on_hand: int
    unit_cost: float
    lead_time_days: int
    shortfall: int
    shortfall_cost: float
    has_backlog: bool
    priority_rank: int

class RestockOrderLineRequest(BaseModel):
    item_sku: str
    quantity: int

class CreateRestockOrderRequest(BaseModel):
    items: List[RestockOrderLineRequest]
    budget: float

class RestockOrderLine(BaseModel):
    item_sku: str
    item_name: str
    quantity: int
    unit_cost: float
    line_total: float
    lead_time_days: int

class RestockOrder(BaseModel):
    id: str
    order_number: str
    items: List[RestockOrderLine]
    total_value: float
    budget: float
    status: str
    order_date: str
    lead_time_days: int
    expected_delivery: str

def build_restock_candidates() -> list:
    """Join each demand forecast with its restock catalog entry and rank by urgency.

    Ranking: items with an open backlog first, then items trending up (largest
    growth first), then everything else (largest shortfall first). Items with no
    shortfall are kept but sorted to the end so the UI can show why they are skipped.
    """
    catalog = {entry["item_sku"]: entry for entry in restock_catalog}
    backlog_skus = {item["item_sku"] for item in backlog_items}

    candidates = []
    for forecast in demand_forecasts:
        entry = catalog.get(forecast["item_sku"])
        if not entry:
            continue  # without a cost and lead time the item can't be priced or ordered

        current = forecast["current_demand"]
        forecasted = forecast["forecasted_demand"]
        # Guard against a zero current demand so the growth calculation can't divide by zero
        growth_pct = round((forecasted - current) / current * 100, 1) if current else 0.0
        shortfall = max(0, forecasted - entry["stock_on_hand"])

        candidates.append({
            "item_sku": forecast["item_sku"],
            "item_name": forecast["item_name"],
            "trend": forecast["trend"],
            "period": forecast["period"],
            "current_demand": current,
            "forecasted_demand": forecasted,
            "growth_pct": growth_pct,
            "stock_on_hand": entry["stock_on_hand"],
            "unit_cost": entry["unit_cost"],
            "lead_time_days": entry["lead_time_days"],
            "shortfall": shortfall,
            "shortfall_cost": round(shortfall * entry["unit_cost"], 2),
            "has_backlog": forecast["item_sku"] in backlog_skus,
        })

    def rank_key(c):
        if c["has_backlog"]:
            group = 0
        elif c["trend"] == "increasing":
            group = 1
        else:
            group = 2
        # Groups 0 and 1 order by growth; group 2 has no meaningful growth, so it orders by shortfall
        growth_order = -c["growth_pct"] if group < 2 else 0
        return (c["shortfall"] == 0, group, growth_order, -c["shortfall"])

    candidates.sort(key=rank_key)
    for rank, candidate in enumerate(candidates, start=1):
        candidate["priority_rank"] = rank
    return candidates

@app.get("/api/restocking/candidates", response_model=List[RestockCandidate])
def get_restock_candidates():
    """Get forecast items ranked for restocking, with cost, stock and lead time"""
    return build_restock_candidates()

@app.post("/api/restocking/orders", response_model=RestockOrder, status_code=201)
def create_restock_order(request: CreateRestockOrderRequest):
    """Submit a restocking order. Prices and lead times come from the catalog, not the client."""
    if not request.items:
        raise HTTPException(status_code=400, detail="An order needs at least one item")
    if request.budget <= 0:
        raise HTTPException(status_code=400, detail="Budget must be greater than zero")

    catalog = {entry["item_sku"]: entry for entry in restock_catalog}
    names = {forecast["item_sku"]: forecast["item_name"] for forecast in demand_forecasts}

    lines = []
    seen_skus = set()
    for line in request.items:
        if line.quantity <= 0:
            raise HTTPException(status_code=400, detail=f"Quantity for {line.item_sku} must be greater than zero")
        if line.item_sku in seen_skus:
            raise HTTPException(status_code=400, detail=f"{line.item_sku} appears more than once")
        seen_skus.add(line.item_sku)

        entry = catalog.get(line.item_sku)
        if not entry:
            raise HTTPException(status_code=404, detail=f"Item {line.item_sku} is not available for restocking")

        lines.append({
            "item_sku": line.item_sku,
            "item_name": names.get(line.item_sku, line.item_sku),
            "quantity": line.quantity,
            "unit_cost": entry["unit_cost"],
            "line_total": round(line.quantity * entry["unit_cost"], 2),
            "lead_time_days": entry["lead_time_days"],
        })

    total_value = round(sum(line["line_total"] for line in lines), 2)
    if total_value > round(request.budget, 2):
        raise HTTPException(
            status_code=400,
            detail=f"Order total {total_value:.2f} exceeds the budget of {request.budget:.2f}"
        )

    # The order arrives when its slowest item does
    lead_time_days = max(line["lead_time_days"] for line in lines)
    placed_at = datetime.now().replace(microsecond=0)
    sequence = len(restock_orders) + 1

    order = {
        "id": str(sequence),
        "order_number": f"RST-{placed_at.year}-{sequence:04d}",
        "items": lines,
        "total_value": total_value,
        "budget": round(request.budget, 2),
        "status": "Submitted",
        "order_date": placed_at.isoformat(),
        "lead_time_days": lead_time_days,
        "expected_delivery": (placed_at + timedelta(days=lead_time_days)).isoformat(),
    }
    restock_orders.append(order)
    return order

@app.get("/api/restocking/orders", response_model=List[RestockOrder])
def get_restock_orders():
    """Get submitted restocking orders, newest first"""
    return list(reversed(restock_orders))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
