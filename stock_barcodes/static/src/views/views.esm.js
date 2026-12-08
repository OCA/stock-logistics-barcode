import {useService} from "@web/core/utils/hooks";
/* Copyright 2024 Akretion
/* Copyright 2024 Tecnativa
 * License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl). */

import {BusPlugin} from "@bus/services/bus_plugin";
import {usePlugin} from "@odoo/owl";
import {NotificationPlugin} from "@web/core/notifications/notification_plugin";
import {UIPlugin} from "@web/core/ui/ui_plugin";
import {getVisibleElements, isVisible} from "@web/core/utils/ui";
import {useLayoutEffect} from "@web/owl2/utils";
import {FormController} from "@web/views/form/form_controller";
import {KanbanController} from "@web/views/kanban/kanban_controller";
import {ListController} from "@web/views/list/list_controller";
import {_t} from "@web/core/l10n/translation";
import {browser} from "@web/core/browser/browser";
import {isAllowedBarcodeModel} from "../utils/barcodes_models_utils.esm";
import {patch} from "@web/core/utils/patch";
import {waitVisibleElement} from "../utils/wait_visible_elment_helper.esm";

let barcodeOverlaysVisible = false;

// This is necessary because the hotkey service does not make its API public for
// some reasons
export function barcodeRemoveHotkeyOverlays() {
    for (const overlay of document.querySelectorAll(".o_barcode_web_hotkey_overlay")) {
        overlay.remove();
    }
    barcodeOverlaysVisible = false;
}

// This is necessary because the hotkey service does not make its API public for
// some reasons
export function barcodeAddHotkeyOverlays(activeElement) {
    for (const el of getVisibleElements(
        activeElement,
        "[data-hotkey]:not(:disabled)"
    )) {
        const hotkey = el.dataset.hotkey;
        const overlay = document.createElement("div");
        overlay.classList.add(
            "o_barcode_web_hotkey_overlay",
            "position-absolute",
            "top-0",
            "bottom-0",
            "start-0",
            "end-0",
            "d-flex",
            "justify-content-center",
            "align-items-center",
            "m-0",
            "bg-black-50",
            "h6"
        );
        const overlayKbd = document.createElement("kbd");
        overlayKbd.className = "small";
        overlayKbd.appendChild(document.createTextNode(hotkey.toUpperCase()));
        overlay.appendChild(overlayKbd);

        let overlayParent = null;
        if (el.tagName.toUpperCase() === "INPUT") {
            // Special case for the search input that has an access key
            // defined. We cannot set the overlay on the input itself,
            // only on its parent.
            overlayParent = el.parentElement;
        } else {
            overlayParent = el;
        }

        if (overlayParent.style.position !== "absolute") {
            overlayParent.style.position = "relative";
        }
        overlayParent.appendChild(overlay);
    }
    barcodeOverlaysVisible = true;
}

