# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from odoo import Command
from odoo.tests.common import tagged

from .common import TestCommonStockBarcodes


@tagged("post_install", "-at_install")
class TestStockBarcodesReadInventory(TestCommonStockBarcodes):
    def test_action_display_read_quant(self):
        self.wiz_scan_read_inventory.action_display_read_quant()
        self.assertFalse(self.wiz_scan_read_inventory.display_read_quant)

        self.wiz_scan_read_inventory.display_read_quant = False
        self.wiz_scan_read_inventory.action_display_read_quant()
        self.assertTrue(self.wiz_scan_read_inventory.display_read_quant)

    def test_add_inventory_quant_done(self):
        self.wiz_scan_read_inventory.product_id = self.product_tracking.id
        self.wiz_scan_read_inventory.location_id = self.location_1.id
        self.wiz_scan_read_inventory.product_qty = 10
        self.wiz_scan_read_inventory.lot_id = self.lot_1.id
        self.wiz_scan_read_inventory.package_id = self.quant_package_1.id
        result = self.wiz_scan_read_inventory._add_inventory_quant()
        self.assertTrue(result)

        with (
            patch.object(type(self.wiz_scan_read_inventory), "_add_inventory_quant"),
            patch.object(
                type(self.wiz_scan_read_inventory), "action_clean_values"
            ) as mock_msg,
        ):
            self.wiz_scan_read_inventory.action_done()
            mock_msg.assert_called_once()

        with patch.object(
            type(self.wiz_scan_read_inventory), "_serial_tracking_message_fail"
        ) as mock_msg:
            self.wiz_scan_read_inventory.product_id = self.product_tracking_serial.id
            result = self.wiz_scan_read_inventory._add_inventory_quant()
            self.assertFalse(result)
            mock_msg.assert_called_once()

    def test_action_clean_values(self):
        with patch.object(
            type(self.wiz_scan_read_inventory), "send_bus_done"
        ) as mock_msg:
            self.wiz_scan_read_inventory.action_clean_values()
            self.assertEqual(self.wiz_scan_read_inventory.inventory_product_qty, 0)
            self.assertFalse(self.wiz_scan_read_inventory.package_id)
            self.assertFalse(self.wiz_scan_read_inventory.manual_entry)
            mock_msg.assert_called_once_with(
                "stock_barcodes_scan",
                {
                    "type": "stock_barcodes_edit_manual",
                    "payload": {"manual_entry": False},
                },
            )

    def test_onchange_product_lot_id(self):
        self.wiz_scan_read_inventory.product_id = self.product_tracking.id
        self.wiz_scan_read_inventory.onchange_product_id()
        self.assertFalse(self.wiz_scan_read_inventory.lot_id)

        self.wiz_scan_read_inventory.lot_id = self.lot_1.id
        self.wiz_scan_read_inventory._onchange_lot_id()
        self.assertFalse(self.wiz_scan_read_inventory.auto_lot)

    def test_add_read_quantity(self):
        # By default the scanned quantity is added to the existing inventory
        # quant instead of overwriting it.
        wiz = self.wiz_scan_read_inventory
        wiz.option_group_id.no_increase_qty_done = False
        wiz.product_id = self.product_tracking
        wiz.location_id = self.location_1
        wiz.lot_id = self.lot_1
        wiz.product_qty = 3
        self.assertTrue(wiz._add_inventory_quant())
        wiz.product_qty = 2
        self.assertTrue(wiz._add_inventory_quant())
        quant = self.StockQuant.search(
            [
                ("product_id", "=", self.product_tracking.id),
                ("location_id", "=", self.location_1.id),
                ("lot_id", "=", self.lot_1.id),
            ],
            limit=1,
        )
        self.assertEqual(quant.inventory_quantity, 5.0)

    def test_overwrite_read_quantity(self):
        # With no_increase_qty_done the scanned quantity overwrites the current
        # inventory quantity.
        wiz = self.wiz_scan_read_inventory
        wiz.option_group_id.no_increase_qty_done = True
        wiz.product_id = self.product_tracking
        wiz.location_id = self.location_1
        wiz.lot_id = self.lot_1
        wiz.product_qty = 3
        self.assertTrue(wiz._add_inventory_quant())
        wiz.product_qty = 2
        self.assertTrue(wiz._add_inventory_quant())
        quant = self.StockQuant.search(
            [
                ("product_id", "=", self.product_tracking.id),
                ("location_id", "=", self.location_1.id),
                ("lot_id", "=", self.lot_1.id),
            ],
            limit=1,
        )
        self.assertEqual(quant.inventory_quantity, 2.0)

    def _create_scan_wizard(
        self, accumulate_read_quantity=True, is_manual_confirm=True
    ):
        option_group = self.StockBarcodesOptionGroup.create(
            {
                "name": "Scan inventory",
                "is_manual_confirm": is_manual_confirm,
                "accumulate_read_quantity": accumulate_read_quantity,
                "option_ids": [
                    Command.create(
                        {
                            "step": 1,
                            "name": field_name,
                            "field_name": field_name,
                            "to_scan": True,
                            "required": field_name == "product_id",
                        }
                    )
                    for field_name in (
                        "location_id",
                        "product_id",
                        "packaging_uom_id",
                        "lot_id",
                    )
                ],
            }
        )
        return self.WizScanReadInventory.create(
            {
                "option_group_id": option_group.id,
                "step": 1,
                "location_id": self.location_1.id,
            }
        )

    def test_accumulate_read_quantity_repeated_scans(self):
        # Scanning the same product again before confirming adds one unit,
        # scanning another product starts over.
        wiz = self._create_scan_wizard()
        for __ in range(3):
            self.action_barcode_scanned(wiz, self.product_wo_tracking.barcode)
        self.assertEqual(wiz.product_qty, 3.0)
        self.action_barcode_scanned(wiz, self.product_tracking.barcode)
        self.assertEqual(wiz.product_id, self.product_tracking)
        self.assertEqual(wiz.product_qty, 1.0)

    def test_accumulate_read_quantity_packaging(self):
        wiz = self._create_scan_wizard()
        packaging = self.packaging_tracking
        self.action_barcode_scanned(wiz, packaging.barcode)
        self.action_barcode_scanned(wiz, packaging.barcode)
        self.assertEqual(wiz.packaging_qty, 2.0)
        self.assertEqual(
            wiz.product_qty,
            packaging.uom_id._compute_quantity(2, packaging.product_id.uom_id),
        )

    def test_accumulate_read_quantity_other_scans(self):
        # Scanning a location does not read a unit, and the lot scan that
        # completes a product reading is the same unit, not a new one.
        wiz = self._create_scan_wizard()
        self.action_barcode_scanned(wiz, self.product_wo_tracking.barcode)
        self.action_barcode_scanned(wiz, self.product_wo_tracking.barcode)
        self.action_barcode_scanned(wiz, self.location_2.barcode)
        self.assertEqual(wiz.location_id, self.location_2)
        self.assertEqual(wiz.product_qty, 2.0)
        self.action_barcode_scanned(wiz, self.product_tracking.barcode)
        self.action_barcode_scanned(wiz, self.lot_2.name)
        self.assertEqual(wiz.lot_id, self.lot_2)
        self.assertEqual(wiz.product_qty, 1.0)
        self.action_barcode_scanned(wiz, self.lot_2.name)
        self.assertEqual(wiz.product_qty, 2.0)

    def test_accumulate_read_quantity_auto_confirm(self):
        # Each scan is confirmed on its own and added to the counted quant
        wiz = self._create_scan_wizard(is_manual_confirm=False)
        self.action_barcode_scanned(wiz, self.product_wo_tracking.barcode)
        self.action_barcode_scanned(wiz, self.product_wo_tracking.barcode)
        self.assertFalse(wiz.product_qty)
        quant = self.StockQuant.search(
            [
                ("product_id", "=", self.product_wo_tracking.id),
                ("location_id", "=", self.location_1.id),
            ]
        )
        self.assertEqual(quant.inventory_quantity, 2.0)

    def test_edit_counted_quant_replaces_quantity(self):
        # Editing a counted line from the list loads its whole counted quantity,
        # so confirming it must replace that quantity, never add it again.
        wiz = self._create_scan_wizard()
        wiz.update({"product_id": self.product_wo_tracking.id, "product_qty": 5})
        self.assertTrue(wiz._add_inventory_quant())
        quant = self.StockQuant.search(
            [
                ("product_id", "=", self.product_wo_tracking.id),
                ("location_id", "=", self.location_1.id),
            ]
        )
        with patch.object(type(quant), "send_bus_done"):
            quant.with_context(
                wiz_barcode_id=wiz.id
            ).action_barcode_inventory_quant_edit()
        self.assertEqual(wiz.product_qty, 5.0)
        wiz.product_qty = 7
        self.assertTrue(wiz._add_inventory_quant())
        self.assertEqual(quant.inventory_quantity, 7.0)
        # Once the edition is cleaned, new readings are added again
        with patch.object(type(wiz), "send_bus_done"):
            wiz.action_clean_values()
        wiz.update({"product_id": self.product_wo_tracking.id, "product_qty": 1})
        self.assertTrue(wiz._add_inventory_quant())
        self.assertEqual(quant.inventory_quantity, 8.0)

    def test_no_accumulate_read_quantity_repeated_scans(self):
        wiz = self._create_scan_wizard(accumulate_read_quantity=False)
        for __ in range(3):
            self.action_barcode_scanned(wiz, self.product_wo_tracking.barcode)
        self.assertEqual(wiz.product_qty, 1.0)

    def test_compute_inventory_quant_ids_side_effect_free(self):
        # The compute must not emit bus notifications nor write any record.
        wiz = self.wiz_scan_read_inventory
        with patch.object(type(wiz), "send_bus_done") as mock_bus:
            wiz.invalidate_recordset(["inventory_quant_ids"])
            # Force the recomputation explicitly.
            wiz._compute_inventory_quant_ids()
            mock_bus.assert_not_called()

    def test_apply_inventory_notifies_only_in_barcode_context(self):
        # Applying an inventory adjustment from outside the barcode wizard
        # (e.g. the product form "Update Quantity") must NOT push barcode users
        # back to the scan menu, so no "actions_barcode" notification is sent.
        quant = self.StockQuant.with_context(inventory_mode=True).create(
            {
                "product_id": self.product_wo_tracking.id,
                "location_id": self.location_1.id,
                "inventory_quantity": 5,
            }
        )
        with patch.object(type(quant), "send_bus_done") as mock_bus:
            quant.action_apply_inventory()
            scan_calls = [
                call
                for call in mock_bus.call_args_list
                if call.args and call.args[0] == "stock_barcodes_scan"
            ]
            self.assertFalse(scan_calls)

    def test_apply_inventory_notifies_in_barcode_context(self):
        # From the barcode wizard (barcode_apply_inventory flag) the adjustment
        # notifies the scan interface.
        quant = self.StockQuant.with_context(inventory_mode=True).create(
            {
                "product_id": self.product_wo_tracking.id,
                "location_id": self.location_2.id,
                "inventory_quantity": 7,
            }
        )
        with patch.object(type(quant), "send_bus_done") as mock_bus:
            quant.with_context(barcode_apply_inventory=True).action_apply_inventory()
            mock_bus.assert_any_call(
                "stock_barcodes_scan",
                {"type": "actions_barcode", "payload": {"apply_inventory": True}},
            )

    def test_apply_inventory_from_reason_wizard_notifies(self):
        # The Apply button of the barcode wizard opens the inventory reason
        # wizard with the barcode_apply_inventory flag: it must reach the
        # quants, although action_apply() replaces their context.
        quant = self.StockQuant.with_context(inventory_mode=True).create(
            {
                "product_id": self.product_wo_tracking.id,
                "location_id": self.location_2.id,
                "inventory_quantity": 7,
            }
        )
        reason_wizard = (
            self.env["stock.inventory.adjustment.name"]
            .with_context(default_quant_ids=quant.ids, barcode_apply_inventory=True)
            .create({})
        )
        with patch.object(type(quant), "send_bus_done") as mock_bus:
            reason_wizard.action_apply()
            mock_bus.assert_any_call(
                "stock_barcodes_scan",
                {"type": "actions_barcode", "payload": {"apply_inventory": True}},
            )
        self.assertEqual(quant.quantity, 7)

    def test_refresh_inventory_quants_sends_bus(self):
        wiz = self.wiz_scan_read_inventory
        with patch.object(type(wiz), "send_bus_done") as mock_bus:
            wiz._refresh_inventory_quants()
            mock_bus.assert_called_once_with(
                "stock_barcodes_form_update",
                {
                    "type": "count_apply_inventory",
                    "payload": {"count": wiz.count_inventory_quants},
                },
            )

    def test_inventory_preserves_other_owners(self):
        owner = self.test_partner_id
        other_owner = self.ResPartner.create({"name": "Other stock owner"})
        product = self.product_wo_tracking
        quants = self.StockQuant.with_context(inventory_mode=True)
        other_quant = quants.create(
            {
                "product_id": product.id,
                "location_id": self.location_1.id,
                "owner_id": other_owner.id,
                "inventory_quantity": 3,
            }
        )
        action = self.env.ref(
            "stock_barcodes.stock_barcodes_action_inventory"
        ).open_action()
        wiz = self.WizScanReadInventory.browse(action["res_id"])
        wiz.option_group_id.show_owner = True
        wiz.owner_id = owner
        if not wiz.display_read_quant:
            wiz.action_display_read_quant()
        self.assertEqual(other_quant.owner_id, other_owner)
        wiz.write(
            {
                "product_id": product.id,
                "location_id": self.location_1.id,
                "product_qty": 5,
                "manual_entry": True,
            }
        )
        self.assertTrue(wiz.action_confirm())
        own_quant = quants.search(
            [
                ("product_id", "=", product.id),
                ("location_id", "=", self.location_1.id),
                ("owner_id", "=", owner.id),
            ]
        )
        self.assertEqual(own_quant.inventory_quantity, 5)
        self.assertEqual(other_quant.owner_id, other_owner)
        self.assertEqual(other_quant.inventory_quantity, 3)
        other_quant.with_context(
            wiz_barcode_id=wiz.id
        ).action_barcode_inventory_quant_edit()
        self.assertEqual(wiz.owner_id, other_owner)
        wiz.product_qty = 4
        self.assertTrue(wiz.action_confirm())
        self.assertEqual(other_quant.inventory_quantity, 4)
        self.assertEqual(own_quant.inventory_quantity, 5)
