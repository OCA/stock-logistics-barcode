# Copyright 2019 Sergio Teruel <sergio.teruel@tecnativa.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import api, fields, models


class StockBarcodesEventsMixin(models.AbstractModel):
    """Mixin for the models reacting when a barcode is scanned in their form
    views, which contain
    `<field name="_barcode_scanned" widget="stock_barcodes_barcode_handler"/>`.

    It replaces `barcodes.barcode_events_mixin`, removed from Odoo 20.0.
    Models using this mixin must implement `on_barcode_scanned`: it works like
    an onchange and receives the scanned barcode.
    """

    _name = "stock.barcodes.events.mixin"
    _description = "Stock Barcodes Events Mixin"

    _barcode_scanned = fields.Char(
        "Barcode Scanned", help="Value of the last barcode scanned.", store=False
    )

    @api.onchange("_barcode_scanned")
    def _on_barcode_scanned(self):
        barcode = self._barcode_scanned
        if barcode:
            self._barcode_scanned = ""
            return self.on_barcode_scanned(barcode)

    def on_barcode_scanned(self, barcode):
        raise NotImplementedError(
            "Models using stock.barcodes.events.mixin must implement on_barcode_scanned"
        )

    def send_bus_done(self, channel, data=None):
        self.env.user._bus_send(channel, data or {})
