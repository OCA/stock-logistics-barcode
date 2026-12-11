# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from odoo import models


class StockInventoryAdjustmentName(models.TransientModel):
    _inherit = "stock.inventory.adjustment.name"

    def _get_quants_context(self):
        # action_apply() replaces the quants context with this one: keep the
        # flag set by the barcode inventory wizard, so that the barcode
        # interface is notified once the quants are applied.
        res = super()._get_quants_context()
        if self.env.context.get("barcode_apply_inventory"):
            res["barcode_apply_inventory"] = True
        return res
