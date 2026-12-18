
# Smart Parking Slot Allocation Using Fuzzy Logic

This project is a Python-based parking slot allocation system that recommends a suitable parking slot based on distance, parking duration and congestion in the surrounding area.

Instead of simply assigning the nearest available slot, the system uses fuzzy logic to compare available slots and select a suitable one.

## Features

- Recommends a suitable parking slot using fuzzy logic.
- Considers distance, parking duration and area congestion.
- Checks vehicle size, EV charging requirements and accessibility.
- Prevents booking conflicts for the selected time.
- Allows users to book and release parking slots.
- Automatically makes slots available after the booking ends.
- Displays parking slots and their status through a Tkinter GUI.
- Shows a comparison with the nearest available slot method.

## Technologies Used

- Python
- Tkinter (GUI)
- Fuzzy Logic (Mamdani Inference)
- CSV for parking slot data
- Unittest for testing

## Project Structure

```text
Smart-Parking/
│
├── data/
│   └── parking_slots.csv
│
├── gui/
│   └── parking_gui.py
│
├── tests/
│   └── test_project.py
│
├── fuzzy_logic.py
├── parking.py
├── schedule.py
├── main.py
└── README.md
```

## How It Works

1. The user enters vehicle details, parking duration and other requirements.
2. The system checks which slots are available for the complete parking duration.
3. Slots that do not meet the requirements are removed.
4. Fuzzy logic assigns a suitability score to each remaining slot.
5. The slot with the highest score is recommended.
6. The user can book the recommended slot or select another available slot.

The fuzzy system uses three inputs:
- Distance from the entrance
- Parking duration
- Area congestion

It uses 27 rules and centroid defuzzification to calculate the final score.

## How to Run

**Requirements:** Python 3 installed.

1. Clone the repository:

```bash
git clone https://github.com/YOUR_USERNAME/Smart-Parking-System.git
```

2. Open the project folder:

```bash
cd Smart-Parking-System
```

3. Run the application:

```bash
python main.py
```

## Run Tests

To run the unit tests:

```bash
python -m unittest discover tests -v
```

## Dataset

The project uses a simulated parking dataset containing 40 parking slots arranged in 4 rows and 10 columns.

It includes details such as vehicle capacity, distance, congestion, EV charging availability and accessibility.

## Limitations

- Parking data is simulated and not collected from real sensors.
- Bookings are stored only while the application is running.
- The system currently supports one user at a time.

## Future Improvements

- Connect real-time parking sensors.
- Store bookings in a database.
- Add support for multiple users.
- Develop a web or mobile application.

