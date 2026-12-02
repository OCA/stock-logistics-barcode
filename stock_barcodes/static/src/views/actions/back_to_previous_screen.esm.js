/* Copyright 2026 Tecnativa - Carlos Dauden
 * License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl). */

import {registry} from "@web/core/registry";

/**
 * Leaves the scanner for the screen it was opened from, reloaded, instead of
 * stacking a new screen over the scanner (e.g. after validating a transfer).
 */
async function backToPreviousScreen(env) {
    await env.services.action.restore();
}

registry
    .category("actions")
    .add("stock_barcodes_back_to_previous_screen", backToPreviousScreen);
