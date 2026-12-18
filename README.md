# Smart Parking Slot Allocation using Fuzzy Logic

College AI project (technique: **Fuzzy Logic - reasoning under uncertainty**).
The fuzzy system is written by hand in `fuzzy_logic.py` (no fuzzy library).

> `data/parking_slots.csv` is **simulated data** made for academic testing.
> Slots that are occupied at start-up have `minutes_left` > 0: that many minutes after the app starts, the car leaves and the slot becomes free.

## Run
    python main.py          # GUI (needs tkinter)
    python main.py --cli    # terminal demo (fuzzy vs nearest slot, booking and time demo)
    python -m unittest discover tests -v      # run all tests (from this folder)

Python 3.8+ only. On Linux, if the GUI fails: `sudo apt install python3-tk`.

## Using the GUI
1. Choose vehicle, duration, EV / accessibility. Optionally set **Arrival** (Today/Tomorrow + HH:MM, empty = now).
2. **FIND PARKING SLOT** ranks all slots that are free for your whole stay.
3. Select a row in the ranking table (the best one is pre-selected) and press **BOOK SELECTED SLOT**. The slot turns blue and shows your parking time.
4. Occupied slots show `until HH:MM`. When that time passes the slot becomes free automatically, and later arrivals can use it.
5. **Release**: click your booked slot in the layout, then press Release.
6. **Parking Clock -> Skip ahead**: moves the clock forward so you can watch bookings end without waiting. **Reset** restores the start-up situation.

## How it works
1. **Hard constraints** (yes/no): booked during your stay, vehicle too big, EV needed but no charger, accessibility needed but slot not accessible -> rejected.
2. **Fuzzification**: distance (0-100 m), duration (0-8 h), congestion (0-100 %) become degrees of Near/Medium/Far, Short/Medium/Long, Low/Medium/High.
3. **27 rules** (every combination), AND = minimum, output clipped at the firing strength.
4. **Aggregation** = maximum per output set; **defuzzification** = centroid over x = 0..100 -> score 0-100.
5. Valid slots are ranked by score (ties: shorter distance, then smaller slot ID).
6. The baseline "nearest valid slot" is shown next to the fuzzy pick.

Vehicle sizes: Motorcycle < Hatchback < Sedan < SUV. A slot holds any vehicle up to its `vehicle_type_supported`.

## Files
    main.py              entry point (GUI / --cli)
    fuzzy_logic.py       membership functions, rules, inference, centroid
    schedule.py          times, bookings, overlap checks, release, clock skip
    parking.py           CSV loading, validation, hard constraints, ranking, booking, baseline
    gui/parking_gui.py   Tkinter + Canvas interface
    data/parking_slots.csv   simulated slots
    tests/test_project.py    unit tests

## Known limitation
The rule table is strictly monotonic, but the centroid of a partly clipped shoulder set can move the final score by up to about 0.6 points, so a slightly worse input can occasionally score marginally higher. The tests allow a 1-point tolerance for this.
The fuzzy choice is not "always better" than the nearest slot; it reflects the rule base.
