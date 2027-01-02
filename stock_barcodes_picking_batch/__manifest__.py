# Copyright 2021 Tecnativa - Sergio Teruel
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).
{
    "name": "Stock Barcodes Picking Batch",
    "summary": "It provides read barcodes on stock operations from batch pickings.",
    "version": "18.0.1.0.0",
    "author": "Tecnativa, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/stock-logistics-barcode",
    "license": "AGPL-3",
    "maintainers": ["carlosdauden", "sergio-teruel"],
    "category": "Extra Tools",
    "depends": ["stock_barcodes", "stock_picking_batch"],
    "data": [
        "data/stock_barcodes_action.xml",
        "views/stock_picking_batch_views.xml",
        "wizard/stock_barcodes_read_picking_batch_views.xml",
        "wizard/stock_barcodes_read_todo_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "stock_barcodes_picking_batch/static/src/**/*.js",
        ],
    },
    "installable": True,
    "auto_install": True,
}
