# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from unittest.mock import patch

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

        with patch.object(
            type(self.wiz_scan_read_inventory), "_add_inventory_quant"
        ), patch.object(
            type(self.wiz_scan_read_inventory), "action_clean_values"
        ) as mock_msg:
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
                "stock_barcodes_edit_manual",
                {
                    "manual_entry": False,
                },
            )

    def test_onchange_product_lot_id(self):
        self.wiz_scan_read_inventory.product_id = self.product_tracking.id
        self.wiz_scan_read_inventory.onchange_product_id()
        self.assertFalse(self.wiz_scan_read_inventory.lot_id)

        self.wiz_scan_read_inventory.lot_id = self.lot_1.id
        self.wiz_scan_read_inventory._onchange_lot_id()
        self.assertFalse(self.wiz_scan_read_inventory.auto_lot)

    def _get_inventory_quant(self, product, lot=False):
        return self.StockQuant.search(
            [
                ("product_id", "=", product.id),
                ("location_id", "=", self.location_1.id),
                ("lot_id", "=", lot and lot.id),
            ]
        )

    def test_inventory_count(self):
        """Each reading replaces the count, or adds to it if configured"""
        wiz = self.wiz_scan_read_inventory
        wiz.update(
            {
                "location_id": self.location_1.id,
                "product_id": self.product_wo_tracking.id,
                "product_qty": 4.0,
            }
        )
        self.assertTrue(wiz._add_inventory_quant())
        quant = self._get_inventory_quant(self.product_wo_tracking)
        self.assertEqual(quant.inventory_quantity, 4.0)
        wiz.product_qty = 3.0
        wiz.option_group_id.accumulate_read_quantity = False
        self.assertTrue(wiz._add_inventory_quant())
        self.assertEqual(quant.inventory_quantity, 3.0)
        wiz.option_group_id.accumulate_read_quantity = True
        self.assertTrue(wiz._add_inventory_quant())
        self.assertEqual(quant.inventory_quantity, 6.0)

    def test_inventory_serial_counted_once(self):
        serial = self.StockProductionLot.create(
            {
                "name": "SERIAL-1",
                "product_id": self.product_tracking_serial.id,
                "company_id": self.company.id,
            }
        )
        wiz = self.wiz_scan_read_inventory
        wiz.update(
            {
                "location_id": self.location_1.id,
                "product_id": self.product_tracking_serial.id,
                "lot_id": serial.id,
                "product_qty": 1.0,
            }
        )
        self.assertTrue(wiz._add_inventory_quant())
        self.assertFalse(wiz._add_inventory_quant())
        self.assertEqual(wiz.message_type, "more_match")
        quant = self._get_inventory_quant(self.product_tracking_serial, serial)
        self.assertEqual(quant.inventory_quantity, 1.0)

    def test_inventory_manual_entry_and_apply(self):
        wiz = self.wiz_scan_read_inventory
        wiz.update(
            {
                "location_id": self.location_1.id,
                "product_id": self.product_wo_tracking.id,
                "product_qty": 8.0,
                "manual_entry": True,
            }
        )
        wiz.action_manual_entry()
        quant = self._get_inventory_quant(self.product_wo_tracking)
        self.assertEqual(quant.inventory_quantity, 8.0)
        # The screen is ready for the next reading
        self.assertFalse(wiz.manual_entry)
        wiz.invalidate_recordset()
        self.assertIn(quant, wiz.inventory_quant_ids)
        action = wiz.apply_inventory()
        self.assertIn(quant.id, action["context"]["default_quant_ids"])
        # Items already read are not in the list of items to read
        wiz.action_display_read_quant()
        self.assertNotIn(quant, wiz.inventory_quant_ids)

    def test_onchange_product_removes_other_lot(self):
        wiz = self.wiz_scan_read_inventory
        wiz.update({"product_id": self.product_tracking.id, "lot_id": self.lot_1.id})
        wiz._onchange_product_id()
        self.assertEqual(wiz.lot_id, self.lot_1)
        wiz.product_id = self.product_wo_tracking
        wiz._onchange_product_id()
        self.assertFalse(wiz.lot_id)
