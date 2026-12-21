from decimal import Decimal


async def test_vendors_list(client, auth):
    response = await client.get("/vendors", headers=auth("clerk"))
    assert response.status_code == 200
    vendors = response.json()
    assert len(vendors) == 20
    assert all(len(vendor["bank_last4"]) == 4 for vendor in vendors)


async def test_purchase_order_with_two_deliveries(client, auth):
    response = await client.get("/purchase-orders/PO-1005", headers=auth("clerk"))
    assert response.status_code == 200
    po = response.json()
    assert len(po["receipts"]) == 2
    for line in po["lines"]:
        received = sum(
            Decimal(item["qty_received"])
            for receipt in po["receipts"]
            for item in receipt["lines"]
            if item["po_line_id"] == line["id"]
        )
        assert received == Decimal(line["qty_ordered"])


async def test_unknown_purchase_order_is_404(client, auth):
    response = await client.get("/purchase-orders/PO-9999", headers=auth("clerk"))
    assert response.status_code == 404
