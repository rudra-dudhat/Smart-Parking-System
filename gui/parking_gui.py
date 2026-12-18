import tkinter as tk
from datetime import datetime, timedelta
from tkinter import messagebox, ttk

import parking
import schedule

CELL_W, CELL_H = 72, 60
MARGIN_LEFT, MARGIN_TOP = 84, 16
AISLE = 26
LEGEND_HEIGHT = 46

COLOR_AVAILABLE = "#c8e6c9"
COLOR_OCCUPIED = "#cfcfcf"
COLOR_MINE = "#bbdefb"
COLOR_BEST = "#ffd54f"
COLOR_ALT = "#fff59d"
COLOR_EV = "#1565c0"
COLOR_ACCESSIBLE = "#ef6c00"

SHORT_TYPE = {"Motorcycle": "Moto", "Hatchback": "Hatch", "Sedan": "Sedan", "SUV": "SUV"}


def format_score(score):
    return f"{score:.1f} / 100"


def format_reasons(reasons):
    return "\n".join(f"\u2022 {reason}" for reason in reasons)


def yes_no(value):
    return "Yes" if value else "-"


def format_comparison(comparison):
    base, fuzzy = comparison["baseline"], comparison["fuzzy"]
    if base is None:
        return comparison["explanation"]
    if comparison["same"]:
        return (f"Both methods pick {fuzzy['slot_id']} (score {fuzzy['score']:.1f}).\n"
                f"The nearest valid slot is also the best-scoring one.")

    def describe(label, slot):
        return (f"{label}: {slot['slot_id']} ({slot['distance']:g} m, "
                f"{slot['congestion']:g}% congestion, score {slot['score']:.1f})")

    return (f"{describe('Nearest', base)}\n{describe('Fuzzy', fuzzy)}\n"
            f"Fuzzy weighs distance, duration and congestion together. It is not always better.")


def slot_style(state, slot_id, recommended_id, alternative_ids):
    if state["occupied"] and state["mine"]:
        return {"fill": COLOR_MINE, "outline": "#1565c0", "width": 3, "text": "#0d47a1"}
    if state["occupied"]:
        return {"fill": COLOR_OCCUPIED, "outline": "#757575", "width": 1, "text": "#616161"}
    if slot_id == recommended_id:
        return {"fill": COLOR_BEST, "outline": "#d50000", "width": 4, "text": "#000000"}
    if slot_id in alternative_ids:
        return {"fill": COLOR_ALT, "outline": "#f9a825", "width": 2, "text": "#000000"}
    return {"fill": COLOR_AVAILABLE, "outline": "#2e7d32", "width": 1, "text": "#000000"}


def slot_lines(slot, state, view, is_best):
    slot_id = slot["slot_id"]
    if state["occupied"]:
        until = schedule.format_short(state["until"], view)
        who = f"You ({SHORT_TYPE[state['vehicle']]})" if state["mine"] and state["vehicle"] in SHORT_TYPE \
            else ("You" if state["mine"] else "Other car")
        return slot_id, f"until {until}", who
    first = f"\u2605 {slot_id}" if is_best else slot_id
    second = "BEST" if is_best else SHORT_TYPE[slot["vehicle_type_supported"]]
    if state["next_start"] is not None:
        third = f"free till {schedule.format_short(state['next_start'], view)}"
    else:
        third = SHORT_TYPE[slot["vehicle_type_supported"]] if is_best else ""
    return first, second, third


def booking_text(booking, reference):
    start = schedule.format_time(booking["start"], reference)
    end = schedule.format_time(booking["end"], reference)
    owner = "you" if booking["mine"] else booking["vehicle"]
    return f"{start}-{end} ({owner})"


def slot_details(slot, bookings, state, view, score=None):
    parts = [f"Slot {slot['slot_id']}", f"supports up to {slot['vehicle_type_supported']}"]
    if state["occupied"]:
        who = "you" if state["mine"] else "another car"
        parts.append(f"OCCUPIED by {who} until {schedule.format_time(state['until'], view)}")
    else:
        parts.append("free")
    if bookings:
        parts.append("bookings: " + ", ".join(booking_text(b, view) for b in bookings))
    parts += [f"EV: {'yes' if slot['ev_available'] else 'no'}",
              f"accessible: {'yes' if slot['accessible'] else 'no'}",
              f"distance {slot['distance']:g} m", f"congestion {slot['congestion']:g}%"]
    if score is not None:
        parts.append(f"score {score:.1f}")
    return " | ".join(parts)


