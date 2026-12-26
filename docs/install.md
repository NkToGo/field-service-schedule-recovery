# Install the dispatch board

Use Python 3.10 or later with `venv` and `pip`, and a browser with JavaScript.
Run the installation commands from the repository root. They create a
separate Python environment in your home folder. The build may download
setuptools. The installed application uses the Python standard library
and includes both simulations, the one-visit timeline and the examples.

## Windows PowerShell

```powershell
python -m venv "$HOME\.venvs\field-service"
& "$HOME\.venvs\field-service\Scripts\python.exe" -m pip install .
& "$HOME\.venvs\field-service\Scripts\field-service-board.exe"
```

## Linux

```sh
python3 -m venv "$HOME/.venvs/field-service"
"$HOME/.venvs/field-service/bin/python" -m pip install .
"$HOME/.venvs/field-service/bin/field-service-board"
```

## Launch and restart

Repeat the launch command from any directory. With the environment
activated, the command is simply `field-service-board`. It opens a
simulation on this computer at a temporary address on `127.0.0.1`.
Add `--no-open` to print the address without opening the browser.

Choose **Start walkthrough** to [try three cases](../README.md#try-the-walkthrough)
without saving. To test a saved approval, start from the original day.

1. Select **Hall repair → Absence → Option 1 → Approve option 1**.
2. Press **Ctrl+C** in the terminal. Launch the board again and use
   the new address.
3. Open **Saved decisions → Hall repair**. Switch from **Original day**
   to **Approved plan**. The Hall visit moves from technician 11 at
   13:00 to technician 33 at 13:10. [Inspect partial approvals](decisions.md#reopen-on-the-board).

## Where files go

The terminal shows the full decision folder. Use a writable local drive
that supports hard links. The board saves one file per simulated incident
and checks it again when opened. No technician or customer is contacted.

| How you start the board | Default decision folder |
| --- | --- |
| Installed command | `Field Service Schedule Recovery/local/board/` in your home folder |
| `python -m planner.board --local` in the checkout | `local/board/` in that checkout |

To keep using approvals from a checkout, run the installed command with
`--data-dir .` from that checkout, or pass its full path from elsewhere.
Choose the folder **containing** `local/`. Use the same option on each
launch. This reads and saves decisions in place without copying them.
The installed board still uses its bundled examples for new simulations.
Changing the data folder selects a separate history.

To create standalone previews, run the installed environment's Python
from outside the checkout with `-m planner.board --no-open` or
`-m planner.timeline --no-open`. The pages go under `dist/` in the same
data folder. Both commands accept `--data-dir`. Opening the HTML files
requires no server and supports previews only.

## Install without a network connection

On a build machine, create a wheel from the checkout. Transfer the
wheel to the offline computer. Create the virtual environment as above
and use its Python to install from the folder containing the wheel.

```sh
# Build
python -m pip wheel --no-deps --wheel-dir dist .
# Install from the wheel folder
python -m pip install --no-index --find-links . field-service-schedule-recovery
```

If the build environment already has setuptools 77 or later, add
`--no-build-isolation --no-index` to the build command to build offline too.
