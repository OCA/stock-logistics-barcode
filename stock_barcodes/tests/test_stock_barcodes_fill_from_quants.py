# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests.common import tagged

from .common import TestCommonStockBarcodes


@tagged("post_install", "-at_install")
class TestStockBarcodesFillFromQuants(TestCommonStockBarcodes):
    """Fill the screen values from the stock of the scanned product or lot"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.groups_id += cls.env.ref("stock.group_tracking_lot")
        cls.option_group_fill = cls._create_barcode_option_group(
            fill_fields_from_lot=True
        )
        cls.wiz = cls.WizScanReadPicking.create(
            {"option_group_id": cls.option_group_fill.id, "step": 2}
        )
        cls.lot_stock = cls._create_lot("LOT-STOCK", cls.product_tracking)

    @classmethod
    def _create_lot(cls, name, product):
        return cls.StockProductionLot.create(
            {"name": name, "product_id": product.id, "company_id": cls.company.id}
        )

    def _add_stock(self, product, location, qty, **kwargs):
        self.StockQuant._update_available_quantity(product, location, qty, **kwargs)

    def test_lot_in_one_location(self):
        self._add_stock(
            self.product_tracking, self.location_1, 7.0, lot_id=self.lot_stock
        )
        self.wiz.barcode = "LOT-STOCK"
        self.assertTrue(self.wiz.process_barcode_lot_id())
        self.assertEqual(self.wiz.product_id, self.product_tracking)
        self.assertEqual(self.wiz.lot_id, self.lot_stock)
        self.assertEqual(self.wiz.location_id, self.location_1)
        self.assertEqual(self.wiz.product_qty, 7.0)

    def test_lot_in_several_locations(self):
        """The location must be scanned when the lot is in more than one"""
        for location in self.location_1 | self.location_2:
            self._add_stock(self.product_tracking, location, 3.0, lot_id=self.lot_stock)
        self.wiz.barcode = "LOT-STOCK"
        self.assertTrue(self.wiz.process_barcode_lot_id())
        self.assertEqual(self.wiz.product_id, self.product_tracking)
        self.assertEqual(self.wiz.lot_id, self.lot_stock)
        self.assertFalse(self.wiz.location_id)
        # With the location on the screen, only its stock is used
        self.wiz.location_id = self.location_2
        self.assertTrue(self.wiz.process_barcode_lot_id())
        self.assertEqual(self.wiz.location_id, self.location_2)
        self.assertEqual(self.wiz.product_qty, 3.0)

    def test_lot_without_stock(self):
        self.wiz.barcode = "LOT-STOCK"
        self.assertFalse(self.wiz.process_barcode_lot_id())
        self.assertEqual(self.wiz.message_type, "more_match")
        self.assertFalse(self.wiz.lot_id)
        # Unless negative quants are allowed
        self.option_group_fill.allow_negative_quant = True
        self.assertTrue(self.wiz.process_barcode_lot_id())
        self.assertEqual(self.wiz.lot_id, self.lot_stock)

    def test_lot_name_in_several_products(self):
        other_lot = self._create_lot("LOT-STOCK", self.product_tracking_serial)
        self.option_group_fill.fill_fields_from_lot = False
        self.wiz.barcode = "LOT-STOCK"
        self.assertFalse(self.wiz.process_barcode_lot_id())
        self.assertEqual(self.wiz.message_type, "more_match")
        self.assertFalse(self.wiz.lot_id)
        # The product on the screen solves the ambiguity
        self.wiz.product_id = self.product_tracking_serial
        self.assertTrue(self.wiz.process_barcode_lot_id())
        self.assertEqual(self.wiz.lot_id, other_lot)

    def test_new_lot_name(self):
        self.wiz.product_id = self.product_tracking
        self.wiz.barcode = "LOT-NEW"
        self.assertTrue(self.wiz.process_barcode_lot_id())
        self.assertEqual(self.wiz.lot_name, "LOT-NEW")

    def test_package_with_several_lots(self):
        package = self.StockQuantpackage.create({"name": "PACK-LOTS"})
        for lot in self.lot_stock | self.lot_2:
            self._add_stock(
                self.product_tracking,
                self.location_1,
                2.0,
                lot_id=lot,
                package_id=package,
            )
        self.wiz.barcode = "PACK-LOTS"
        self.assertTrue(self.wiz.process_barcode_package_id())
        self.assertEqual(self.wiz.package_id, package)
        self.assertEqual(self.wiz.product_id, self.product_tracking)
        self.assertEqual(self.wiz.location_id, self.location_1)
        self.assertFalse(self.wiz.lot_id)

    def test_product_fills_from_location_stock(self):
        self._add_stock(
            self.product_tracking, self.location_1, 6.0, lot_id=self.lot_stock
        )
        self.wiz.location_id = self.location_1
        self.wiz.barcode = self.product_tracking.barcode
        self.assertTrue(self.wiz.process_barcode_product_id())
        self.assertEqual(self.wiz.product_id, self.product_tracking)
        self.assertEqual(self.wiz.lot_id, self.lot_stock)
        self.assertEqual(self.wiz.product_qty, 6.0)

    def test_product_type_not_allowed(self):
        self.Product.create(
            {"name": "Service", "type": "service", "barcode": "SERVICE-BARCODE"}
        )
        self.wiz.barcode = "SERVICE-BARCODE"
        self.assertFalse(self.wiz.process_barcode_product_id())
        self.assertEqual(self.wiz.message_type, "not_found")
        self.assertFalse(self.wiz.product_id)

    def test_action_manual_quantity(self):
        action = self.wiz.action_manual_quantity()
        self.assertEqual(action["res_id"], self.wiz.id)
        self.assertEqual(
            action["views"],
            [
                (
                    self.env.ref(
                        "stock_barcodes.view_stock_barcodes_read_form_manual_qty"
                    ).id,
                    "form",
                )
            ],
        )
