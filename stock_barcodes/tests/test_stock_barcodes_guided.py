# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import Command
from odoo.tests.common import tagged

from .common import TestCommonStockBarcodes


@tagged("post_install", "-at_install")
class TestStockBarcodesGuided(TestCommonStockBarcodes):
    """Guided mode on a reserved outgoing picking with two products"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer_location = cls.env.ref("stock.stock_location_customers")
        cls.lot_guided = cls.StockProductionLot.create(
            {
                "name": "LOT-GUIDED",
                "product_id": cls.product_tracking.id,
                "company_id": cls.company.id,
            }
        )
        cls.StockQuant._update_available_quantity(
            cls.product_wo_tracking, cls.location_1, 5.0
        )
        cls.StockQuant._update_available_quantity(
            cls.product_tracking, cls.location_2, 4.0, lot_id=cls.lot_guided
        )
        cls.option_group_guided = cls.StockBarcodesOptionGroup.create(
            {
                "name": "Guided OUT",
                "code": "OUT",
                "barcode_guided_mode": "guided",
                "source_pending_moves": "move_line_ids",
                "show_pending_moves": True,
                "option_ids": [
                    Command.create(
                        {
                            "step": step,
                            "name": name,
                            "field_name": field_name,
                            "to_scan": field_name != "product_qty",
                            "required": True,
                            "filled_default": True,
                        }
                    )
                    for step, name, field_name in (
                        (1, "Location", "location_id"),
                        (2, "Product", "product_id"),
                        (2, "Lot", "lot_id"),
                        (3, "Quantity", "product_qty"),
                    )
                ],
            }
        )
        cls.picking_out = cls.StockPicking.create(
            {
                "picking_type_id": cls.env.ref("stock.picking_type_out").id,
                "location_id": cls.stock_location.id,
                "location_dest_id": cls.customer_location.id,
                "move_ids": [
                    Command.create(
                        {
                            "name": product.name,
                            "product_id": product.id,
                            "product_uom_qty": qty,
                            "product_uom": product.uom_id.id,
                            "location_id": location.id,
                            "location_dest_id": cls.customer_location.id,
                        }
                    )
                    for product, qty, location in (
                        (cls.product_wo_tracking, 5.0, cls.location_1),
                        (cls.product_tracking, 4.0, cls.location_2),
                    )
                ],
            }
        )
        cls.picking_out.action_confirm()
        cls.picking_out.action_assign()

    def _open_wizard(self):
        action = self.picking_out.action_barcode_scan(
            option_group=self.option_group_guided
        )
        return self.WizScanReadPicking.browse(action["res_id"])

    def test_reserved_lines_are_pending(self):
        """Reserved quantities are not read quantities"""
        wiz = self._open_wizard()
        first, second = wiz.todo_line_ids
        self.assertEqual(wiz.todo_line_ids.mapped("state"), ["pending", "pending"])
        self.assertEqual(wiz.todo_line_id, first)
        self.assertEqual(wiz.product_id, self.product_wo_tracking)
        # Once the first one is read, the second one is proposed
        wiz.action_confirm()
        first, second = wiz.todo_line_ids
        self.assertEqual(first.state, "done")
        self.assertEqual(second.state, "pending")
        self.assertEqual(wiz.todo_line_id, second)
        self.assertEqual(wiz.product_id, self.product_tracking)

    def test_navigate_todo_lines(self):
        wiz = self._open_wizard()
        first, second = wiz.todo_line_ids
        self.assertEqual(wiz.todo_line_id, first)
        self.assertEqual(wiz.product_id, self.product_wo_tracking)
        self.assertEqual(wiz.location_id, self.location_1)
        self.assertEqual(wiz.product_qty, 5.0)
        # There is nothing before the first line
        first.action_back_line()
        self.assertEqual(wiz.todo_line_id, first)
        first.action_next_line()
        self.assertEqual(wiz.todo_line_id, second)
        self.assertEqual(wiz.guided_product_id, self.product_tracking)
        self.assertEqual(wiz.guided_lot_id, self.lot_guided)
        self.assertEqual(wiz.product_qty, 4.0)
        # Nor after the last one
        second.action_next_line()
        self.assertEqual(wiz.todo_line_id, second)
        second.action_back_line()
        self.assertEqual(wiz.todo_line_id, first)

    def test_fill_from_pending_line(self):
        wiz = self._open_wizard()
        todo_line = wiz.todo_line_ids[1]
        todo_line.line_ids.qty_picked = 1.0
        todo_line.fill_from_pending_line()
        self.assertEqual(wiz.selected_pending_move_id, todo_line)
        self.assertEqual(wiz.todo_line_id, todo_line)
        self.assertEqual(wiz.location_id, self.location_2)
        self.assertEqual(wiz.location_dest_id, self.customer_location)
        self.assertEqual(wiz.product_id, self.product_tracking)
        self.assertEqual(wiz.lot_id, self.lot_guided)
        self.assertEqual(wiz.product_uom_id, self.product_tracking.uom_id)
        # Only the quantity not picked yet
        self.assertEqual(wiz.product_qty, 3.0)

    def test_action_todo_next(self):
        self.option_group_guided.source_pending_moves = "move_ids"
        wiz = self._open_wizard()
        move = wiz.todo_line_id.stock_move_ids
        self.assertEqual(move.product_id, self.product_wo_tracking)
        wiz.todo_line_id.action_todo_next()
        self.assertEqual(move.barcode_backorder_action, "create_backorder")
        self.assertEqual(
            set(move.move_line_ids.mapped("barcode_scan_state")), {"done_forced"}
        )

    def test_action_todo_next_keep_pending(self):
        self.option_group_guided.source_pending_moves = "move_ids"
        wiz = self._open_wizard()
        move = wiz.todo_line_id.stock_move_ids
        old_lines = move.move_line_ids
        wiz.todo_line_id.with_context(
            barcode_backorder_action="pending"
        ).action_todo_next()
        self.assertEqual(move.barcode_backorder_action, "pending")
        # The move is reserved again from scratch
        self.assertFalse(old_lines.exists())
        self.assertEqual(move.move_line_ids.mapped("quantity"), [5.0])
        self.assertEqual(move.move_line_ids.barcode_scan_state, "pending")
        self.assertEqual(wiz.todo_line_id.product_id, self.product_wo_tracking)

    def test_action_barcode_inventory_quant_edit(self):
        wiz = self._open_wizard()
        todo_line = wiz.todo_line_ids[1]
        todo_line.line_ids.qty_picked = 2.0
        # The button is clicked in a new request
        todo_line.invalidate_recordset()
        todo_line.with_context(
            wiz_barcode_id=wiz.id
        ).action_barcode_inventory_quant_edit()
        self.assertTrue(wiz.manual_entry)
        self.assertEqual(wiz.product_id, self.product_tracking)
        self.assertEqual(wiz.lot_id, self.lot_guided)
        self.assertEqual(wiz.location_id, self.location_2)
        self.assertEqual(wiz.product_qty, 2.0)
