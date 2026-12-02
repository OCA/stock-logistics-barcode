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
import "@stock_barcodes/views/actions/back_to_previous_screen.esm";

class ScannerTest extends models.Model {
    _name = "scanner.test";
    name = fields.Char();
    picking_id = fields.Many2one({relation: "stock.picking"});
    _records = [{id: 1, name: "Scanner", picking_id: 1}];
    _views = {
        form: `<form js_class="stock_barcodes_form">
            <button name="open_actions" type="object" string="Back"/>
            <button name="action_open_picking" type="object" string="Transfer"/>
            <button name="action_validate_picking" type="object" string="Validate"/>
            <field name="name"/>
            <field name="picking_id"/>
        </form>`,
    };
}

class StockPicking extends models.Model {
    _name = "stock.picking";
    name = fields.Char();
    _records = [
        {id: 1, name: "WH/OUT/00001"},
        {id: 2, name: "WH/OUT/00002"},
    ];
    _views = {
        form: `<form><field name="name"/></form>`,
        list: `<list><field name="name"/></list>`,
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

const pickingFormAction = {
    type: "ir.actions.act_window",
    res_model: "stock.picking",
    res_id: 1,
    views: [[false, "form"]],
};

const pickingListAction = {
    type: "ir.actions.act_window",
    name: "Transfers",
    res_model: "stock.picking",
    views: [[false, "list"]],
};

function openPickingRpc() {
    onRpc("action_open_picking", ({kwargs}) => {
        expect.step(
            `open transfer back=${Boolean(
                kwargs.context.stock_barcodes_back_to_previous_screen
            )}`
        );
        return pickingFormAction;
    });
}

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

test("transfer button returns to the form of that transfer", async () => {
    openPickingRpc();
    await mountWithCleanup(WebClient);
    await getService("action").doAction(pickingFormAction);
    await getService("action").doAction(scannerAction);
    await contains("button[name='action_open_picking']").click();
    await animationFrame();
    expect.verifySteps([]);
    expect(".o_breadcrumb .active").toHaveText("WH/OUT/00001");
    expect(".o_breadcrumb li.breadcrumb-item").toHaveCount(0);
});

test("transfer button opens the transfer in place of the scanner", async () => {
    openPickingRpc();
    await mountWithCleanup(WebClient);
    await getService("action").doAction(pickingListAction);
    await getService("action").doAction(scannerAction);
    await contains("button[name='action_open_picking']").click();
    await animationFrame();
    expect.verifySteps(["open transfer back=false"]);
    expect(".o_field_widget[name='name'] input").toHaveValue("WH/OUT/00001");
    expect(".o_breadcrumb li.breadcrumb-item").toHaveText("Transfers");
});

test("validating returns to the previous screen", async () => {
    onRpc("action_validate_picking", ({kwargs}) => {
        expect.step(
            `validate back=${kwargs.context.stock_barcodes_back_to_previous_screen}`
        );
        return {
            type: "ir.actions.client",
            tag: "stock_barcodes_back_to_previous_screen",
        };
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction(pickingListAction);
    await getService("action").doAction(scannerAction);
    await contains("button[name='action_validate_picking']").click();
    await animationFrame();
    expect.verifySteps(["validate back=true"]);
    expect(".o_list_view").toHaveCount(1);
    expect(".o_breadcrumb .active").toHaveText("Transfers");
});

test("validating without previous screen does not ask to go back", async () => {
    onRpc("action_validate_picking", ({kwargs}) => {
        expect.step(
            `validate back=${Boolean(
                kwargs.context.stock_barcodes_back_to_previous_screen
            )}`
        );
        return false;
    });
    await mountWithCleanup(WebClient);
    await getService("action").doAction(scannerAction);
    await contains("button[name='action_validate_picking']").click();
    await animationFrame();
    expect.verifySteps(["validate back=false"]);
});
