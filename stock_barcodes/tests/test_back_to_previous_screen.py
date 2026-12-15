# Copyright 2026 Tecnativa - Carlos Dauden
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.tests import Form, tagged

from .test_scan_uom import ScanUomCommon

BACK = {
    "type": "ir.actions.client",
    "tag": "stock_barcodes_back_to_previous_screen",
}


@tagged("post_install", "-at_install")
class TestBackToPreviousScreen(ScanUomCommon):
    """The web client sends stock_barcodes_back_to_previous_screen on the
    scanner buttons when it was opened from another screen."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.Product.create(
            {
                "name": "Back to previous screen",
                "barcode": "BACK-PREVIOUS-SCREEN",
                "is_storable": True,
            }
        )

    def test_validate_without_previous_screen_opens_operations(self):
        picking, wizard = self._scan_picking(self.product, 1, self.unit)
        self.action_barcode_scanned(wizard, self.product.barcode)
        action = wizard.action_validate_picking()
        self.assertEqual(picking.state, "done")
        self.assertEqual(action["res_model"], "stock.picking")

    def test_validate_with_backorder_returns_to_previous_screen(self):
        picking, wizard = self._scan_picking(self.product, 2, self.unit)
        self.action_barcode_scanned(wizard, self.product.barcode)
        wizard = wizard.with_context(stock_barcodes_back_to_previous_screen=True)
        backorder_action = wizard.action_validate_picking()
        self.assertEqual(backorder_action["res_model"], "stock.backorder.confirmation")
        backorder_wizard = Form(
            self.env["stock.backorder.confirmation"].with_context(
                **backorder_action["context"]
            )
        ).save()
        action = backorder_wizard.process()
        self.assertEqual(picking.state, "done")
        self.assertTrue(picking.backorder_ids)
        self.assertEqual(action, BACK)