class ParkingApp:
    def __init__(self, root):
        self.root = root
        self.slots = []
        self.bookings = {}
        self.offset = timedelta(0)
        self.view_time = None
        self.request = None
        self.scores = {}
        self.recommended_id = None
        self.alternative_ids = ()
        self.clicked_id = None
        self.after_id = None
        self.last_minute = None

        root.title("Smart Parking Slot Allocation")
        root.geometry("1250x800")
        root.minsize(1210, 780)
        root.report_callback_exception = self.on_unexpected_error
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.vehicle_var = tk.StringVar(value="Sedan")
        self.duration_var = tk.StringVar(value="2")
        self.ev_var = tk.StringVar(value="No")
        self.access_var = tk.StringVar(value="No")
        self.day_var = tk.StringVar(value="Today")
        self.arrival_var = tk.StringVar(value="")
        self.skip_var = tk.StringVar(value="30")
        self.clock_var = tk.StringVar(value="")
        self.slot_var = tk.StringVar(value="-")
        self.score_var = tk.StringVar(value="-")
        self.status_var = tk.StringVar(value="")

        self.build_layout()
        self.load_data()
        root.bind("<Return>", lambda event: self.on_find())
        self.tick()

    def now(self):
        return schedule.floor_minute(datetime.now() + self.offset)

    def view(self):
        return self.view_time if self.view_time is not None else self.now()

    def build_layout(self):
        style = ttk.Style()
        style.configure("Title.TLabel", font=("Helvetica", 15, "bold"))
        style.configure("Big.TLabel", font=("Helvetica", 18, "bold"))
        style.configure("Clock.TLabel", font=("Helvetica", 12, "bold"))
        style.configure("Find.TButton", font=("Helvetica", 11, "bold"), padding=8)

        ttk.Label(self.root, text="SMART PARKING SLOT ALLOCATION  (Fuzzy Logic)",
                  style="Title.TLabel").grid(row=0, column=0, columnspan=2, pady=(10, 6))

        left = ttk.Frame(self.root, padding=(10, 0))
        left.grid(row=1, column=0, sticky="ns")
        right = ttk.Frame(self.root, padding=(0, 0, 10, 0))
        right.grid(row=1, column=1, sticky="nsew")
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(1, weight=1)

        self.build_form(left)
        self.build_clock(left)
        self.build_recommendation(left)
        self.build_canvas(right)
        self.build_comparison(right)
        self.build_table(right)

        self.status_label = ttk.Label(self.root, textvariable=self.status_var, anchor="w",
                                      padding=(10, 4), wraplength=1200)
        self.status_label.grid(row=2, column=0, columnspan=2, sticky="ew")

    def build_form(self, parent):
        box = ttk.LabelFrame(parent, text=" Parking Request ", padding=10)
        box.pack(fill="x", pady=(0, 6))

        ttk.Label(box, text="Vehicle Type:").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Combobox(box, textvariable=self.vehicle_var, values=parking.VEHICLE_TYPES,
                     state="readonly", width=14).grid(row=0, column=1, sticky="w", pady=3)

        ttk.Label(box, text="Parking Duration:").grid(row=1, column=0, sticky="w", pady=3)
        duration_row = ttk.Frame(box)
        duration_row.grid(row=1, column=1, sticky="w", pady=3)
        ttk.Entry(duration_row, textvariable=self.duration_var, width=8).pack(side="left")
        ttk.Label(duration_row, text=" hours").pack(side="left")

        self.add_yes_no(box, 2, "EV Requirement:", self.ev_var)
        self.add_yes_no(box, 3, "Accessibility:", self.access_var)

        ttk.Label(box, text="Arrival:").grid(row=4, column=0, sticky="w", pady=3)
        arrival_row = ttk.Frame(box)
        arrival_row.grid(row=4, column=1, sticky="w", pady=3)
        ttk.Combobox(arrival_row, textvariable=self.day_var, values=schedule.DAY_CHOICES,
                     state="readonly", width=9).pack(side="left")
        ttk.Entry(arrival_row, textvariable=self.arrival_var, width=7).pack(side="left", padx=(6, 0))
        ttk.Label(box, text="Time in 24-hour HH:MM (empty = now)", foreground="#616161").grid(
            row=5, column=0, columnspan=2, sticky="w")

        self.find_button = ttk.Button(box, text="FIND PARKING SLOT", style="Find.TButton",
                                      command=self.on_find)
        self.find_button.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(8, 4))

        self.book_button = ttk.Button(box, text="BOOK SELECTED SLOT", command=self.on_book)
        self.book_button.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        buttons = ttk.Frame(box)
        buttons.grid(row=8, column=0, columnspan=2, sticky="ew")
        buttons.columnconfigure((0, 1), weight=1)
        self.release_button = ttk.Button(buttons, text="Release", command=self.on_release)
        self.release_button.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self.reset_button = ttk.Button(buttons, text="Reset", command=self.on_reset)
        self.reset_button.grid(row=0, column=1, sticky="ew", padx=(3, 0))
        self.book_button.state(["disabled"])

    @staticmethod
    def add_yes_no(parent, row, label, variable):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=1, sticky="w", pady=3)
        ttk.Radiobutton(frame, text="Yes", value="Yes", variable=variable).pack(side="left")
        ttk.Radiobutton(frame, text="No", value="No", variable=variable).pack(side="left", padx=(8, 0))

    def build_clock(self, parent):
        box = ttk.LabelFrame(parent, text=" Parking Clock ", padding=8)
        box.pack(fill="x", pady=(0, 6))
        ttk.Label(box, textvariable=self.clock_var, style="Clock.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(box, text="Skip ahead:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(box, textvariable=self.skip_var, width=6).grid(row=1, column=1, pady=(6, 0), padx=4)
        self.skip_button = ttk.Button(box, text="minutes \u25B6", command=self.on_skip)
        self.skip_button.grid(row=1, column=2, pady=(6, 0), sticky="w")

    def build_recommendation(self, parent):
        box = ttk.LabelFrame(parent, text=" Recommendation ", padding=8)
        box.pack(fill="both", expand=True)

        ttk.Label(box, text="Recommended Slot:").grid(row=0, column=0, sticky="w")
        ttk.Label(box, textvariable=self.slot_var, style="Big.TLabel").grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(box, text="Suitability Score:").grid(row=1, column=0, sticky="w")
        ttk.Label(box, textvariable=self.score_var, font=("Helvetica", 12, "bold")).grid(
            row=1, column=1, sticky="w", padx=8)

        ttk.Label(box, text="Reason:", font=("Helvetica", 10, "bold")).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.reasons_label = ttk.Label(box, text="", wraplength=300, justify="left")
        self.reasons_label.grid(row=3, column=0, columnspan=2, sticky="w")

        self.compare_label = ttk.Label(self.root)

    def build_canvas(self, parent):
        self.layout_box = ttk.LabelFrame(parent, text=" Parking Layout ", padding=6)
        self.layout_box.pack(fill="x")
        self.canvas = tk.Canvas(self.layout_box, width=200, height=200, bg="#fafafa",
                                highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<Button-1>", self.on_canvas_click)

    def build_comparison(self, parent):
        box = ttk.LabelFrame(parent, text=" Nearest Slot vs Fuzzy Choice ", padding=6)
        box.pack(side="bottom", fill="x", pady=(6, 0))
        self.compare_label = ttk.Label(box, text="", wraplength=820, justify="left")
        self.compare_label.pack(anchor="w")

    def build_table(self, parent):
        box = ttk.LabelFrame(parent, text=" Ranking of Valid Slots (select a row, then press Book) ",
                             padding=6)
        box.pack(fill="both", expand=True, pady=(6, 0))
        columns = ("rank", "slot", "score", "distance", "congestion", "ev", "accessible")
        headings = ("Rank", "Slot", "Score", "Distance (m)", "Cong. (%)", "EV", "Accessible")
        self.table = ttk.Treeview(box, columns=columns, show="headings", height=5,
                                  selectmode="browse")
        for name, heading in zip(columns, headings):
            self.table.heading(name, text=heading)
            self.table.column(name, width=85, anchor="center")
        self.table.tag_configure("best", background="#fff3b0")
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def action_buttons(self):
        return (self.find_button, self.release_button, self.skip_button)

    def load_data(self):
        try:
            self.slots = parking.load_slots()
        except ValueError as error:
            self.slots = []
            self.bookings = {}
            for button in self.action_buttons() + (self.book_button,):
                button.state(["disabled"])
            self.show_error(f"Could not load parking data: {error}", popup=True)
            self.draw_layout()
            return
        self.bookings = schedule.initial_bookings(self.slots, self.now())
        for button in self.action_buttons():
            button.state(["!disabled"])
        self.draw_layout()
        self.set_status(f"Loaded {len(self.slots)} simulated parking slots. Fill in the request "
                        f"and press FIND PARKING SLOT.")

    def refresh_clock(self):
        now = self.now()
        offset_minutes = int(self.offset.total_seconds() // 60)
        text = f"Current time: {schedule.format_time(now, datetime.now())}"
        if offset_minutes:
            text += f"   (simulated, +{offset_minutes} min)"
        self.clock_var.set(text)
        return now

    def tick(self):
        try:
            now = self.refresh_clock()
            if now != self.last_minute:
                self.last_minute = now
                schedule.prune_finished(self.bookings, now)
                if self.view_time is None:
                    self.draw_layout()
        finally:
            self.after_id = self.root.after(1000, self.tick)

    def on_close(self):
        if self.after_id is not None:
            self.root.after_cancel(self.after_id)
        self.root.destroy()

    def on_find(self):
        if not self.slots:
            return
        try:
            now = self.now()
            request = parking.validate_request(
                self.vehicle_var.get(), self.duration_var.get(), self.ev_var.get() == "Yes",
                self.access_var.get() == "Yes", self.arrival_var.get(), self.day_var.get(), now)
            result = parking.recommend(self.slots, request, self.bookings)
            comparison = parking.compare_methods(self.slots, request, self.bookings, result)
        except ValueError as error:
            self.clear_results()
            self.show_error(str(error), popup=True)
            return
        self.show_result(request, result, comparison)

    def selected_slot_id(self):
        selection = self.table.selection()
        if not selection:
            return None
        return str(self.table.item(selection[0], "values")[1])

    def on_book(self):
        slot_id = self.selected_slot_id()
        if self.request is None or slot_id is None:
            self.show_error("Search first, then select a slot in the ranking table.", popup=True)
            return
        try:
            booking = parking.book_slot(self.slots, self.bookings, self.request, slot_id, self.now())
        except ValueError as error:
            self.clear_results()
            self.show_error(str(error), popup=True)
            return
        request = self.request
        self.clear_results()
        self.view_time = booking["start"] if booking["start"] > self.now() else None
        self.draw_layout()
        window = f"{schedule.format_time(booking['start'], self.now())} - " \
                 f"{schedule.format_time(booking['end'], self.now())}"
        self.slot_var.set(slot_id)
        self.score_var.set("Booked")
        self.reasons_label.configure(text=f"Your {request['vehicle_type']} is booked for {window}.\n"
                                          f"The slot becomes free again automatically after that.")
        self.set_status(f"Booked slot {slot_id} for {window}.")

    def on_release(self):
        slot_id = self.clicked_id
        if slot_id is None:
            self.show_error("Click your booked slot in the parking layout first, then press Release.",
                            popup=True)
            return
        try:
            booking = schedule.release_booking(self.bookings, slot_id, self.now())
        except ValueError as error:
            self.show_error(str(error), popup=True)
            return
        self.clear_results()
        self.draw_layout()
        self.set_status(f"Released slot {slot_id} (your booking "
                        f"{schedule.format_time(booking['start'], self.now())} - "
                        f"{schedule.format_time(booking['end'], self.now())}).")

    def on_skip(self):
        try:
            minutes = schedule.parse_skip_minutes(self.skip_var.get())
        except ValueError as error:
            self.show_error(str(error), popup=True)
            return
        self.offset += timedelta(minutes=minutes)
        now = self.now()
        schedule.prune_finished(self.bookings, now)
        self.last_minute = now
        self.refresh_clock()
        self.clear_results()
        self.set_status(f"Clock moved forward {minutes} minutes. It is now {now:%H:%M}; "
                        f"finished parking sessions are free again.")

    def on_reset(self):
        self.vehicle_var.set("Sedan")
        self.duration_var.set("2")
        self.ev_var.set("No")
        self.access_var.set("No")
        self.day_var.set("Today")
        self.arrival_var.set("")
        self.skip_var.set("30")
        self.offset = timedelta(0)
        self.last_minute = None
        self.clicked_id = None
        self.refresh_clock()
        self.clear_results()
        self.load_data()

    def on_unexpected_error(self, exc_type, exc_value, exc_tb):
        self.show_error(f"Unexpected error: {exc_value}", popup=True)

    def set_status(self, text, error=False):
        self.status_var.set(text)
        self.status_label.configure(foreground="#c62828" if error else "#212121")

    def show_error(self, message, popup=False):
        self.set_status(f"Error: {message}", error=True)
        if popup:
            messagebox.showerror("Smart Parking", message)

    def clear_results(self):
        self.slot_var.set("-")
        self.score_var.set("-")
        self.reasons_label.configure(text="")
        self.compare_label.configure(text="")
        self.table.delete(*self.table.get_children())
        self.book_button.state(["disabled"])
        self.scores = {}
        self.request = None
        self.recommended_id = None
        self.alternative_ids = ()
        self.view_time = None
        self.draw_layout()

    def show_result(self, request, result, comparison):
        self.clear_results()
        arrival, leave = request["arrival"], request["leave"]
        window = f"{schedule.format_time(arrival, request['now'])} - " \
                 f"{schedule.format_time(leave, request['now'])}"
        if result["best"] is None:
            self.slot_var.set("None")
            self.reasons_label.configure(text=result["message"])
            self.compare_label.configure(text=format_comparison(comparison))
            self.set_status(f"No suitable slot for {window}: {result['message']}")
            return

        best = result["best"]
        self.request = request
        self.slot_var.set(best["slot_id"])
        self.score_var.set(format_score(best["score"]))
        self.reasons_label.configure(text=format_reasons(result["reasons"]))
        self.compare_label.configure(text=format_comparison(comparison))

        for rank, item in enumerate(result["ranked"], start=1):
            self.table.insert("", "end", iid=item["slot_id"], tags=("best",) if rank == 1 else (),
                              values=(rank, item["slot_id"], f"{item['score']:.1f}",
                                      f"{item['distance']:g}", f"{item['congestion']:g}",
                                      yes_no(item["ev_available"]), yes_no(item["accessible"])))
        self.table.selection_set(best["slot_id"])
        self.book_button.state(["!disabled"])

        self.scores = {item["slot_id"]: item["score"] for item in result["ranked"]}
        self.recommended_id = best["slot_id"]
        self.alternative_ids = tuple(item["slot_id"] for item in result["ranked"][1:3])
        self.view_time = arrival if arrival > request["now"] else None
        self.draw_layout()
        self.set_status(f"Recommended {best['slot_id']} ({format_score(best['score'])}) for {window}. "
                        f"{result['valid_count']} valid slots, {len(result['rejected'])} rejected. "
                        f"Press BOOK SELECTED SLOT to occupy it.")

    def slot_origin(self, slot):
        x = MARGIN_LEFT + (slot["column"] - 1) * CELL_W
        y = MARGIN_TOP + (slot["row"] - 1) * CELL_H + ((slot["row"] - 1) // 2) * AISLE
        return x, y

    def draw_layout(self):
        canvas = self.canvas
        canvas.delete("all")
        if not self.slots:
            self.layout_box.configure(text=" Parking Layout ")
            canvas.configure(width=600, height=120)
            canvas.create_text(300, 60, text="No parking data loaded", fill="#c62828",
                               font=("Helvetica", 14, "bold"))
            return

        view = self.view()
        if self.view_time is None:
            self.layout_box.configure(text=f" Parking Layout - now ({view:%H:%M}) ")
        else:
            self.layout_box.configure(
                text=f" Parking Layout - at your arrival time ({schedule.format_time(view, self.now())}) ")

        rows = max(s["row"] for s in self.slots)
        columns = max(s["column"] for s in self.slots)
        width = MARGIN_LEFT + columns * CELL_W + 16
        height = MARGIN_TOP + rows * CELL_H + ((rows - 1) // 2) * AISLE + LEGEND_HEIGHT + 10
        canvas.configure(width=width, height=height)

        self.draw_entrance(rows)
        for slot in self.slots:
            self.draw_slot(slot, view)
        self.draw_legend(height - LEGEND_HEIGHT)

    def draw_entrance(self, rows):
        bottom = MARGIN_TOP + rows * CELL_H + ((rows - 1) // 2) * AISLE
        self.canvas.create_rectangle(6, MARGIN_TOP, 46, bottom, fill="#37474f", outline="")
        self.canvas.create_text(26, (MARGIN_TOP + bottom) / 2, text="ENTRANCE\n0 m \u2192",
                                fill="white", angle=90, font=("Helvetica", 9, "bold"))

    def draw_slot(self, slot, view):
        canvas = self.canvas
        state = schedule.slot_status(self.bookings, slot["slot_id"], view)
        style = slot_style(state, slot["slot_id"], self.recommended_id, self.alternative_ids)
        first, second, third = slot_lines(slot, state, view, slot["slot_id"] == self.recommended_id)
        x, y = self.slot_origin(slot)
        tag = f"slot:{slot['slot_id']}"
        pad = 3
        canvas.create_rectangle(x + pad, y + pad, x + CELL_W - pad, y + CELL_H - pad,
                                fill=style["fill"], outline=style["outline"],
                                width=style["width"], tags=(tag,))
        canvas.create_text(x + CELL_W / 2, y + 24, text=first, fill=style["text"], tags=(tag,),
                           font=("Helvetica", 10, "bold"))
        canvas.create_text(x + CELL_W / 2, y + 38, text=second, fill=style["text"], tags=(tag,),
                           font=("Helvetica", 8, "bold" if state["occupied"] else "normal"))
        canvas.create_text(x + CELL_W / 2, y + 50, text=third, fill=style["text"], tags=(tag,),
                           font=("Helvetica", 7))
        if slot["ev_available"]:
            self.draw_badge(x + pad + 2, y + pad + 2, "EV", COLOR_EV, tag)
        if slot["accessible"]:
            self.draw_badge(x + CELL_W - pad - 20, y + pad + 2, "A", COLOR_ACCESSIBLE, tag)

    def draw_badge(self, x, y, text, color, tag):
        self.canvas.create_rectangle(x, y, x + 18, y + 11, fill=color, outline="", tags=(tag,))
        self.canvas.create_text(x + 9, y + 6, text=text, fill="white", tags=(tag,),
                                font=("Helvetica", 7, "bold"))

    def draw_legend(self, top):
        canvas = self.canvas
        items = [(COLOR_AVAILABLE, "#2e7d32", 1, "Available"),
                 (COLOR_OCCUPIED, "#757575", 1, "Occupied (until time)"),
                 (COLOR_MINE, "#1565c0", 3, "Your booking"),
                 (COLOR_BEST, "#d50000", 3, "Recommended"),
                 (COLOR_ALT, "#f9a825", 2, "Alternative")]
        x = MARGIN_LEFT
        for fill, outline, width, text in items:
            canvas.create_rectangle(x, top, x + 18, top + 14, fill=fill, outline=outline, width=width)
            canvas.create_text(x + 24, top + 7, text=text, anchor="w", font=("Helvetica", 9))
            x += 24 + 7 * len(text) + 16
        self.draw_badge_legend(MARGIN_LEFT, top + 24, "EV", COLOR_EV, "EV charger")
        self.draw_badge_legend(MARGIN_LEFT + 120, top + 24, "A", COLOR_ACCESSIBLE, "Accessible slot")
        canvas.create_text(MARGIN_LEFT + 260, top + 30, anchor="w", font=("Helvetica", 9),
                           text="Click a slot for details. Distance grows away from the entrance.")

    def draw_badge_legend(self, x, y, text, color, description):
        self.canvas.create_rectangle(x, y, x + 18, y + 11, fill=color, outline="")
        self.canvas.create_text(x + 9, y + 6, text=text, fill="white", font=("Helvetica", 7, "bold"))
        self.canvas.create_text(x + 24, y + 6, text=description, anchor="w", font=("Helvetica", 9))

    def on_canvas_click(self, event):
        items = self.canvas.find_withtag("current")
        if not items:
            return
        for tag in self.canvas.gettags(items[0]):
            if tag.startswith("slot:"):
                slot_id = tag[len("slot:"):]
                slot = next((s for s in self.slots if s["slot_id"] == slot_id), None)
                if slot is None:
                    return
                self.clicked_id = slot_id
                view = self.view()
                state = schedule.slot_status(self.bookings, slot_id, view)
                self.set_status(slot_details(slot, self.bookings.get(slot_id, []), state, view,
                                             self.scores.get(slot_id)))
                return


def start_gui():
    root = tk.Tk()
    ParkingApp(root)
    root.mainloop()
