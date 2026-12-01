/* Copyright 2026 Tecnativa - Carlos Dauden
 * License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl). */

import {expect, test} from "@odoo/hoot";
import {animationFrame} from "@odoo/hoot-mock";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";
import {
    contains,
    defineModels,
    fields,
    getService,
    models,
    mountWithCleanup,
    onRpc,
} from "@web/../tests/web_test_helpers";
import {WebClient} from "@web/webclient/webclient";
import "@stock_barcodes/views/form/form_view.esm";

class ScannerTest extends models.Model {
    _name = "scanner.test";
    name = fields.Char();
    _records = [{id: 1, name: "Scanner"}];
    _views = {
        form: `<form js_class="stock_barcodes_form">
            <button name="open_actions" type="object" string="Back"/>
            <field name="name"/>
        </form>`,
    };
}

class StockPicking extends models.Model {
    _name = "stock.picking";
    name = fields.Char();
    _records = [{id: 1, name: "WH/OUT/00001"}];
    _views = {
        form: `<form><field name="name"/></form>`,
    };
}

defineMailModels();
defineModels([ScannerTest, StockPicking]);

const scannerAction = {
    type: "ir.actions.act_window",
    res_model: "scanner.test",
    res_id: 1,
    views: [[false, "form"]],
    target: "fullscreen",
};

test("scanner back arrow returns to the transfer it was opened from", async () => {
    onRpc("open_actions", () => {
        expect.step("open actions menu");
        return false;
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction({
        type: "ir.actions.act_window",
        res_model: "stock.picking",
        res_id: 1,
        views: [[false, "form"]],
    });
    await getService("action").doAction(scannerAction);
    expect(".o_field_widget[name='name'] input").toHaveValue("Scanner");
    await contains("button[name='open_actions']").click();
    await animationFrame();
    expect(".o_field_widget[name='name'] input").toHaveValue("WH/OUT/00001");
    expect.verifySteps([]);
});

test("scanner back arrow opens the actions menu without previous screen", async () => {
    onRpc("open_actions", () => {
        expect.step("open actions menu");
        return false;
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction(scannerAction);
    await contains("button[name='open_actions']").click();
    await animationFrame();
    expect.verifySteps(["open actions menu"]);
});
