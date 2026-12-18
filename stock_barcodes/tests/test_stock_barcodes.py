# Copyright 2108-2019 Sergio Teruel <sergio.teruel@tecnativa.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import base64
import re
from unittest.mock import call, patch

from reportlab.graphics.utils import RenderPMError

from odoo.exceptions import ValidationError
from odoo.tests.common import tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.stock_barcodes.models.stock_barcodes_action import REGEX

from .common import TestCommonStockBarcodes


@tagged("post_install", "-at_install")
class TestStockBarcodes(TestCommonStockBarcodes):
    def test_wizard_scan_location(self):
        self.action_barcode_scanned(self.wiz_scan, "8411322222568")
        self.assertEqual(self.wiz_scan.location_id, self.location_1)

    def test_wizard_scan_product(self):
        self.wiz_scan.location_id = self.location_1
        self.wiz_scan.action_show_step()
        self.action_barcode_scanned(self.wiz_scan, "8480000723208")
        self.assertEqual(self.wiz_scan.product_id, self.product_wo_tracking)
        self.assertEqual(self.wiz_scan.product_qty, 1.0)

    def test_wizard_scan_product_manual_entry(self):
        # Test manual entry
        self.wiz_scan.manual_entry = True
        self.wiz_scan.location_id = self.location_1
        self.wiz_scan.action_show_step()
        self.action_barcode_scanned(self.wiz_scan, "8480000723208")
        self.assertEqual(self.wiz_scan.product_qty, 0.0)
        self.wiz_scan.product_qty = 50.0

    def test_wizard_packaging_multiplies_qty(self):
        self.wiz_scan.location_id = self.location_1
        self.wiz_scan.action_show_step()
        self.assertEqual(self.packaging_uom_tracking.relative_factor, 5.0)

        self.wiz_scan.manual_entry = True
        self.wiz_scan.action_clean_values()
        self.action_barcode_scanned(self.wiz_scan, self.product_tracking.barcode)
        self.assertEqual(self.wiz_scan.product_id, self.product_tracking)

        self.wiz_scan.packaging_uom_id = self.packaging_uom_tracking
        self.wiz_scan.packaging_qty = 3.0
        self.wiz_scan.onchange_packaging_qty()
        self.assertEqual(self.wiz_scan.product_qty, 15.0)
        self.wiz_scan.manual_entry = False

    def test_wizard_scan_lot(self):
        self.wiz_scan.location_id = self.location_1.id
        self.wiz_scan.action_show_step()
        self.action_barcode_scanned(self.wiz_scan, "8411822222568")
        # Lot found for one product, so product_id is filled
        self.assertTrue(self.wiz_scan.product_id)
        self.action_barcode_scanned(self.wiz_scan, "8433281006850")
        self.action_barcode_scanned(self.wiz_scan, "8411822222568")
        self.assertEqual(self.wiz_scan.lot_id, self.lot_1)
        # After scan other product, set wizard lot to False
        self.action_barcode_scanned(self.wiz_scan, "8480000723208")
        self.assertFalse(self.wiz_scan.lot_id)

    def test_wizard_scan_not_found(self):
        self.action_barcode_scanned(self.wiz_scan, "84118xxx22568")
        self.assertEqual(
            self.wiz_scan.message,
            "84118xxx22568 (Barcode not found with this screen values)",
        )

    def test_wiz_clean_lot(self):
        self.wiz_scan.location_id = self.location_1.id
        self.wiz_scan.action_show_step()
        self.action_barcode_scanned(self.wiz_scan, "8433281006850")
        self.action_barcode_scanned(self.wiz_scan, "8411822222568")
        self.wiz_scan.action_clean_lot()
        self.assertFalse(self.wiz_scan.lot_id)

    def test_barcode_action(self):
        self.assertTrue(self.barcode_action_valid.action_window_id)
        self.assertEqual(bool(self.barcode_action_invalid.action_window_id), False)

    def test_barcode_context_action(self):
        context = self.barcode_action_valid.context
        self.assertTrue(bool(re.match(REGEX.get("context", ""), context)))
        self.assertGreater(len(context), 0)
        context = context.strip("{}").split(",")
        field_values = context[0].split(":")
        self.assertGreater(len(field_values), 1)
        field_name = field_values[0].split("search_default_")
        self.assertGreater(len(field_name), 1)
        field_value_format = field_values[1].replace("'", "").strip()
        self.assertTrue(field_value_format.isdigit())
        self.assertEqual(field_values[0].strip("'"), "search_default_barcode_options")
        self.assertTrue(len(field_values[0].split("search_default_")), 2)
        self.assertEqual(self.barcode_action_invalid._count_elements(), 0)
        # A missing context must not break the counter computation
        self.barcode_action_invalid.context = False
        self.barcode_action_invalid._compute_count_elements()
        self.assertEqual(self.barcode_action_invalid.count_elements, 0)
        self.barcode_action_invalid.context = "{}"
        self.assertFalse("search_default_" in self.barcode_action_invalid.context)
        self.assertEqual(self.barcode_action_invalid._count_elements(), 0)
        # A named filter mapped through FIELDS_NAME counts the records
        # matching the filter domain (field set)
        PickingType = self.env["stock.picking.type"]
        self.assertEqual(
            self.barcode_action_valid._count_elements(),
            PickingType.search_count([("barcode_option_group_id", "!=", False)]),
        )
        # A search_default on a model field counts records matching its value
        self.barcode_action_valid.context = "{'search_default_code': 'incoming'}"
        self.assertEqual(
            self.barcode_action_valid._count_elements(),
            PickingType.search_count([("code", "=", "incoming")]),
        )
        # An unknown search_default field can not build a reliable domain
        self.barcode_action_valid.context = "{'search_default_dummy_field': 1}"
        self.assertEqual(self.barcode_action_valid._count_elements(), 0)
        # A malformed context entry must not raise
        self.barcode_action_valid.context = "{'search_default_'}"
        self.assertEqual(self.barcode_action_valid._count_elements(), 0)
        with self.assertRaises(ValidationError):
            self.StockBarcodeAction.create(
                {
                    "name": "Barcode action invalid with space",
                    "context": "{'search_default_code': 'incoming'}  ",
                }
            )

    def test_compute_show_form_scan(self):
        option_group_id = self.env["stock.barcodes.option.group"].create(
            {"name": "Option Group Visibility"}
        )
        self.wiz_scan_inv = self.WizScanReadInventory.create(
            {"option_group_id": option_group_id.id, "step": 1}
        )
        self.assertTrue(self.wiz_scan_inv.show_form_scan)

    def test_duplicate_barcode(self):
        self.StockBarcodeAction.create(
            {
                "name": "Action 1",
                "barcode": "DUPLICATE001",
            }
        )
        with self.assertRaises(ValidationError):
            self.StockBarcodeAction.create(
                {
                    "name": "Action 2",
                    "barcode": "DUPLICATE001",
                }
            )

    def test_valid_invalid_barcode(self):
        action = self.StockBarcodeAction.create(
            {
                "name": "Valid Barcode Test",
                "barcode": "1597536458",
            }
        )
        self.assertEqual(action.barcode, "1597536458")
        with self.assertRaises(ValidationError):
            self.StockBarcodeAction.create(
                {
                    "name": "Invalid Barcode Test",
                    "barcode": "1597 536458",
                }
            )

    def test_generate_barcode_returns_base64_image(self):
        action = self.StockBarcodeAction.create(
            {
                "name": "Barcode Image Test",
                "barcode": "1597536458",
            }
        )
        try:
            image_base64 = action._generate_barcode()
        except RenderPMError:
            # reportlab >= 4 needs rlPyCairo or rl_renderPM to render PNG,
            # which is not installed in every environment (e.g. OCA CI).
            self.skipTest("No reportlab renderPM backend available")
        self.assertIsInstance(image_base64, bytes, "The result must be a bytes object")
        decoded = base64.b64decode(image_base64)
        self.assertTrue(len(decoded) > 0, "The generated image cannot be empty")
        self.assertTrue(
            decoded.startswith((b"\x89PNG", b"\xff\xd8")),
            "The image does not appear to be valid (neither PNG nor JPEG)",
        )

        action_without_barcode = self.StockBarcodeAction.create(
            {
                "name": "Barcode Image Test",
                "barcode": False,
            }
        )
        action_without_barcode._compute_barcode_image()
        self.assertFalse(
            action_without_barcode.barcode_image,
            "If the barcode is not configured, the image is not generated.",
        )

    def test_open_action_basic(self):
        action = self.barcode_action_valid.open_action()
        self.assertIn("context", action)
        merged_ctx = action["context"]
        self.assertEqual(merged_ctx.get("search_default_barcode_options"), 1)

    def test_open_inventory_action_called(self):
        action_inventory_id = "stock_barcodes.action_stock_barcodes_read_inventory"
        record = self.StockBarcodeAction.create(
            {
                "name": "Test Action",
                "action_window_id": self.env.ref(action_inventory_id).id,
                "context": "{'inventory_mode': True}",
            }
        )
        patch_return_value = {
            "name": "Inventory",
            "id": action_inventory_id,
            "type": "ir.actions.act_window",
        }
        with patch.object(
            type(record), "open_inventory_action", return_value=patch_return_value
        ) as mock_method:
            result = record.open_action()
            mock_method.assert_called_once()
            self.assertEqual(result["id"], action_inventory_id)
            self.assertEqual(result["name"], "Inventory")
            self.assertEqual(result["type"], "ir.actions.act_window")
            action_context = safe_eval(record.action_window_id.context)
            self.assertTrue(
                action_context.get("inventory_mode", False),
                "The context must have at least the value 'inventory_mode': True",
            )

    def test_print_barcodes(self):
        record = self.StockBarcodeAction.create({"name": "Test Barcode Action"})
        with patch.object(
            type(self.ActionReport), "report_action"
        ) as mock_report_action:
            mock_report_action.return_value = {
                "type": "ir.actions.report",
                "report_name": "barcode_report",
            }
            report_action = record.print_barcodes()
            mock_report_action.assert_called_once()
            self.assertEqual(
                report_action,
                {"type": "ir.actions.report", "report_name": "barcode_report"},
            )

    def test_display_assign_serial(self):
        self.wiz_scan_read_inventory.write({"product_id": self.product_tracking_serial})
        self.assertTrue(self.wiz_scan_read_inventory.display_assign_serial)
        self.wiz_scan_read_inventory.write({"product_id": self.product_wo_tracking})
        self.assertFalse(self.wiz_scan_read_inventory.display_assign_serial)

    def test_create_lot(self):
        self.wiz_scan._compute_create_lot()
        self.assertTrue(self.wiz_scan.create_lot)

        self.wiz_scan.option_group_id.create_lot = False
        self.wiz_scan._compute_create_lot()
        self.assertFalse(self.wiz_scan.create_lot)

    def test_set_message_info(self):
        self.wiz_scan.barcode = "ABC123"
        message_type = "info"
        message = "MESSAGE INFO"
        with patch.object(type(self.wiz_scan), "send_bus_done") as mock_send:
            self.wiz_scan._set_message_info(message_type=message_type, message=message)
            # Messages are only buffered, nothing is notified yet
            mock_send.assert_not_called()
        self.assertFalse(self.wiz_scan.manual_entry)
        expected_msg = "{} ({})".format("ABC123", message)
        self.assertEqual(self.wiz_scan.message, expected_msg)
        self.assertEqual(self.wiz_scan.message_type, message_type)

        # Intermediate messages are overwritten and only the last one is
        # notified when the interaction ends
        self.wiz_scan.barcode = False
        self.wiz_scan.manual_entry = False
        self.wiz_scan._set_message_info("more_match", "INTERMEDIATE")
        self.wiz_scan._set_message_info("not_found", "NOT FOUND")
        self.assertTrue(self.wiz_scan.manual_entry)
        self.assertEqual(self.wiz_scan.message, "NOT FOUND")
        with patch.object(type(self.wiz_scan), "send_bus_done") as mock_send:
            self.wiz_scan._notify_last_message()
            mock_send.assert_called_once()
            channel, data = mock_send.call_args.args
        self.assertEqual(channel, "stock_barcodes_scan")
        self.assertEqual(data["type"], "actions_barcode_notification")
        payload = data["payload"]
        self.assertEqual(payload["message"], "NOT FOUND")
        self.assertEqual(payload["message_type"], "danger")

        # Success messages are only notified when explicitly requested
        self.wiz_scan._set_message_info("success", "Manual entry OK")
        with patch.object(type(self.wiz_scan), "send_bus_done") as mock_send:
            self.wiz_scan._notify_last_message()
            mock_send.assert_not_called()
            self.wiz_scan._notify_last_message(include_success=True)
            mock_send.assert_called_once()

    def test_process_barcode_location_dest_id(self):
        self.wiz_scan.barcode = "8411322222568"
        location_dest = self.wiz_scan.process_barcode_location_dest_id()
        self.assertTrue(location_dest)

        self.wiz_scan.barcode = "8411322233568"
        location_dest = self.wiz_scan.process_barcode_location_dest_id()
        self.assertFalse(location_dest)

    def test_process_barcode_product_id(self):
        self.wiz_scan.barcode = "8433281007050"
        barcode_product = self.wiz_scan.process_barcode_product_id()
        self.assertFalse(barcode_product)

        with patch.object(type(self.Product), "search_count", return_value=2):
            barcode_product = self.wiz_scan.process_barcode_product_id()
            self.assertFalse(barcode_product)

        with patch.object(type(self.Product), "create"):
            barcode_product = self.wiz_scan.process_barcode_product_id()
            self.assertFalse(barcode_product)

        product_data = {
            "name": "Product service",
            "type": "service",
            "list_price": 100.0,
            "barcode": "1234896568",
        }
        fake_product = self.ProductTemplate.browse(42)
        with patch.object(
            type(self.ProductTemplate), "create", return_value=fake_product
        ) as mock_create:
            product_id = self.ProductTemplate.create(product_data)
            mock_create.assert_called_once_with(product_data)
            self.wiz_scan.barcode = "1234896568"
            self.wiz_scan.product_id = product_id.id
            barcode_product = self.wiz_scan.process_barcode_product_id()
            self.assertFalse(barcode_product)

    def test_compute_action_ids(self):
        self.WizStockBarcodeRead._compute_action_ids()
        action_ids = self.wiz_scan.action_ids.ids
        self.assertIn(self.barcode_action_valid.id, action_ids)
        self.assertGreaterEqual(len(action_ids), 1)
        self.wiz_scan.onchange_visible_force_done()
        self.assertFalse(self.wiz_scan.visible_force_done)

    def test_process_barcode_lot_id(self):
        lot_id = self.wiz_scan.process_barcode_lot_id()
        self.assertFalse(lot_id)

        self.wiz_scan.barcode = "8411822222568"
        lot_id = self.wiz_scan.with_user(self.user_test).process_barcode_lot_id()
        self.assertTrue(lot_id)
        self.assertEqual(self.wiz_scan.product_id, self.lot_1.product_id)
        self.wiz_scan.option_group_id.fill_fields_from_lot = True

    def test_process_barcode_package_id(self):
        package = self.wiz_scan.process_barcode_package_id()
        self.assertFalse(package)
        wiz_scan_user = self.wiz_scan.with_user(self.user_test_lot)
        self.wiz_scan.barcode = "8411822222568"
        self.wiz_scan.location_id = self.stock_location.id
        result = wiz_scan_user.process_barcode_package_id()
        self.assertTrue(result)

        self.wiz_scan.location_id = self.stock_location_internal.id
        result = wiz_scan_user.process_barcode_package_id()
        self.assertTrue(result)

        self.wiz_scan.barcode = "8411822222599"
        self.wiz_scan.location_id = self.stock_location_internal.id
        result = wiz_scan_user.process_barcode_package_id()
        self.assertFalse(result)

        self.wiz_scan.owner_id = self.user_test.partner_id.id
        result = wiz_scan_user.process_barcode_package_id()
        self.assertFalse(result)

    def test_process_barcode_result_package_id(self):
        package = self.wiz_scan.process_barcode_result_package_id()
        self.assertFalse(package)

        wiz_scan_user = self.wiz_scan.with_user(self.user_test_lot)
        self.wiz_scan.barcode = "84118222225681"
        result = wiz_scan_user.process_barcode_result_package_id()
        self.assertFalse(result)

        self.wiz_scan.barcode = "8411822222568"
        result = wiz_scan_user.process_barcode_result_package_id()
        self.assertTrue(result)

    def test_process_barcode_packaging_uom_id(self):
        self.assertFalse(self.wiz_scan.process_barcode_packaging_uom_id())

        wiz_scan_user = self.wiz_scan.with_user(self.user_test_packing)
        wiz_scan_user.barcode = self.packaging_tracking.barcode
        self.assertTrue(wiz_scan_user.process_barcode_packaging_uom_id())
        self.assertEqual(wiz_scan_user.product_id, self.product_tracking)
        self.assertEqual(wiz_scan_user.packaging_uom_id, self.packaging_uom_tracking)
        self.assertEqual(wiz_scan_user.product_qty, 5.0)

    def test_packaging_scan_switches_product(self):
        self.wiz_scan.product_id = self.product_tracking
        self.wiz_scan.lot_id = self.lot_1

        self.assertTrue(
            self.wiz_scan.action_packaging_scaned_post(self.packaging_tracking_serial)
        )
        self.assertEqual(self.wiz_scan.product_id, self.product_tracking_serial)
        self.assertEqual(
            self.wiz_scan.packaging_uom_id, self.packaging_uom_tracking_serial
        )
        self.assertFalse(self.wiz_scan.lot_id)
        self.assertEqual(self.wiz_scan.product_qty, 5.0)

    def test_create_packaging_barcode(self):
        wizard = self.WizStockBarcodesNewPackaging.with_context(
            active_model=self.wiz_scan._name, active_id=self.wiz_scan.id
        ).create(
            {
                "product_id": self.product_tracking.id,
                "barcode": "1234567890123",
                "name": "Box 6 Units",
                "quantity": 6.0,
            }
        )

        action = wizard.confirm()
        packaging = self.ProductUom.search([("barcode", "=", "1234567890123")], limit=1)
        self.assertTrue(packaging)
        self.assertEqual(packaging.product_id, self.product_tracking)
        self.assertEqual(packaging.uom_id.relative_uom_id, self.product_tracking.uom_id)
        self.assertEqual(packaging.uom_id.relative_factor, 6.0)
        self.assertIn(packaging.uom_id, self.product_tracking.uom_ids)
        self.assertEqual(self.wiz_scan.packaging_uom_id, packaging.uom_id)
        self.assertEqual(action["res_id"], self.wiz_scan.id)

    def test_create_packaging_barcode_reuses_uom_of_same_size(self):
        # A new barcode for a known packaging size reuses its UoM instead of
        # creating a duplicated one.
        uom_count = self.env["uom.uom"].search_count([])
        wizard = self.WizStockBarcodesNewPackaging.with_context(
            active_model=self.wiz_scan._name, active_id=self.wiz_scan.id
        ).create(
            {
                "product_id": self.product_wo_tracking.id,
                "barcode": "1234567890456",
                "name": "Another box of 10",
                "quantity": 10.0,
            }
        )
        wizard.confirm()
        packaging = self.ProductUom.search([("barcode", "=", "1234567890456")])
        self.assertEqual(packaging.uom_id, self.packaging_uom_wo_tracking)
        self.assertEqual(self.env["uom.uom"].search_count([]), uom_count)
        self.assertEqual(self.wiz_scan.packaging_uom_id, self.packaging_uom_wo_tracking)

    def test_create_packaging_barcode_rejects_non_positive_qty(self):
        wizard = self.WizStockBarcodesNewPackaging.with_context(
            active_model=self.wiz_scan._name, active_id=self.wiz_scan.id
        ).create(
            {
                "product_id": self.product_tracking.id,
                "barcode": "1234567890999",
                "name": "Invalid packaging",
                "quantity": 0.0,
            }
        )
        with self.assertRaises(ValidationError):
            wizard.confirm()

    def test_create_packaging_barcode_rejects_other_product(self):
        wizard = self.WizStockBarcodesNewPackaging.with_context(
            active_model=self.wiz_scan._name, active_id=self.wiz_scan.id
        ).create(
            {
                "product_id": self.product_tracking_serial.id,
                "barcode": self.packaging_tracking.barcode,
                "name": "Conflicting packaging",
                "quantity": 2.0,
            }
        )
        with self.assertRaises(ValidationError):
            wizard.confirm()

    def test_scanned_location(self):
        with (
            patch.object(
                type(self.wiz_scan),
                "_barcode_domain",
                return_value=[("barcode", "=", "8411322222111")],
            ),
            patch.object(type(self.wiz_scan), "_set_message_info") as mock_msg,
        ):
            result = self.wiz_scan._scanned_location("8411322222111")
            self.assertTrue(result)
            self.assertEqual(self.wiz_scan.location_id, self.stock_location_internal)
            mock_msg.assert_called_once_with("info", self.env._("Waiting product"))

        result = self.wiz_scan._scanned_location("8411322222111111")
        self.assertFalse(result)

    def test_check_location_condition(self):
        with patch.object(
            type(self.wiz_scan), "check_location_condition", return_value=False
        ):
            result = self.wiz_scan.check_location_condition()
            self.assertFalse(result)
            self.assertEqual(bool(self.wiz_scan.product_id), False)

    def test_check_done_conditions(self):
        with patch.object(
            type(self.wiz_scan), "check_location_condition", return_value=False
        ) as mock_msg:
            self.wiz_scan.product_id = self.product_tracking.id
            result = self.wiz_scan.check_done_conditions()
            self.assertFalse(result)
            mock_msg.assert_called_once()

        with patch.object(
            type(self.wiz_scan), "check_lot_condition", return_value=False
        ):
            result = self.wiz_scan.check_done_conditions()
            self.assertFalse(result)

        with (
            patch.object(
                type(self.wiz_scan), "check_location_condition", return_value=True
            ),
            patch.object(type(self.wiz_scan), "check_lot_condition", return_value=True),
            patch.object(type(self.wiz_scan), "_set_message_info") as mock_msg,
        ):
            self.wiz_scan.product_qty = 0
            self.wiz_scan.product_id = self.product_tracking.id
            result = self.wiz_scan.check_done_conditions()
            self.assertFalse(result)
            mock_msg.assert_any_call("info", self.env._("Waiting quantities"))

    def test_check_guided_values(self):
        result = self.wiz_scan_option_forced._check_guided_values()
        self.assertTrue(result)
        with patch.object(type(self.wiz_scan), "_set_message_info") as mock_msg:
            # 1 condition
            self.wiz_scan_option_forced.product_id = self.product_tracking.id
            self.wiz_scan_option_forced.guided_product_id = (
                self.product_tracking_serial.id
            )
            result = self.wiz_scan_option_forced._check_guided_values()
            self.assertFalse(result)

            # 2 condition
            self.assertEqual(self.wiz_scan_option_forced.product_qty, 0)
            self.wiz_scan_option_lot_forced.product_id = self.product_tracking.id
            self.wiz_scan_option_lot_forced.lot_id = self.lot_1.id
            self.wiz_scan_option_lot_forced.guided_lot_id = self.lot_2.id
            result = self.wiz_scan_option_lot_forced._check_guided_values()
            self.assertFalse(result)

            # 3 condition
            self.wiz_scan_option_location_forced.location_id = self.location_1.id
            self.wiz_scan_option_location_forced.guided_location_id = self.location_2.id
            result = self.wiz_scan_option_location_forced._check_guided_values()
            self.assertFalse(result)

            # 4 condition
            self.wiz_scan_option_location_dest_forced.location_dest_id = (
                self.location_1.id
            )
            self.wiz_scan_option_location_dest_forced.guided_location_dest_id = (
                self.location_2.id
            )
            result = self.wiz_scan_option_location_dest_forced._check_guided_values()
            self.assertFalse(result)

            mock_msg.assert_has_calls(
                [
                    call("more_match", self.env._("Wrong product")),  # 1 condition
                    call("more_match", self.env._("Wrong lot")),  # 2 condition
                    call("more_match", self.env._("Wrong location")),  # 3 condition
                    call(
                        "more_match", self.env._("Wrong location dest")
                    ),  # 4 condition
                ]
            )

    def test_action_done(self):
        with patch.object(type(self.wiz_scan), "_set_message_info") as mock_msg:
            self.wiz_scan.product_qty = 10000000
            result = self.wiz_scan.action_done()
            self.assertFalse(result)
            mock_msg.assert_called_once_with(
                "more_match", self.env._("The quantity is huge")
            )

    def test_action_lot_scaned_post(self):
        self.wiz_scan.action_lot_scaned_post(self.lot_1.name)
        self.assertEqual(self.wiz_scan.lot_name, self.lot_1.name)
        self.assertFalse(self.wiz_scan.lot_id)

        self.wiz_scan.product_id = self.product_tracking.id
        result = self.wiz_scan._create_new_lot()
        self.assertEqual(result.id, self.lot_1.id)

        mock_values = {
            "name": self.lot_1.name,
            "product_id": self.product_tracking_serial1.id,
            "company_id": self.env.company.id,
        }
        with patch.object(
            type(self.wiz_scan), "_prepare_lot_vals", return_value=mock_values
        ) as mock_msg:
            self.wiz_scan.product_id = self.product_tracking_serial.id
            result = self.wiz_scan._create_new_lot()
            self.assertEqual(result.name, self.lot_1.name)
            mock_msg.assert_called_once()

        self.wiz_scan.lot_name = False
        self.wiz_scan.action_lot_scaned_post(self.lot_1.id)
        self.assertEqual(self.wiz_scan.lot_id.id, self.lot_1.id)

    def test_action_clean_product_package(self):
        with patch.object(type(self.wiz_scan), "action_show_step") as mock_msg:
            self.wiz_scan.action_show_step()
            self.assertFalse(self.wiz_scan.product_id)
            mock_msg.assert_called_once()

        with patch.object(type(self.wiz_scan), "action_show_step") as mock_msg:
            self.wiz_scan.action_clean_package()
            self.assertFalse(self.wiz_scan.package_id)
            self.assertFalse(self.wiz_scan.result_package_id)
            mock_msg.assert_called_once()

        self.wiz_scan.reset_qty()
        self.assertEqual(self.wiz_scan.product_qty, 0)
        self.assertEqual(self.wiz_scan.packaging_qty, 0)

        result = self.wiz_scan.open_actions()
        self.assertTrue(self.wiz_scan.display_menu)
        self.assertIsInstance(result, dict)
        self.assertEqual(result["type"], "ir.actions.client")
        self.assertEqual(
            result["xml_id"], "stock_barcodes.action_stock_barcodes_action_client"
        )

        self.wiz_scan.action_force_done()
        self.assertFalse(self.wiz_scan.visible_force_done)

        self.wiz_scan.manual_entry = True
        self.wiz_scan.package_id = self.quant_package_1.id
        self.wiz_scan.onchange_package_id()
        self.assertEqual(self.wiz_scan.barcode, self.quant_package_1.name)

    def test_action_add_scan_manual(self):
        with patch.object(type(self.wiz_scan), "send_bus_done") as mock_msg:
            self.wiz_scan.action_add_scan_manual()
            self.assertTrue(self.wiz_scan.manual_entry)
            mock_msg.assert_called_once_with(
                "stock_barcodes_scan",
                {
                    "type": "stock_barcodes_edit_manual",
                    "payload": {"manual_entry": True},
                },
            )

    def test_action_clean_message(self):
        with patch.object(type(self.wiz_scan), "check_option_required") as mock_msg:
            self.wiz_scan.action_clean_message()
            self.assertFalse(self.wiz_scan.message)
            mock_msg.assert_called_once()

        self.wiz_scan.keep_result_package = True
        self.wiz_scan.action_keep_result_package()
        self.assertFalse(self.wiz_scan.keep_result_package)

        self.wiz_scan.keep_result_package = False
        self.wiz_scan.action_keep_result_package()
        self.assertTrue(self.wiz_scan.keep_result_package)

    def test_display_notification(self):
        message_title = "Title test"
        message = "Message test"
        message_notification = {
            "title": message_title,
            "message": message,
            "type": "warning",
            "sticky": True,
            "res_model": self.wiz_scan_option_display_notification._name,
            "res_id": self.wiz_scan_option_display_notification.ids[0],
        }
        with patch.object(type(self.wiz_scan), "send_bus_done") as mock_msg:
            self.wiz_scan_option_display_notification.display_notification(
                title=message_title, message=message
            )
            mock_msg.assert_called_once_with(
                "stock_barcodes_scan",
                {
                    "type": "stock_barcodes_notify",
                    "payload": message_notification,
                },
            )

    def test_compute_is_manual_qty(self):
        # Option group flags is_manual_qty, is_manual_confirm and auto_lot are
        # propagated to the wizard through their computes.
        self.wiz_scan.option_group_id.write(
            {
                "is_manual_qty": True,
                "is_manual_confirm": True,
                "auto_lot": True,
            }
        )
        self.wiz_scan._compute_is_manual_qty()
        self.assertTrue(self.wiz_scan.is_manual_qty)
        self.assertTrue(self.wiz_scan.is_manual_confirm)
        self.wiz_scan._compute_auto_lot()
        self.assertTrue(self.wiz_scan.auto_lot)

    def test_ignore_filled_fields_message(self):
        # When ignore_filled_fields is enabled and no option matches the scanned
        # barcode, a specific message is shown.
        self.wiz_scan.option_group_id.ignore_filled_fields = True
        self.action_barcode_scanned(self.wiz_scan, "barcodenotfound")
        self.assertIn("field already filled", self.wiz_scan.message)

        self.wiz_scan.option_group_id.ignore_filled_fields = False
        self.action_barcode_scanned(self.wiz_scan, "barcodenotfound")
        self.assertIn(
            "Barcode not found with this screen values", self.wiz_scan.message
        )

    def test_show_stock_and_owner(self):
        # show_stock and show_owner are related to the option group flags.
        self.wiz_scan.option_group_id.write({"show_stock": True, "show_owner": True})
        self.wiz_scan.invalidate_recordset(["show_stock", "show_owner"])
        self.assertTrue(self.wiz_scan.show_stock)
        self.assertTrue(self.wiz_scan.show_owner)
        self.wiz_scan.option_group_id.write({"show_stock": False, "show_owner": False})
        self.wiz_scan.invalidate_recordset(["show_stock", "show_owner"])
        self.assertFalse(self.wiz_scan.show_stock)
        self.assertFalse(self.wiz_scan.show_owner)

    def test_confirmed_moves_states(self):
        # confirmed_moves adds the "confirmed" state to the allowed move states.
        self.wiz_scan.option_group_id.confirmed_moves = True
        self.wiz_scan.invalidate_recordset(["confirmed_moves"])
        self.assertIn("confirmed", self.wiz_scan._states_move_allowed())
        self.wiz_scan.option_group_id.confirmed_moves = False
        self.wiz_scan.invalidate_recordset(["confirmed_moves"])
        self.assertNotIn("confirmed", self.wiz_scan._states_move_allowed())

    def test_ignore_quant_location(self):
        # When ignore_quant_location is disabled the location is taken from the
        # scanned quant, and kept untouched when it is enabled.
        self.wiz_scan.option_group_id.ignore_quant_location = False
        self.wiz_scan.location_id = False
        self.wiz_scan.set_info_from_quants(self.quant_lot_1)
        self.assertEqual(self.wiz_scan.location_id, self.quant_lot_1.location_id)

        self.wiz_scan.option_group_id.ignore_quant_location = True
        self.wiz_scan.location_id = False
        self.wiz_scan.set_info_from_quants(self.quant_lot_1)
        self.assertFalse(self.wiz_scan.location_id)

    def test_allow_negative_quant_lot(self):
        # With fill_fields_from_lot, scanning a lot without stock is rejected
        # unless allow_negative_quant is enabled.
        self.wiz_scan.option_group_id.fill_fields_from_lot = True
        self.wiz_scan.option_group_id.allow_negative_quant = False
        wiz_user = self.wiz_scan.with_user(self.user_test)
        self.wiz_scan.barcode = self.lot_2.name
        with patch.object(type(self.wiz_scan), "_set_message_info") as mock_msg:
            self.assertFalse(wiz_user.process_barcode_lot_id())
            mock_msg.assert_any_call(
                "more_match", "No stock available for this lot with screen values"
            )

        self.wiz_scan.option_group_id.allow_negative_quant = True
        self.wiz_scan.barcode = self.lot_2.name
        self.assertTrue(wiz_user.process_barcode_lot_id())
