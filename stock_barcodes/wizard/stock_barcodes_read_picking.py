# Copyright 2019 Sergio Teruel <sergio.teruel@tecnativa.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
import logging
from collections import OrderedDict, defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import first
from odoo.tools import is_html_empty
from odoo.tools.float_utils import float_compare, float_round
from odoo.tools.safe_eval import safe_eval

_logger = logging.getLogger(__name__)


class WizStockBarcodesReadPicking(models.TransientModel):
    _name = "wiz.stock.barcodes.read.picking"
    _inherit = "wiz.stock.barcodes.read"
    _description = "Wizard to read barcode on picking"

    picking_id = fields.Many2one(
        comodel_name="stock.picking", string="Picking", readonly=True
    )
    picking_state = fields.Selection(related="picking_id.state")
    picking_ids = fields.Many2many(
        comodel_name="stock.picking", string="Pickings", readonly=True
    )
    picking_product_qty = fields.Float(
        string="Picking quantities", digits="Product Unit of Measure", readonly=True
    )
    picking_type_code = fields.Selection(
        [("incoming", "Vendors"), ("outgoing", "Customers"), ("internal", "Internal")],
        "Type of Operation",
    )

    move_line_ids = fields.One2many(
        comodel_name="stock.move.line", compute="_compute_move_line_ids"
    )
    todo_line_ids = fields.One2many(
        string="To Do Lines",
        comodel_name="wiz.stock.barcodes.read.todo",
        inverse_name="wiz_barcode_id",
    )
    todo_line_display_ids = fields.Many2many(
        comodel_name="wiz.stock.barcodes.read.todo",
        compute="_compute_todo_line_display_ids",
    )
    todo_line_id = fields.Many2one(comodel_name="wiz.stock.barcodes.read.todo")
    picking_mode = fields.Selection([("picking", "Picking mode")])
    pending_move_ids = fields.Many2many(
        comodel_name="wiz.stock.barcodes.read.todo",
        compute="_compute_pending_move_ids",
    )
    selected_pending_move_id = fields.Many2one(
        comodel_name="wiz.stock.barcodes.read.todo"
    )
    show_detailed_operations = fields.Boolean(
        related="option_group_id.show_detailed_operations", store=True
    )
    keep_screen_values = fields.Boolean(related="option_group_id.keep_screen_values")
    # Extended from stock_barcodes_read base model
    total_product_uom_qty = fields.Float(compute="_compute_total_product")
    total_product_qty_done = fields.Float(compute="_compute_total_product")
    # Technical fields to compute locations domain based on picking location
    picking_location_id = fields.Many2one(related="picking_id.location_id")
    picking_location_dest_id = fields.Many2one(related="picking_id.location_dest_id")
    company_id = fields.Many2one(related="picking_id.company_id")
    todo_line_is_extra_line = fields.Boolean(related="todo_line_id.is_extra_line")
    forced_todo_key = fields.Char()
    qty_available = fields.Float(compute="_compute_qty_available")
    partner_id = fields.Many2one("res.partner", related="picking_id.partner_id")
    partner_name = fields.Char(related="partner_id.name")
    picking_note = fields.Html(compute="_compute_picking_note")
    enable_add_product = fields.Boolean(compute="_compute_enable_add_product")

    def action_show_detailed_operations(self):
        self.show_detailed_operations = not self.show_detailed_operations

    @api.depends("picking_state")
    def _compute_enable_add_product(self):
        for rec in self:
            rec.enable_add_product = rec.picking_state != "done"

    @api.depends("picking_id.note")
    def _compute_picking_note(self):
        for rec in self:
            note = rec.picking_id.note
            rec.picking_note = False if is_html_empty(note) else note

    @api.depends("todo_line_id")
    def _compute_todo_line_display_ids(self):
        """Technical field to display only the first record in kanban view"""
        self.todo_line_display_ids = self.todo_line_id

    @api.depends("todo_line_ids", "picking_id.move_line_ids.qty_picked")
    def _compute_pending_move_ids(self):
        if self.option_group_id.show_pending_moves == "pending":
            self.pending_move_ids = self.todo_line_ids.filtered(
                lambda t: t.state == "pending"
                and any(
                    sm.barcode_backorder_action == "pending" for sm in t.stock_move_ids
                )
            )
        elif self.option_group_id.show_pending_moves == "all":
            self.pending_move_ids = self.todo_line_ids.filtered(
                lambda t: not t.is_extra_line
            )
        else:
            self.pending_move_ids = False

    @api.depends(
        "todo_line_ids", "todo_line_ids.qty_done", "picking_id.move_line_ids.qty_picked"
    )
    def _compute_move_line_ids(self):
        self.move_line_ids = self.picking_id.move_line_ids.filtered(
            "qty_picked"
        ).sorted(key=lambda sml: (sml.write_date, sml.create_date), reverse=True)

    @api.depends(
        "product_id",
        "product_uom_id",
        "picking_id.move_ids.product_uom_qty",
        "picking_id.move_ids.product_uom",
        "picking_id.move_line_ids.qty_picked",
        "picking_id.move_line_ids.product_uom_id",
    )
    def _compute_total_product(self):
        for rec in self:
            product_moves = rec.get_moves().filtered_domain(
                [
                    ("product_id", "=", rec.product_id.id),
                    ("state", "!=", "cancel"),
                ]
            )
            uom = rec.product_uom_id or rec.product_id.uom_id
            rec.total_product_uom_qty = sum(
                move.product_uom._compute_quantity(
                    move.product_uom_qty, uom, round=False
                )
                for move in product_moves
            )
            rec.total_product_qty_done = sum(
                line.product_uom_id._compute_quantity(line.qty_picked, uom, round=False)
                for line in product_moves.move_line_ids
            )

    @api.depends("location_id", "product_id", "lot_id", "owner_id")
    def _compute_qty_available(self):
        if not self.product_id or self.location_id.usage != "internal":
            self.qty_available = 0.0
            return
        domain_quant = [
            ("product_id", "=", self.product_id.id),
            ("location_id", "=", self.location_id.id),
            ("owner_id", "=", self.owner_id.id),
        ]
        if self.lot_id:
            domain_quant.append(("lot_id", "=", self.lot_id.id))
        # if self.package_id:
        #     domain_quant.append(('package_id', '=', self.package_id.id))
        [[quantity_sum]] = self.env["stock.quant"]._read_group(
            domain_quant, aggregates=["quantity:sum"]
        )
        self.qty_available = quantity_sum or 0.0
        # Unexpected done quantities must reduce qty_available
        if self.lot_id:
            done_move_lines = self.move_line_ids.filtered(
                lambda m: m.product_id == self.product_id and m.lot_id == self.lot_id
            )
        else:
            done_move_lines = self.move_line_ids.filtered(
                lambda m: m.product_id == self.product_id
            )
        for sml in done_move_lines.filtered_domain(
            [("owner_id", "=", self.owner_id.id)]
        ):
            over_done_qty = float_round(
                sml.product_uom_id._compute_quantity(
                    sml.qty_picked - sml.quantity, sml.product_id.uom_id, round=False
                ),
                precision_rounding=sml.product_id.uom_id.rounding,
            )
            if over_done_qty > 0.0:
                self.qty_available -= over_done_qty

    @api.depends("picking_id", "picking_type_code")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = "{} - {} - {}".format(
                _("Barcode reader"),
                rec.picking_id.name or rec.picking_type_code or "",
                self.env.user.name,
            )

    @api.onchange("picking_id")
    def onchange_picking_id(self):
        self.fill_pending_moves()
        self.determine_todo_action()

    def _get_guided_move_line(self, move):
        """Return the detailed operation where the user has to go for a move: the
        first pending one in the order of the removal strategy, as the default
        order of the lines is not the one they have been reserved in.
        """
        lines = move.move_line_ids.filtered(
            lambda ml: ml.barcode_scan_state == "pending"
            and float_compare(
                ml.qty_picked,
                ml.quantity,
                precision_rounding=ml.product_uom_id.rounding,
            )
            < 0
        )
        lines = lines or move.move_line_ids
        # Avoid searching quants when there is only one place to go
        if len(lines.location_id) <= 1:
            return lines[:1]
        quant_position = {}
        quants = self.env["stock.quant"]._gather(move.product_id, move.location_id)
        for position, quant in enumerate(quants):
            key = (quant.location_id, quant.lot_id, quant.package_id, quant.owner_id)
            quant_position.setdefault(key, position)
        return lines.sorted(
            lambda ml: quant_position.get(
                (ml.location_id, ml.lot_id, ml.package_id, ml.owner_id), len(quants)
            )
        )[:1]

    def get_sorted_move_lines(self, move_lines):
        location_field = self.option_group_id.location_field_to_sort
        if not location_field:
            if self.picking_id.picking_type_code in ["incoming", "internal"]:
                location_field = "location_dest_id"
            else:
                location_field = "location_id"
        if self.option_group_id.source_pending_moves == "move_line_ids":
            move_lines = move_lines.sorted(
                lambda sml: (
                    sml[location_field].posx,
                    sml[location_field].posy,
                    sml[location_field].posz,
                    sml[location_field].complete_name,
                )
            )
        else:
            # Stock moves
            locations = {
                sm: (self._get_guided_move_line(sm) or sm)[location_field]
                for sm in move_lines
            }
            move_lines = move_lines.sorted(
                lambda sm: (
                    locations[sm].posx,
                    locations[sm].posy,
                    locations[sm].posz,
                    locations[sm].complete_name,
                )
            )
        return move_lines

    def _get_stock_move_lines_todo(self):
        move_lines = self.picking_id.move_line_ids.filtered(
            lambda ml: (not ml.barcode_scan_state or ml.barcode_scan_state == "pending")
            and ml.qty_picked < ml.quantity
        )
        return move_lines

    def fill_pending_moves(self):
        self.fill_todo_records()

    def get_moves_or_move_lines(self):
        if self.option_group_id.source_pending_moves == "move_line_ids":
            return self.picking_id.move_line_ids.filtered(lambda ln: ln.move_id)
        else:
            return self.picking_id.move_ids

    def get_moves(self):
        return self.picking_id.move_ids

    def fill_todo_records(self):
        move_lines = self.get_sorted_move_lines(self.get_moves_or_move_lines())
        self.fill_records([move_lines])

    @api.model
    def _get_fields_filled_special(self):
        return [
            "location_id",
            "location_dest_id",
            "package_id",
            "result_package_id",
            "product_qty",
        ]

    def determine_todo_action(self, forced_todo_line=False):
        self.visible_force_done = self.env.context.get("visible_force_done", False)
        if not self.option_group_id.barcode_guided_mode == "guided":
            return False
        self.todo_line_id = (
            forced_todo_line
            or self.todo_line_ids.filtered(lambda t: t._origin.state == "pending")[:1]
        )
        self.todo_line_id._compute_qty_done()
        move_line = self.todo_line_id
        self.guided_location_id = move_line.location_id
        self.guided_location_dest_id = move_line.location_dest_id
        self.guided_product_id = move_line.product_id
        self.guided_lot_id = move_line.lot_id

        if self.option_group_id.get_option_value("location_id", "filled_default"):
            self.location_id = move_line.location_id
        elif self.option_group_id.get_option_value("location_id", "clean_after_done"):
            self.location_id = False
        if self.option_group_id.get_option_value("location_dest_id", "filled_default"):
            self.location_dest_id = move_line.location_dest_id
        elif self.option_group_id.get_option_value(
            "location_dest_id", "clean_after_done"
        ):
            self.location_dest_id = False
        if self.option_group_id.get_option_value("package_id", "filled_default"):
            self.package_id = move_line.package_id
        if not self.keep_result_package and self.option_group_id.get_option_value(
            "result_package_id", "filled_default"
        ):
            self.result_package_id = move_line.result_package_id
        if self.option_group_id.get_option_value("product_qty", "filled_default"):
            qty_picked = move_line.qty_done
            if move_line.is_stock_move_line_origin:
                pending_qty = move_line.product_qty_reserved - qty_picked
            else:
                pending_qty = move_line.product_uom_qty - qty_picked
            self.product_qty = pending_qty
            self.product_uom_id = move_line.uom_id
        else:
            if not self.visible_force_done:
                self.product_qty = 0.0
        # Try to fill data of any field defined in options
        processed_fields = self._get_fields_filled_special()
        for option in self.option_group_id.option_ids:
            if option.field_name in processed_fields:
                continue
            if option.filled_default and option.field_name in move_line._fields:
                # The todo line has no field for some options (e.g. lot_name,
                # used to create new serials on reception); skip filling those.
                self[option.field_name] = move_line[option.field_name]
            else:
                if (
                    not self.env.context.get("skip_clean_values", False)
                    and option.clean_after_done
                ):
                    self[option.field_name] = False
        self.update_fields_after_determine_todo(move_line)
        self.action_show_step()

    def update_fields_after_determine_todo(self, move_line):
        self.picking_product_qty = move_line.qty_done

    def refresh_todo_records(self):
        if not self.keep_screen_values or self.todo_line_id.state != "pending":
            if not self.env.context.get("skip_clean_values", False):
                self.action_clean_values()
            keep_vals = {}
        else:
            keep_vals = self._convert_to_write(self._cache)
        guided_location = self.todo_line_id.location_id
        self.fill_todo_records()
        if self.forced_todo_key:
            # pending_move_ids also lists done lines when show_pending_moves is
            # "all"; the next guided todo must only ever be a pending one, so a
            # finished group is not re-selected instead of advancing.
            self.todo_line_id = self.pending_move_ids.filtered(
                lambda ln: ln.state == "pending"
                and str(self._group_key(ln)) == self.forced_todo_key
            )[:1]
            self.selected_pending_move_id = self.todo_line_id
            self.determine_todo_action(self.todo_line_id)
        else:
            self.determine_todo_action()
        self.action_show_step()
        # The values read are not valid when the user has to go to another location
        if keep_vals and self.todo_line_id.location_id == guided_location:
            self.update_keep_values(keep_vals)

    def action_done(self):
        res = super().action_done()
        if res:
            move_dic = self.with_context(**self.env.context)._process_stock_move_line()
            if move_dic:
                if self.env.context.get("force_create_move"):
                    self.move_line_ids.barcode_scan_state = "done_forced"
                self.refresh_todo_records()
            return move_dic
        return res

    def update_keep_values(self, keep_vals):
        options = self.option_group_id.option_ids
        fields_to_keep = options.filtered(
            lambda op: self._fields[op.field_name].type != "float"
        ).mapped("field_name")
        self.update({f_name: keep_vals[f_name] for f_name in fields_to_keep})

    def action_manual_entry(self):
        result = super().action_manual_entry()
        if result:
            self.action_done()
        return result

    def _prepare_move_line_values(self, candidate_move, available_qty):
        """When we've got an out picking, the logical workflow is that
        the scanned location is the location we're getting the stock
        from"""
        picking = self.env.context.get("picking", self.picking_id)
        if not picking:
            raise ValidationError(
                _("You can not add extra moves if you have not set a picking")
            )
        # If we move all package units the result package is the same
        if (
            self.package_id
            and not self.result_package_id
            and sum(self.package_id.quant_ids.mapped("quantity"))
            <= (self.product_uom_id or self.product_id.uom_id)._compute_quantity(
                self.product_qty, self.product_id.uom_id, round=False
            )
        ):
            self.result_package_id = self.package_id
        location = self.location_id
        if candidate_move and self._is_default_incoming_source(picking):
            location = candidate_move.location_id
        # The destination is optional on the screen but required on the line
        location_dest = (
            self.location_dest_id
            or candidate_move.location_dest_id
            or picking.location_dest_id
        )
        vals = {
            "picking_id": picking.id,
            "move_id": candidate_move.id,
            "qty_picked": available_qty,
            "product_uom_id": (self.product_uom_id or self.product_id.uom_id).id,
            "product_id": self.product_id.id,
            "location_id": location.id,
            "location_dest_id": location_dest.id,
            "lot_id": self.lot_id.id,
            "lot_name": self.lot_name,
            "barcode_scan_state": "done_forced",
            "package_id": self.package_id.id,
            "result_package_id": self.result_package_id.id,
        }
        if self.owner_id:
            vals["owner_id"] = self.owner_id.id
        return vals

    def _states_move_allowed(self):
        move_states = ["assigned", "partially_available"]
        if self.confirmed_moves:
            move_states.append("confirmed")
        return move_states

    def _prepare_stock_moves_domain(self):
        domain = [
            ("product_id", "=", self.product_id.id),
            ("picking_id.picking_type_id.code", "=", self.picking_type_code),
            ("state", "in", self._states_move_allowed()),
        ]
        if self.picking_id:
            domain.append(("picking_id", "=", self.picking_id.id))
        return domain

    def _check_guided_restrictions(self):
        # Check restrictions in guided mode
        if self.option_group_id.barcode_guided_mode == "guided":
            if (
                self.option_group_id.get_option_value("product_id", "forced")
                and self.product_id != self.todo_line_id.product_id
            ):
                self._set_message_info("more_match", _("Wrong product"))
                return False
        return True

    def _is_default_incoming_source(self, picking):
        """Whether the source is just the one receptions are opened with, i.e. it
        was not chosen by the user."""
        return (
            self.picking_type_code == "incoming"
            and self.location_id == picking.location_id
        )

    def _match_line_source_location(self, line):
        """The moves of a reception can have another source than their picking:
        subcontracted products come from the subcontracting location while the
        picking keeps the vendor location."""
        return line.location_id == self.location_id or (
            self._is_default_incoming_source(line.picking_id)
            and line.location_id == line.move_id.location_id
        )

    def _get_candidate_stock_move_lines(self, moves_todo, sml_vals):
        # Without a destination on the screen the one planned on the line applies
        # (e.g. set by putaway), so the following units are added to the same line
        candidate_lines = moves_todo.mapped("move_line_ids").filtered(
            lambda line: (
                # l.picking_id == self.picking_id and
                self._match_line_source_location(line)
                and (
                    not self.location_dest_id
                    or line.location_dest_id == self.location_dest_id
                )
                and line.product_id == self.product_id
            )
        )
        # Try to reuse existing stock move lines updating locations
        if not candidate_lines:
            location_option = self.option_group_id.option_ids.filtered(
                lambda op: op.field_name == "location_id"
            )
            if not location_option.forced:
                candidate_lines = moves_todo.mapped("move_line_ids").filtered(
                    lambda line: (
                        line.location_dest_id == self.location_dest_id
                        and line.product_id == self.product_id
                        and line.location_id == self.picking_location_id
                    )
                )
                if candidate_lines and self.location_id:
                    sml_vals.update({"location_id": self.location_id.id})
        if not candidate_lines:
            location_dest_option = self.option_group_id.option_ids.filtered(
                lambda op: op.field_name == "location_dest_id"
            )
            if not location_dest_option.forced:
                # Redirect a line to the chosen destination. Besides lines still
                # routed to the picking's generic destination, a destination
                # explicitly chosen (scanned, i.e. different from the generic
                # one) also redirects a line already routed elsewhere by
                # putaway, so a scanned bin wins over the planned sub-location.
                chosen_dest = (
                    self.location_dest_id
                    and self.location_dest_id != self.picking_location_dest_id
                )
                # Units already read stay in their destination: a new line is
                # created for the chosen one instead
                candidate_lines = moves_todo.mapped("move_line_ids").filtered(
                    lambda line: (
                        not line.qty_picked
                        and self._match_line_source_location(line)
                        and line.product_id == self.product_id
                        and (
                            line.location_dest_id == self.picking_location_dest_id
                            or (
                                chosen_dest
                                and line.location_dest_id != self.location_dest_id
                            )
                        )
                    )
                )
                if candidate_lines and self.location_dest_id:
                    sml_vals.update({"location_dest_id": self.location_dest_id.id})
        if not candidate_lines and self.option_group_id.show_fixed_location_dest:
            # The move line was routed by putaway to a destination other than
            # the picking's generic one (a fixed sublocation). Reuse that line
            # and keep its planned destination instead of creating a duplicate
            # line at the generic picking destination. We never recompute the
            # putaway strategy: we read the destination already planned on the
            # move line.
            candidate_lines = moves_todo.mapped("move_line_ids").filtered(
                lambda line: (
                    self._match_line_source_location(line)
                    and line.product_id == self.product_id
                    and line.location_dest_id != self.picking_location_dest_id
                )
            )
        return candidate_lines

    def _get_candidate_line_domain(self):
        """To be extended for other modules"""
        domain = [("owner_id", "=", self.owner_id.id)]
        if self.env.user.has_group("stock.group_tracking_lot"):
            # Check if sml is created with complete content so we fill result package to
            # set the complete package
            if (
                len(self.package_id.quant_ids) == 1
                and float_compare(
                    self.package_id.quant_ids.quantity,
                    (self.product_uom_id or self.product_id.uom_id)._compute_quantity(
                        self.product_qty, self.product_id.uom_id, round=False
                    ),
                    precision_rounding=self.product_id.uom_id.rounding,
                )
                == 0
            ):
                self.result_package_id = self.package_id
            domain.extend(
                [
                    ("package_id", "=", self.package_id.id),
                    ("result_package_id", "=", self.result_package_id.id),
                ]
            )
        return domain

    def _process_stock_move_line(self):  # noqa: C901
        """
        Search assigned or confirmed stock moves from a picking operation type
        or a picking. If there is more than one picking with demand from
        scanned product the interface allow to select what picking to work.
        If only there is one picking the scan data is assigned to it.
        """
        StockMove = self.env["stock.move"]
        domain = self._prepare_stock_moves_domain()
        if self.option_group_id.barcode_guided_mode == "guided":
            moves_todo = self.todo_line_id.stock_move_ids
        elif self.picking_id:
            moves_todo = self.picking_id.move_ids.filtered(
                lambda sm: sm.product_id == self.product_id
                and sm.state not in ("cancel", "done")
            )
        else:
            moves_todo = StockMove.search(domain)
        sml_vals = {}
        candidate_lines = self._get_candidate_stock_move_lines(moves_todo, sml_vals)
        if self.lot_name and not self.lot_id:
            lines = candidate_lines.filtered(
                lambda line: (
                    line.lot_name == self.lot_name
                    and line.barcode_scan_state == "pending"
                )
            )
        else:
            lines = candidate_lines.filtered(
                lambda line: (
                    line.lot_id == self.lot_id and line.barcode_scan_state == "pending"
                )
            )
        # Check if exists lines with lot created if product has tracking serial
        if self.product_id.tracking == "serial":
            serial_lines = self.get_moves().move_line_ids.filtered(
                lambda sml: (
                    (self.lot_id and sml.lot_id == self.lot_id)
                    or (self.lot_name and sml.lot_name == self.lot_name)
                )
                and sml.qty_picked >= 1.0
            )
            if serial_lines:
                self.lot_name = False
                self.lot_id = False
                self._set_message_info("more_match", _("S/N Already in picking"))
                return False
        # For incoming pickings the lot is not filled so we try fill it with
        # the lot scanned
        if (
            not lines
            and self.picking_type_code == "incoming"
            and self.product_id.tracking != "none"
        ):
            if (
                self.option_group_id.create_lot
                and self.product_id.tracking == "serial"
                and candidate_lines.filtered(lambda ln: ln.lot_name == self.lot_name)
            ):
                self.lot_name = False
                self.lot_id = False
                self._set_message_info("more_match", _("S/N already created"))
                return False
            lines = candidate_lines.filtered(
                lambda line: (not line.lot_id and line.barcode_scan_state == "pending")
            )
            if lines:
                sml_vals.update({"lot_id": self.lot_id.id, "lot_name": self.lot_name})
        candidate_domain = self._get_candidate_line_domain()
        if candidate_domain:
            lines = lines.filtered_domain(candidate_domain)
        # Take into account all smls to get a line to update
        if not lines:
            if self.lot_name:
                lines = candidate_lines.filtered(
                    lambda ln: ln.lot_name == self.lot_name
                )
            else:
                lines = candidate_lines.filtered(lambda ln: ln.lot_id == self.lot_id)
            if candidate_domain:
                lines = lines.filtered_domain(candidate_domain)
        scan_uom = self.product_uom_id or self.product_id.uom_id
        available_qty = self.product_qty
        max_quantity = sum(
            sm.product_uom._compute_quantity(sm.product_uom_qty, scan_uom, round=False)
            for sm in moves_todo
        ) - sum(
            line.product_uom_id._compute_quantity(
                line.qty_picked, scan_uom, round=False
            )
            for line in moves_todo.move_line_ids
        )
        if (
            not self.option_group_id.code == "REL"
            and not self.env.context.get("force_create_move", False)
            and not self.env.context.get("manual_picking", False)
            and float_compare(
                available_qty,
                max_quantity,
                precision_rounding=scan_uom.rounding,
            )
            > 0
        ):
            self._set_message_info(
                "more_match", _("Quantities scanned are higher than necessary.")
            )
            self.visible_force_done = True
            self._set_focus_on_qty_input("product_qty")
            return False
        move_lines_dic = {}
        context = self.env.context
        for line in lines:
            # A single unit cannot be stored accurately as 0.08 dozen at the
            # standard quantity precision. Keep the reservation in reference
            # units so repeated scans never accumulate that rounding loss.
            if line.product_uom_id != line.product_id.uom_id:
                line.write(
                    {
                        "quantity": line.product_uom_id._compute_quantity(
                            line.quantity, line.product_id.uom_id, round=False
                        ),
                        "qty_picked": line.product_uom_id._compute_quantity(
                            line.qty_picked, line.product_id.uom_id, round=False
                        ),
                        "product_uom_id": line.product_id.uom_id.id,
                    }
                )
            if line.quantity and len(lines) > 1:
                assigned_qty = min(
                    line.product_uom_id._compute_quantity(
                        max(line.quantity - line.qty_picked, 0.0),
                        scan_uom,
                        round=False,
                    ),
                    available_qty,
                )
            else:
                assigned_qty = available_qty
                sibling_moves = moves_todo - line.move_id
                if any(
                    move.product_uom._compute_quantity(
                        move.product_uom_qty, scan_uom, round=False
                    )
                    > sum(
                        sml.product_uom_id._compute_quantity(
                            sml.qty_picked, scan_uom, round=False
                        )
                        for sml in move.move_line_ids
                    )
                    for move in sibling_moves
                ):
                    pending_qty = line.move_id.product_uom._compute_quantity(
                        line.move_id.product_uom_qty, scan_uom, round=False
                    ) - sum(
                        sml.product_uom_id._compute_quantity(
                            sml.qty_picked, scan_uom, round=False
                        )
                        for sml in line.move_id.move_line_ids
                    )
                    assigned_qty = min(max(pending_qty, 0.0), available_qty)
            line_qty = scan_uom._compute_quantity(
                assigned_qty, line.product_uom_id, round=False
            )
            # Not increase qty done if user reads a complete package
            if (
                self.result_package_id
                and self.package_id
                and self.result_package_id == self.package_id
            ):
                qty_done = line_qty
            elif context.get("no_increase_qty_done", False) and assigned_qty > 0:
                # Do not increase the quantity, if the quantity is > 0
                qty_done = line_qty
            else:
                qty_done = line.qty_picked + line_qty
            sml_vals.update(
                {
                    "qty_picked": qty_done,
                    # "quantity": qty_done,
                    "result_package_id": self.result_package_id.id,
                }
            )
            # Add or remove result_pselfackage_id
            package_qty_available = sum(
                self.package_id.quant_ids.filtered(
                    lambda q: q.lot_id == self.lot_id
                ).mapped("quantity")
            )
            if (
                line.product_uom_id._compute_quantity(
                    sml_vals["qty_picked"], self.product_id.uom_id, round=False
                )
                >= package_qty_available
            ):
                if not self.result_package_id:
                    sml_vals.update({"result_package_id": self.package_id.id})
            elif line.result_package_id == line.package_id:
                sml_vals.update({"result_package_id": False})
            self._update_stock_move_line(line, sml_vals)
            if line.qty_picked >= line.quantity:
                line.barcode_scan_state = "done"
            elif self.env.context.get("done_forced"):
                line.barcode_scan_state = "done_forced"
            available_qty -= assigned_qty
            if assigned_qty:
                move_lines_dic[line.id] = assigned_qty
            if (
                float_compare(
                    available_qty,
                    0.0,
                    precision_rounding=scan_uom.rounding,
                )
                < 1
            ):
                break
        if float_compare(available_qty, 0, precision_rounding=scan_uom.rounding) > 0:
            # Create an extra stock move line if this product has an
            # initial demand.
            # When the sml is created we need to link to a stock move but user can read
            # any other product in guided mode so we must ensure that the sm linked to
            # moves to do records have the same product. If not we search any sm linked
            # to the picking.
            moves_to_link = moves_todo.filtered(
                lambda mv: mv.product_id == self.product_id
            )
            # It's possible that there are more than on stock.move with the same product
            # and lot to assign read done, for example, a sale order with two lines with
            # the same product, one of their with a price to zero, in this case we have
            # two equals stock moves and we try to do a repartition between existing
            # stock move lines.
            stock_move_lines = self.env["stock.move.line"].browse()
            more_than_one_move = len(moves_to_link) > 1
            # Allocate reservations first, then the remaining unreserved demand.
            for move_to_link in moves_to_link:
                if more_than_one_move:
                    reserved_qty = sum(
                        line.product_uom_id._compute_quantity(
                            line.quantity, scan_uom, round=False
                        )
                        for line in move_to_link.move_line_ids
                    )
                    qty_picked = sum(
                        line.product_uom_id._compute_quantity(
                            line.qty_picked, scan_uom, round=False
                        )
                        for line in move_to_link.move_line_ids
                    )
                    assigned_qty = min(
                        max(reserved_qty - qty_picked, 0.0), available_qty
                    )
                else:
                    assigned_qty = available_qty
                if (
                    float_compare(
                        assigned_qty,
                        0,
                        precision_rounding=scan_uom.rounding,
                    )
                    > 0
                ):
                    stock_move_lines += self.create_new_stock_move_line(
                        move_to_link, assigned_qty
                    )
                    available_qty -= assigned_qty
                if (
                    float_compare(
                        available_qty,
                        0,
                        precision_rounding=scan_uom.rounding,
                    )
                    < 1
                ):
                    break
            if more_than_one_move:
                for move_to_link in moves_to_link:
                    demand_qty = move_to_link.product_uom._compute_quantity(
                        move_to_link.product_uom_qty, scan_uom, round=False
                    )
                    picked_qty = sum(
                        line.product_uom_id._compute_quantity(
                            line.qty_picked, scan_uom, round=False
                        )
                        for line in move_to_link.move_line_ids
                    )
                    assigned_qty = min(max(demand_qty - picked_qty, 0.0), available_qty)
                    if (
                        float_compare(
                            assigned_qty, 0, precision_rounding=scan_uom.rounding
                        )
                        > 0
                    ):
                        stock_move_lines += self.create_new_stock_move_line(
                            move_to_link, assigned_qty
                        )
                        available_qty -= assigned_qty
                    if (
                        float_compare(
                            available_qty, 0, precision_rounding=scan_uom.rounding
                        )
                        < 1
                    ):
                        break
            if (
                float_compare(available_qty, 0, precision_rounding=scan_uom.rounding)
                > 0
            ):
                # Real excess over the total demand: keep it on the first movement
                stock_move_lines += self.create_new_stock_move_line(
                    moves_to_link[:1], available_qty
                )
            move_to_link_in_todo_line = True
            if not moves_to_link:
                move_to_link_in_todo_line = False
            for sml in stock_move_lines:
                if not sml.move_id:
                    self.create_new_stock_move(sml)
                move_lines_dic[sml.id] = sml.qty_picked
            # Ensure that the state of stock_move linked to the sml read is assigned
            stock_move_lines.move_id.filtered(
                lambda sm: sm.state == "draft"
            ).state = "assigned"
            # When create new stock move lines and we are in guided mode we need
            # link this new lines to the todo line details
            # If user scan a product distinct of the todo line we need link to other
            # alternative move
            if self.option_group_id.source_pending_moves != "move_line_ids":
                if move_to_link_in_todo_line and self.todo_line_id:
                    todo_line = self.todo_line_id
                else:
                    todo_line = self.todo_line_ids.filtered(
                        lambda ln: ln.product_id == self.product_id
                    )
                todo_line.line_ids = [(4, sml.id) for sml in stock_move_lines]
        self.update_fields_after_process_stock(moves_todo)
        return move_lines_dic

    def _update_stock_move_line(self, line, sml_vals):
        """Update stock move line with values. Helper method to be inherited"""
        line.write(sml_vals)

    def create_new_stock_move_line(self, moves_todo, available_qty):
        """Create a new stock move line when a sml is not available
        for the wizard values.
        """
        return self.env["stock.move.line"].create(
            self._prepare_move_line_values(moves_todo[:1], available_qty)
        )

    def create_new_stock_move(self, sml):
        vals = {
            "name": _("New Move:") + sml.product_id.display_name,
            "product_uom": sml.product_uom_id.id,
            "product_uom_qty": sml.qty_picked,
            "state": "assigned",
            "additional": True,
            "product_id": sml.product_id.id,
            "location_id": sml.location_id.id,
            "location_dest_id": sml.location_dest_id.id,
            "picking_id": sml.picking_id.id,
        }
        new_move = self.env["stock.move"].create(vals)
        sml.move_id = new_move

    def update_fields_after_process_stock(self, moves):
        uom = self.product_uom_id or self.product_id.uom_id
        self.picking_product_qty = sum(
            move.product_uom._compute_quantity(move.quantity, uom, round=False)
            for move in moves
        )

    def check_done_conditions(self):
        res = super().check_done_conditions()
        if (
            not self.option_group_id.allow_not_demanded_product
            and self.product_id not in self.todo_line_ids.product_id
        ):
            self._set_message_info("not_found", _("Product not demanded"))
            return False
        if (
            self.picking_type_code != "incoming"
            and float_compare(
                (self.product_uom_id or self.product_id.uom_id)._compute_quantity(
                    self.product_qty, self.product_id.uom_id, round=False
                ),
                self.qty_available,
                precision_rounding=self.product_id.uom_id.rounding or 1,
            )
            > 0
            and not self.env.context.get("force_create_move", False)
            and not self.option_group_id.allow_negative_quant
        ):
            self._set_message_info(
                "more_match", _("Quantities not available in location")
            )
            if self.option_group_id.allow_negative_quant:
                self.visible_force_done = True
            # Set focus on product_qty input box
            self._set_focus_on_qty_input("product_qty")
            return False
        if self.picking_mode == "picking_batch":
            return res
        if not self.picking_id:
            self._set_message_info("info", _("No picking selected"))
            return False
        return res

    def get_lot_by_removal_strategy(self):
        pending_lines = self.get_moves().move_line_ids.filtered(
            lambda line: line.product_id == self.product_id
            and line.location_id == self.location_id
            and line.lot_id
            and line.quantity > line.qty_picked
            and (not self.package_id or line.package_id == self.package_id)
            and line.owner_id == self.owner_id
        )
        if pending_lines:
            self.lot_id = pending_lines[:1].lot_id
            return
        all_quants = self.env["stock.quant"]._gather(self.product_id, self.location_id)
        # _gather() can return a quant with nothing actually available (e.g. a
        # fully reserved one, or a leftover zero-quantity quant created as a
        # side effect of a previous reservation/unreservation cycle): such a
        # quant must never win the removal-strategy pick over one that really
        # has stock, regardless of how its in_date/id happen to sort.
        quants = first(
            all_quants.filtered(
                lambda q: q.available_quantity > 0
                and q.lot_id
                and (not self.package_id or q.package_id == self.package_id)
                and q.owner_id == self.owner_id
            )
        )
        # TODO: Perhaps update location_id from quant??
        self.lot_id = quants.lot_id

    def _fill_fields_from_lot_active(self):
        # Selecting an existing lot/package from stock is meaningless on a
        # reception, where new stock (and new lots) is received.
        if self.picking_type_code == "incoming":
            return False
        return super()._fill_fields_from_lot_active()

    def action_product_scaned_post(self, product):
        res = super().action_product_scaned_post(product)
        self._resolve_free_source_location(product)
        if self.auto_lot and self.picking_type_code != "incoming":
            self.get_lot_by_removal_strategy()
        return res

    def _resolve_free_source_location(self, product):
        """In free (non-guided) mode a plain product scan must pick the product
        from where it is reserved.

        The wizard source defaults to the picking's parent location, where a
        product reserved in a sub-location is not directly available, so the
        scan would fail with "not available in location". When the current
        source has no pending reserved move line for the scanned product, move
        it to the first pending reserved line of that product (sorted by
        location). This makes a plain product scan work regardless of order,
        lets multi-location reservations advance on their own, and respects a
        source that already holds a pending reserved line (e.g. a scanned bin).
        """
        if self.option_group_id.barcode_guided_mode == "guided":
            return
        if not self.picking_id or self.picking_type_code == "incoming":
            return
        pending = self.picking_id.move_line_ids.filtered(
            lambda ml: ml.product_id == product
            and ml.barcode_scan_state == "pending"
            and ml.location_id.usage == "internal"
        )
        if not pending or pending.filtered(
            lambda ml: ml.location_id == self.location_id
        ):
            return
        self.location_id = pending.sorted(key=lambda ml: ml.location_id.complete_name)[
            0
        ].location_id

    def _get_location_stock_field(self):
        if (
            "location_stock_field" not in self.env.context
            and self.picking_type_code == "incoming"
        ):
            return "location_dest_id"
        return super()._get_location_stock_field()

    def _is_location_stock_reversed(self):
        if "location_stock_reverse" not in self.env.context:
            # Receptions put stock away, so list first the locations that
            # would be emptied last.
            return self.picking_type_code == "incoming"
        return super()._is_location_stock_reversed()

    def _get_location_stock_parent_locations(self):
        if self._get_location_stock_field() == "location_dest_id":
            location = self.picking_location_dest_id
        else:
            location = self.picking_location_id
        return location or super()._get_location_stock_parent_locations()

    def _set_location_from_stock(self, field_name, location):
        res = super()._set_location_from_stock(field_name, location)
        if (
            field_name == "location_id"
            and self.auto_lot
            and self.product_id.tracking != "none"
        ):
            self.get_lot_by_removal_strategy()
        return res

    def action_assign_serial(self):
        move = self.env["stock.move"].search(self._prepare_stock_moves_domain())
        if len(move) > 1:
            smls = move.move_line_ids.filtered(
                lambda ln: ln.barcode_scan_state == "pending"
            )
            move = smls[:1].move_id
        if move:
            # stock.move.action_assign_serial() is broken in 18.0: the
            # stock.assign.serial wizard and its stock.act_assign_serial_numbers
            # action were removed from the core, which replaced them with the
            # generate_serials widget of the detailed operations dialog. Open
            # that dialog instead. The context marks lines getting a lot there
            # as scanned and links them to the pending card (see
            # stock.move.line._stock_barcodes_set_scanned_from_dialog).
            action = move.action_show_details()
            action["context"] = dict(
                action.get("context") or {},
                stock_barcodes_assign_serials=True,
                stock_barcodes_wiz_id=self.id,
            )
            return action
        raise ValidationError(_("No pending lines for this product"))

    def action_put_in_pack(self):
        for picking in self.mapped("picking_id"):
            picking.action_put_in_pack()

    def action_clean_values(self):
        res = super().action_clean_values()
        self.selected_pending_move_id = False
        self.visible_force_done = False
        # Hide Form Edit
        self.manual_entry = False
        self.send_bus_done(
            "stock_barcodes_scan",
            {
                "type": "stock_barcodes_edit_manual",
                "payload": {
                    "manual_entry": False,
                },
            },
        )
        return res

    def _option_required_hook(self, option_required):
        if (
            option_required.field_name == "location_dest_id"
            and self.option_group_id.use_location_dest_putaway
        ):
            self.location_dest_id = self.picking_id.location_dest_id.with_context(
                avoid_location_with_reserve=True
            )._get_putaway_strategy(
                self.product_id,
                quantity=self.product_qty,
                package=self.result_package_id,
                packaging=self.packaging_id,
            )
            return bool(self.location_dest_id)
        return super()._option_required_hook(option_required)

    def _get_group_key_record(self, line):
        """Todo records only copy some fields of the moves or move lines they
        group, so evaluate the key on their first source record instead. Extra
        todo lines have no source move line, so they keep using the todo."""
        if line._name != "wiz.stock.barcodes.read.todo":
            return line
        if self.option_group_id.source_pending_moves == "move_line_ids":
            source = line.line_ids[:1] if line else self.env["stock.move.line"]
        else:
            source = line.stock_move_ids[:1] if line else self.env["stock.move"]
        return source if source or not line else line

    def _group_key(self, line):
        line = self._get_group_key_record(line)
        group_key_for_todo_records = self.option_group_id.group_key_for_todo_records
        if group_key_for_todo_records:
            return safe_eval(group_key_for_todo_records, globals_dict={"object": line})
        if self.option_group_id.source_pending_moves == "move_line_ids":
            return (
                line.location_id.id,
                line.product_id.id,
                line.lot_id.id,
                line.package_id.id,
            )
        else:
            return (line.location_id.id, line.product_id.id)

    def _get_location_domain_for_quant_search(self):
        if self.picking_id:
            return [("location_id", "child_of", self.picking_id.location_id.ids)]
        return super()._get_location_domain_for_quant_search()

    def _get_pickings_for_lot_search(self):
        """Pickings whose source stock decides which lots can be read."""
        return self.picking_id

    def _lot_search_requires_stock(self):
        """Only lots with stock in the source can be taken from an operation
        that takes goods out of internal locations. Several products can share
        a lot name (e.g. a manufacturing order that relabels a product keeping
        its serial number), and the consumed lot must not hide the one that
        is on the shelf.
        """
        pickings = self._get_pickings_for_lot_search()
        return (
            bool(pickings)
            and not self.option_group_id.allow_negative_quant
            and all(
                picking.location_id.usage == "internal"
                and not picking.picking_type_id.use_create_lots
                for picking in pickings
            )
        )

    def _prepare_lot_domain(self):
        domain = super()._prepare_lot_domain()
        if self._lot_search_requires_stock():
            domain.append(
                (
                    "quant_ids",
                    "any",
                    [
                        ("quantity", ">", 0.0),
                        *self._get_location_domain_for_quant_search(),
                    ],
                )
            )
        return domain

    def _get_all_products_quantities_in_package(self, package):
        res = {}
        # TODO: Check if domain is applied and we must recover _get_contained_quants
        for quant in package.quant_ids:
            if quant.product_id not in res:
                res[quant.product_id] = 0
            res[quant.product_id] += quant.quantity
        return res

    def _prepare_fill_record_values(self, line, position):
        vals = {
            "wiz_barcode_id": self.id,
            "product_id": line.product_id.id,
            "name": "To do action",
            "position_index": position,
            "picking_code": line.picking_code,
        }
        if line._name == "stock.move.line":
            package_product_dic = self._get_all_products_quantities_in_package(
                line.package_id
            )
            vals.update(
                {
                    "location_id": line.location_id.id,
                    "location_dest_id": line.location_dest_id.id,
                    "lot_id": line.lot_id.id,
                    "package_id": line.package_id.id,
                    "result_package_id": line.result_package_id.id,
                    "uom_id": line.product_id.uom_id.id,
                    "line_ids": [(6, 0, line.ids)],
                    "stock_move_ids": [(6, 0, line.move_id.ids)],
                    "package_product_qty": package_product_dic
                    and package_product_dic[line.product_id]
                    or 0.0,
                    "is_stock_move_line_origin": True,
                }
            )
        else:
            guided_line = self._get_guided_move_line(line) or line
            vals.update(
                {
                    "location_id": guided_line.location_id.id,
                    "location_dest_id": guided_line.location_dest_id.id,
                    "uom_id": line.product_id.uom_id.id,
                    "line_ids": [(6, 0, line.move_line_ids.ids)],
                    "stock_move_ids": [(6, 0, line.ids)],
                    "is_stock_move_line_origin": False,
                }
            )
        return vals

    def _update_fill_record_values(self, line, vals):
        if vals["is_stock_move_line_origin"]:
            vals["line_ids"][0][2].append(line.id)
            vals["stock_move_ids"][0][2].append(line.move_id.id)
            if line.lot_id and line.lot_id.id != vals.get("lot_id", False):
                vals["lot_id"] = False
        else:
            vals["line_ids"][0][2].extend(line.move_line_ids.ids)
            vals["stock_move_ids"][0][2].extend(line.ids)
        return vals

    @api.model
    def fill_records(self, lines_list):
        """
        :param lines_list: browse list
        :return:
        """
        self.forced_todo_key = str(
            self._group_key(self.todo_line_id or self.selected_pending_move_id)
        )
        self.todo_line_ids.unlink()
        self.todo_line_id = False
        # self.position_index = 0
        todo_vals = OrderedDict()
        position = 0
        move_qty_dic = defaultdict(float)
        is_stock_move_line_origin = lines_list[0]._name == "stock.move.line"
        for lines in lines_list:
            for line in lines:
                key = self._group_key(line)
                if key not in todo_vals:
                    todo_vals[key] = self._prepare_fill_record_values(line, position)
                    position += 1
                else:
                    todo_vals[key] = self._update_fill_record_values(
                        line, todo_vals[key]
                    )
                # Max between the reserved and picked..
                move = line.move_id if is_stock_move_line_origin else line
                line_uom = (
                    line.product_uom_id
                    if is_stock_move_line_origin
                    else line.product_uom
                )
                move_qty_dic[move] += line_uom._compute_quantity(
                    max(line.quantity, line.qty_picked), move.product_uom, round=False
                )
        if is_stock_move_line_origin and self.picking_type_code != "incoming":
            for move in self.get_moves():
                qty = move_qty_dic[move]
                if (
                    move.barcode_backorder_action == "pending"
                    and move.product_uom_qty > qty
                ):
                    vals = self._prepare_fill_record_values(move, position)
                    vals.update(
                        {
                            "product_uom_qty": move.product_uom._compute_quantity(
                                move.product_uom_qty - qty,
                                move.product_id.uom_id,
                                round=False,
                            ),
                            "product_qty_reserved": 0.0,
                            "line_ids": False,
                            "is_extra_line": True,
                        }
                    )
                    todo_vals[
                        (
                            move,
                            "M",
                        )
                    ] = vals
                    position += 1
        self.todo_line_ids = self.env["wiz.stock.barcodes.read.todo"].create(
            list(todo_vals.values())
        )

    def action_open_picking(self):
        return self.picking_id.with_context(
            control_panel_hidden=False
        ).get_formview_action()

    def get_action_after_validate(self):
        if self.env.context.get("stock_barcodes_back_to_previous_screen"):
            # The scanner was opened from another screen (the transfer form or
            # list): go back to it instead of stacking the operations list.
            return {
                "type": "ir.actions.client",
                "tag": "stock_barcodes_back_to_previous_screen",
            }
        action = self.with_context(
            operations_mode=True
        ).picking_id.picking_type_id.get_action_picking_tree_ready()
        return action

    def _get_picking_to_validate(self):
        """Inject context action to redirect it after validate picking in barcodes
        environment.
        The stock_barcodes_read_picking_id key allows to know when a picking has been
        validated from stock barcodes interface.
        """
        return self.picking_id.with_context(
            stock_barcodes_read_picking_id=self.id,
        )

    def action_validate_picking(self):
        picking = self._get_picking_to_validate()
        return picking.with_context(
            stock_barcodes_read_picking_id=self.id
        ).button_validate()

    def _get_moves_from_product_domain(self):
        return [
            ("picking_code", "=", self.picking_type_code),
            ("state", "in", ["assigned", "partially_available"]),
            ("product_id", "=", self.product_id.id),
        ]

    def get_picking_from_product(self):
        moves = self.env["stock.move"].search(self._get_moves_from_product_domain())
        pickings = moves.picking_id
        return pickings

    def action_picking_from_product(self):
        if (
            not self.picking_id
            and self.option_group_id.search_picking_from_product
            and self.product_id
        ):
            pickings = self.get_picking_from_product()
            if not pickings:
                return False
            if self.option_group_id.search_picking_from_product == "first":
                self.picking_id = pickings[:1]
            elif self.option_group_id.search_picking_from_product == "last":
                self.picking_id = pickings[-1:]
            self.picking_mode = "picking"
            self.res_model_id = self.env.ref("stock.model_stock_picking").id
            self.res_id = self.picking_id.id
            # The wizard still holds the default locations of where it was opened
            # (the operation type or another picking of a batch). Take the ones of
            # the found picking, as when the wizard is opened from it; otherwise
            # they are read as chosen by the user and overwrite the move lines.
            picking_vals = self.picking_id._prepare_barcode_wiz_vals(
                self.option_group_id
            )
            self.update(
                {
                    field_name: picking_vals[field_name]
                    for field_name in ("location_id", "location_dest_id")
                    if field_name in picking_vals
                }
            )
            return self.picking_id.action_barcode_scan(wiz=self)
        else:
            return False

    def process_barcode(self, barcode):
        res = super().process_barcode(barcode)
        if not res:
            action = self.action_picking_from_product()
            if action:
                return action
        return res

    def action_confirm(self):
        action = self.action_picking_from_product()
        res = super().action_confirm()
        if res and action:
            return action
        return res
