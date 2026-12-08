import {Component, usePlugin, useProps, xml} from "@odoo/owl";
import {BarcodePlugin} from "@barcodes/barcode_plugin";
import {registry} from "@web/core/registry";
import {standardFieldProps} from "@web/views/fields/standard_field_props";
import {useBus} from "@web/core/utils/hooks";

/** True if the field is the barcode reader of one of the OCA scan wizards. */
export function isStockBarcodesReader(props) {
    const resModel = props?.record?.resModel || "";
    return (
        resModel.startsWith("wiz.stock.barcodes.read") &&
        props?.name === "_barcode_scanned"
    );
}

/**
 * Invisible field which writes the scanned barcodes in the `_barcode_scanned`
 * field of the stock.barcodes.events.mixin models. It replaces the
 * `barcode_handler` field widget, removed from Odoo 20.0.
 */
export class StockBarcodesBarcodeHandlerField extends Component {
    static template = xml``;
    props = useProps(standardFieldProps);

    setup() {
        const barcode = usePlugin(BarcodePlugin);
        useBus(barcode.bus, "barcode_scanned", (ev) => this.onBarcodeScanned(ev));
    }

    async onBarcodeScanned(event) {
        const {barcode} = event.detail;
        if (!isStockBarcodesReader(this.props)) {
            return this.props.record.update({[this.props.name]: barcode});
        }
        // Wait for the _barcode_scanned onchange before clicking the button,
        // otherwise it can process an empty or the previously scanned barcode.
        await this.props.record.update({[this.props.name]: barcode});
        const btn = document.getElementById("dummy_on_barcode_scanned");
        if (btn instanceof HTMLElement) {
            btn.click();
        }
    }
}

registry.category("fields").add("stock_barcodes_barcode_handler", {
    component: StockBarcodesBarcodeHandlerField,
});
