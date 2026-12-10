# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from unittest.mock import patch

from odoo import Command
from odoo.tests.common import tagged

from .common import TestCommonStockBarcodes


@tagged("post_install", "-at_install")
class TestStockBarcodesFixes(TestCommonStockBarcodes):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer_location = cls.env.ref("stock.stock_location_customers")
        cls.picking_type_out = cls.env.ref("stock.picking_type_out")
        cls.picking_type_internal = cls.warehouse.int_type_id
        cls.option_group_not_guided = cls._create_barcode_option_group()

    def _create_picking(self, picking_type, location_dest, qty):
        return self.StockPicking.create(
            {
                "picking_type_id": picking_type.id,
                "location_id": self.stock_location.id,
                "location_dest_id": location_dest.id,
                "move_ids": [
                    Command.create(
                        {
                            "name": self.product_wo_tracking.name,
                            "product_id": self.product_wo_tracking.id,
                            "product_uom_qty": qty,
                            "product_uom": self.product_wo_tracking.uom_id.id,
                            "location_id": self.stock_location.id,
                            "location_dest_id": location_dest.id,
                        }
                    )
                ],
            }
        )

    def test_button_validate_several_pickings(self):
        """Validating several pickings at once must not raise a singleton
        error, neither with auto put in pack enabled."""
        self.StockQuant._update_available_quantity(
            self.product_wo_tracking, self.stock_location, 10.0
        )
        self.picking_type_internal.barcode_option_group_id = (
            self.StockBarcodesOptionGroup.create(
                {"name": "Auto put in pack", "auto_put_in_pack": True}
            )
        )
        pickings = self._create_picking(
            self.picking_type_internal, self.location_1, 1.0
        ) | self._create_picking(self.picking_type_internal, self.location_1, 1.0)
        pickings.action_confirm()
        pickings.action_assign()
        pickings.move_ids.picked = True
        with patch.object(type(self.env["bus.bus"]), "_sendone") as mock_send:
            pickings.button_validate()
        self.assertEqual(set(pickings.mapped("state")), {"done"})
        self.assertTrue(all(pickings.move_line_ids.mapped("result_package_id")))
        # Validation notification is only sent to the current user
        mock_send.assert_called_once_with(
            self.env.user.partner_id, "actions_barcode", {"valid_picking": True}
        )

    def test_send_bus_done_current_user_only(self):
        with patch.object(type(self.env["bus.bus"]), "_sendone") as mock_send:
            self.wiz_scan.send_bus_done(
                "stock_barcodes_scan", "stock_barcodes_edit_manual", {"a": 1}
            )
        mock_send.assert_called_once_with(
            self.env.user.partner_id, "stock_barcodes_edit_manual", {"a": 1}
        )

    def test_qty_available_several_quants(self):
        """qty_available must sum all quants of the product in the location."""
        package = self.StockQuantpackage.create({"name": "PKG-FIX-QTY"})
        self.StockQuant._update_available_quantity(
            self.product_wo_tracking, self.location_1, 5.0
        )
        self.StockQuant._update_available_quantity(
            self.product_wo_tracking, self.location_1, 3.0, package_id=package
        )
        wiz = self.WizScanReadPicking.create(
            {
                "option_group_id": self.option_group_not_guided.id,
                "picking_type_code": "internal",
                "picking_mode": "picking",
            }
        )
        wiz.location_id = self.location_1
        wiz.product_id = self.product_wo_tracking
        self.assertEqual(wiz.qty_available, 8.0)

    def test_max_quantity_partially_available_move(self):
        """A partially reserved move must accept scanning its reserved
        quantity: the pending demand is demand - picked, not demand - reserved.
        """
        self.StockQuant._update_available_quantity(
            self.product_wo_tracking, self.stock_location, 6.0
        )
        picking = self._create_picking(
            self.picking_type_out, self.customer_location, 10.0
        )
        picking.action_confirm()
        picking.action_assign()
        self.assertEqual(picking.move_ids.state, "partially_available")
        self.assertEqual(picking.move_ids.quantity, 6.0)
        action = picking.action_barcode_scan(option_group=self.option_group_not_guided)
        wiz = self.WizScanReadPicking.browse(action["res_id"])
        wiz.location_id = self.stock_location
        wiz.product_id = self.product_wo_tracking
        wiz.product_qty = 6.0
        res = wiz._process_stock_move_line()
        self.assertTrue(res)
        self.assertNotEqual(wiz.message_type, "more_match")
        self.assertEqual(sum(picking.move_line_ids.mapped("qty_picked")), 6.0)
        # Over the pending demand (10 - 6 picked = 4) is still rejected
        wiz.product_qty = 5.0
        self.assertFalse(wiz._process_stock_move_line())
        self.assertEqual(wiz.message_type, "more_match")

    def test_packaging_empty_barcode(self):
        # Keep a single packaging without barcode, otherwise the lookup fails
        # anyway because of the multiple matches
        self.env["product.packaging"].search([("barcode", "=", False)]).unlink()
        self.env["product.packaging"].create(
            {
                "name": "Packaging without barcode",
                "product_id": self.product_wo_tracking.id,
                "qty": 5.0,
            }
        )
        wiz_scan = self.wiz_scan.with_user(self.user_test_packing)
        self.wiz_scan.barcode = False
        self.assertFalse(wiz_scan.process_barcode_packaging_id())
        self.assertFalse(self.wiz_scan.packaging_id)
