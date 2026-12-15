# Copyright 2019 Sergio Teruel <sergio.teruel@tecnativa.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import models


class BarcodesEventsMixin(models.AbstractModel):
    _inherit = "barcodes.barcode_events_mixin"

    def send_bus_done(self, channel, type_channel, data=None):
        """Send a notification to the web client of the current user only.

        The web client dispatches these notifications by type, so they are sent
        to the user partner channel (always subscribed by Odoo) instead of a
        global named channel, which would broadcast them to every connected
        user. ``channel`` is kept for API compatibility but no longer used as
        target.
        """
        self.env["bus.bus"]._sendone(self.env.user.partner_id, type_channel, data or {})
