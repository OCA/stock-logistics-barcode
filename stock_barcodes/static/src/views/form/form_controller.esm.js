/** @odoo-module **/

/*
 * StockBarcodesFormController for Odoo 18 (compatible with 16/17).
 *
 * Goals:
 * - Provide a public method `openBarcodeScanner()` that starts scanning via the
 *   (optional) "barcode" service when available, with graceful fallback.
 * - Emit an app-level event on successful scans so other parts (renderer, model,
 *   kanban list, etc.) can react without tight coupling.
 * - Ensure proper cleanup on unmount / navigation to avoid leaks.
 *
 * OCA-friendly: uses public services/hooks only (no private APIs).
 */

import {FormController} from "@web/views/form/form_controller";
import {_t} from "@web/core/l10n/translation";
import {useService} from "@web/core/utils/hooks";
import {useEffect} from "@odoo/owl";
import {scanBarcode} from "@web/core/barcode/barcode_dialog";

export class StockBarcodesFormController extends FormController {
    /**
     * Buttons that open the record the scanner works on, with the field that
     * holds it. Other scanners (e.g. batches) can add theirs.
     */
    static openRecordButtons = {action_open_picking: "picking_id"};

    setup() {
        super.setup();
        // Needed to hide the odoo's navbar
        this.display = {...this.display, controlPanel: false};
        // Public services (safe across 16/17/18)
        this.notification = useService("notification");
        this.action = useService("action");
        this.ui = useService("ui");

        // Barcode service is optional (exists if stock_barcode or similar is loaded).
        // Keep it guarded so the controller works even without that module.
        this.barcode = null;
        try {
            this.barcode = useService("barcode");
        } catch {
            // Service not available; fall back gracefully
            this.barcode = null;
        }

        // Track stop handler for cleanup if barcode service is in use
        this._stopBarcode = null;

        // Defensive cleanup on page/tab visibility or component teardown
        useEffect(
            () => {
                const onVisibilityChange = () => {
                    if (document.hidden) {
                        this._stopScannerIfAny();
                    }
                };
                document.addEventListener("visibilitychange", onVisibilityChange, true);

                return () => {
                    document.removeEventListener(
                        "visibilitychange",
                        onVisibilityChange,
                        true
                    );
                    this._stopScannerIfAny();
                };
            },
            () => []
        );
    }

    /**
     * Public: open the barcode scanner.
     * Prefer the "barcode" service when available, otherwise warn the user.
     */
    async openBarcodeScanner() {
        // If a scanner is already running, stop and restart for a clean session.
        this._stopScannerIfAny();

        if (this.barcode) {
            try {
                const code = await scanBarcode(this.env);
                if (code) {
                    this.onBarcodeScanned(code);
                }
            } catch (error) {
                this.onBarcodeError(error);
            }
            return;
        }

        // Fallback: no service available
        this._notifyWarn(
            _t(
                "No barcode service available. Install/enable stock_barcode or use a hardware wedge scanner."
            )
        );
    }

    /**
     * Hook: called when a barcode has been scanned.
     * Default behavior is to emit an event that others can subscribe to.
     * Override this to implement custom search/write/open flows.
     */
    onBarcodeScanned(code) {
        // Camera scans follow the same field/onchange workflow as hardware scans.
        this.barcode?.bus.trigger("barcode_scanned", {barcode: code});
        // Emit an application-level event so renderer or parent components can handle it.
        // Consumers can listen to: env.bus.on("stock_barcodes:scan", (evt) => {...})
        const payload = {
            code,
            model: this.props?.resModel || null,
            resId: this.props?.resId || null,
            viewType: "form",
        };
        this.env.bus.trigger("stock_barcodes:scan", payload);

        // Optional UX hint
        this._notifySuccess(_t("Scanned: %s").replace("%s", code));
    }

    /**
     * Hook: called when the barcode service reports an error.
     */
    onBarcodeError(err) {
        const msg =
            (err && (err.message || err.toString?.())) || _t("Barcode scan error.");
        this._notifyDanger(msg);
        this._stopScannerIfAny();
    }

    /**
     * Ensure we stop the scanner on navigation.
     * Odoo calls beforeLeave() in several flows; we keep it defensive.
     */
    async beforeLeave() {
        this._stopScannerIfAny();
        if (super.beforeLeave) {
            return super.beforeLeave();
        }
    }

    /**
     * The scanner never stays in the breadcrumbs under another screen, so
     * going back and forth between a transfer and its scanner does not pile
     * up breadcrumbs. With a previous screen (the transfer form or list the
     * scanner was opened from, with its breadcrumbs):
     *
     * - The back arrow of the header (`open_actions`) returns to it. Without
     *   a previous screen it opens the barcode actions menu.
     * - The button of the record (the transfer name) returns to it when it is
     *   that record's form, and otherwise opens the record in place of the
     *   scanner.
     * - Validating returns to it, reloaded (see `get_action_after_validate`).
     *
     * The control panel is hidden here, so these buttons are the only way
     * back that keeps the breadcrumbs: the browser back button rebuilds them
     * from the URL and loses the domains of actions returned by Python
     * methods (e.g. the transfers of a sale order).
     */
    async beforeExecuteActionButton(clickParams) {
        if (!this._hasPreviousScreen()) {
            return super.beforeExecuteActionButton(...arguments);
        }
        const recordField = this.constructor.openRecordButtons[clickParams.name];
        const goBack =
            clickParams.name === "open_actions" ||
            (recordField && this._previousScreenIsForm(recordField));
        if (!goBack) {
            if (recordField) {
                clickParams.stackPosition = "replaceCurrentAction";
            } else {
                // Only for the buttons that work on the scanner (validate):
                // the web client also copies it into the context of the
                // action the button returns.
                clickParams.buttonContext = {
                    ...clickParams.buttonContext,
                    stock_barcodes_back_to_previous_screen: true,
                };
            }
            return super.beforeExecuteActionButton(...arguments);
        }
        const proceed = await super.beforeExecuteActionButton(...arguments);
        if (proceed !== false) {
            this.env.config.historyBack();
        }
        return false;
    }

    // -----------------------------
    // Internal helpers
    // -----------------------------

    _hasPreviousScreen() {
        const {breadcrumbs, historyBack} = this.env.config || {};
        return Boolean(historyBack && breadcrumbs && breadcrumbs.length > 1);
    }

    /**
     * Whether the previous screen is the form of the record held by the given
     * many2one field of the scanner. The breadcrumb URL of a form ends with
     * its record id (`/odoo/action-123/45`).
     */
    _previousScreenIsForm(fieldName) {
        const value = this.model.root.data[fieldName];
        const resId = Array.isArray(value) ? value[0] : value?.id;
        const previous = this.env.config.breadcrumbs.at(-2);
        return Boolean(
            resId && previous?.isFormView && previous.url.endsWith(`/${resId}`)
        );
    }

    _stopScannerIfAny() {
        if (typeof this._stopBarcode === "function") {
            try {
                this._stopBarcode();
            } catch {
                // Ignore
            }
        }
        this._stopBarcode = null;
    }

    _notifyInfo(message) {
        this.notification.add(message, {type: "info"});
    }
    _notifyWarn(message) {
        this.notification.add(message, {type: "warning"});
    }
    _notifyDanger(message) {
        this.notification.add(message, {type: "danger"});
    }
    _notifySuccess(message) {
        this.notification.add(message, {type: "success"});
    }
}