function setupView() {
    const actionService = useService("action");
    const uiService = usePlugin(UIPlugin);
    const busService = usePlugin(BusPlugin);
    const notification = usePlugin(NotificationPlugin);

    const handleKeys = async (ev) => {
        if (ev.keyCode === 113) {
            // F2
            const {activeElement} = uiService;

            if (barcodeOverlaysVisible) {
                barcodeRemoveHotkeyOverlays();
            } else {
                barcodeAddHotkeyOverlays(activeElement);
            }
        } else if (ev.keyCode === 120) {
            // F9
            const button = document.querySelector("button[name='action_clean_values']");
            if (button && isVisible(button)) {
                button.click();
            }
        } else if (ev.keyCode === 123 || ev.keyCode === 115) {
            // F12 or F4
            await actionService.doAction(
                "stock_barcodes.action_stock_barcodes_action_client",
                {
                    name: "Barcode wizard menu",
                    res_model: "wiz.stock.barcodes.read.picking",
                    type: "ir.actions.act_window",
                }
            );
        }
    };

    // Helpers: safe audio playback and idle callback fallback
    const safePlay = (audio) => {
        if (!audio) return;
        audio.play();
    };

    // Focus and select the input targeted by a focus notification
    const handleRecordFocus = (payload) => {
        browser.setTimeout(() => {
            // Build a robust selector: [name="..."] input
            let selector = "";
            if (window.CSS && typeof CSS.escape === "function") {
                selector = `[name="${CSS.escape(payload.field_name)}"] input`;
            } else {
                // Basic fallback when the field name needs no CSS escaping
                selector = `[name="${payload.field_name}"] input`;
            }
            browser.setTimeout(() => {
                waitVisibleElement(selector, 5000)
                    .then((input) => {
                        input.focus();
                        input.select();
                    })
                    .catch(() => undefined);
            }, 300);
        }, 0);
    };

    // Notifications limited to the current record (sound, focus, message)
    const handleRecordNotification = (payload, type) => {
        if (type === "stock_barcodes_sound") {
            safePlay(payload?.sound === "ko" ? this.soundKo : this.soundOk);
        } else if (type === "stock_barcodes_focus") {
            handleRecordFocus(payload);
        } else if (type === "stock_barcodes_notify") {
            notification.add(payload?.message || "", {
                title: payload?.title,
                type: payload?.type,
                sticky: Boolean(payload?.sticky),
            });
        }
    };

    // React to a picking validation / inventory application notification
    const handleActionsBarcode = (payload) => {
        if (payload?.valid_picking) {
            notification.add(_t("The transfer has been validated"), {
                type: "success",
            });
        } else if (payload?.apply_inventory) {
            actionService.doAction(
                "stock_barcodes.action_stock_barcodes_action_client"
            );
            notification.add(_t("The inventory adjustment has been validated"), {
                type: "success",
            });
        }
    };

    // Notifications not limited to the current record
    const handleGlobalNotification = (payload, type) => {
        if (type === "stock_barcodes_edit_manual") {
            this.env.bus.trigger(
                payload?.manual_entry
                    ? "enableFormEditBarcode"
                    : "disableFormEditBarcode"
            );
        } else if (type === "actions_barcode") {
            handleActionsBarcode(payload);
        } else if (type === "actions_barcode_notification") {
            notification.add(payload?.message || "", {
                type: payload?.message_type,
                sticky: Boolean(payload?.sticky),
            });
        } else if (type === "count_apply_inventory") {
            // Restored from 16.0 (form_controller.esm.js, lost in the v18
            // migration): the backend sends the number of inventory quants
            // pending to apply on the "stock_barcodes_form_update" channel.
            // Write it into the Apply button counter span(s); without this the
            // span stayed empty and the button rendered "Apply ()".
            const count = payload?.count ?? "";
            document
                .querySelectorAll("span.count_apply_inventory")
                .forEach((el) => (el.textContent = count));
        }
    };

    const handleNotification = (notif) => {
        const {payload, type} = notif;
        if (
            this.model.root.resModel === payload.res_model &&
            this.model.root.resId === payload.res_id
        ) {
            handleRecordNotification(payload, type);
        }
        handleGlobalNotification(payload, type);
    };

    // The bus service maps subscriptions by callback identity, so the same
    // function must never be subscribed to two notification types: the
    // second subscribe would overwrite the stored wrapper and unsubscribe
    // would leak the first listener, showing every notification once per
    // leaked handler.
    const handleFormUpdateNotification = (notif) => handleNotification(notif);

    useLayoutEffect(
        () => {
            // Keydown handler
            const onKeyDown = handleKeys;

            // Create audio elements without jQuery
            // (not needed to append to DOM to play)
            const soundOk = new browser.Audio(
                "/stock_barcodes/static/src/sounds/bell.wav"
            );
            soundOk.preload = "auto";
            const soundKo = new browser.Audio(
                "/stock_barcodes/static/src/sounds/error.wav"
            );
            soundKo.preload = "auto";

            // Store references on the component instance
            this.soundOk = soundOk;
            this.soundKo = soundKo;

            busService.start();
            busService.subscribe("stock_barcodes_scan", handleNotification);
            // Inventory "Apply" button counter is pushed on this channel
            busService.subscribe(
                "stock_barcodes_form_update",
                handleFormUpdateNotification
            );
            // DOM event
            document.body.addEventListener("keydown", onKeyDown);

            // Cleanup
            return () => {
                busService.unsubscribe("stock_barcodes_scan", handleNotification);
                busService.unsubscribe(
                    "stock_barcodes_form_update",
                    handleFormUpdateNotification
                );
                document.body.removeEventListener("keydown", onKeyDown);
                // Drop references (not appended, so no DOM removal needed)
                this.soundOk = null;
                this.soundKo = null;
            };
        },
        // Subscribe once on mount: OWL default dependencies ([NaN]) re-apply
        // the effect on every render
        () => []
    );
}

function patchControllerSetup(Controller) {
    patch(Controller.prototype, {
        setup() {
            super.setup(...arguments);
            const resModel = this?.props?.resModel;
            if (resModel && isAllowedBarcodeModel(resModel)) {
                setupView.call(this);
            }
        },
    });
}
patchControllerSetup(KanbanController);
patchControllerSetup(FormController);
patchControllerSetup(ListController);
