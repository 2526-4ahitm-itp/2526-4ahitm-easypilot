## ADDED Requirements

### Requirement: Own free-flight simulator

The project SHALL provide its own free-flight simulator (`simulator/autopilot/freefly`) with an FPV camera, a village world with obstacles and gate tracks, flown with the calibrated controller or the keyboard, independent of Liftoff (§20.7, §1.2).

`status: implemented`

#### Scenario: Flying without Liftoff
- **WHEN** a user starts `python -m autopilot.freefly`
- **THEN** the simulator opens in its menu and the drone can be flown in acro mode with the controller or the keyboard

### Requirement: Selectable physics models

The simulator SHALL offer three physics models with the same interface: "Klassisch" (`sim.py`), "Liftoff-nah" fitted to recorded Liftoff telemetry (`physics.py`, default) and "Realistisch", a 5-inch racing drone with motor, Betaflight-controller, aerodynamics, battery and wind models (`physics_real.py`) (§20.7).

`status: implemented`

#### Scenario: Realistic physics with wind
- **WHEN** the user selects physics "Realistisch" and wind "leicht"
- **THEN** the drone is simulated with the realistic model and gusty wind, and the OSD shows the battery voltage

### Requirement: Tracks with difficulty levels

The simulator SHALL provide five gate tracks of increasing difficulty in the same world (`anfaenger`, `dorfrunde`, `scheunen`, `turm`, `profi`), selectable in the menu or with `--strecke` (§20.7).

`status: implemented`

#### Scenario: Track change
- **WHEN** the user selects the track "profi"
- **THEN** the gates of that track replace the current ones and obstacles blocking them are removed

### Requirement: Autopilots in the own simulator

The simulator SHALL let the EasyPilot autopilot fly its tracks with the same racing line and race controller as in Liftoff, by track data or by camera only, and SHALL offer a neural-network pilot that can keep learning from its own flights (§20.3, §20.7).

`status: implemented`

#### Scenario: Race controller in the own simulator
- **WHEN** the autopilot is started on a track of the simulator
- **THEN** it flies the racing line through all gates with the race controller used for Liftoff

#### Scenario: Watching the network learn
- **WHEN** the operator starts the AI showcase "Lernen zuschauen"
- **THEN** the network flies attempts with exploration noise, the flights are recorded and a background learner improves the model between attempts

### Requirement: Game modes for visitors

The simulator SHALL offer game modes for humans: race with a ghost of the best lap, checkpoint race, rings, parcel delivery and freestyle, each with its own best results, and SHALL replay the best lap from the ghost's FPV view (§20.5, §20.7).

`status: implemented`

#### Scenario: Ghost of the best lap
- **WHEN** a visitor flies a track that already has a best lap
- **THEN** the best lap flies along as a ghost and the OSD shows the time difference at every gate

#### Scenario: Ghost replay
- **WHEN** the visitor presses V in a race or checkpoint race
- **THEN** the best lap is replayed from the ghost's FPV view with lap clock and gate counter, until V, R or restart ends it

### Requirement: Checkpoint race with respawn and Copium timer

The simulator SHALL offer a checkpoint race in which the drone respawns at the last passed gate (key C, Backspace, a controller button or automatically after a crash), with a run-up of the last second before that gate so the flight continues seamlessly. It SHALL keep the best time per section for each track and physics model and show their sum as "Copium" time in the OSD and in Studio (§20.5, §20.7).

`status: implemented`

#### Scenario: Respawn after a crash
- **WHEN** the drone crashes after passing gate 3 in a checkpoint race
- **THEN** it is placed back with the recorded run-up in front of gate 3 and the race clock keeps running

#### Scenario: Copium time
- **WHEN** a section between two gates is flown faster than ever before on this track and physics model
- **THEN** its best section time is stored and the Copium sum in the OSD drops accordingly

### Requirement: Sound

The simulator SHALL synthesise motor and air sounds plus effects (gate, crash, finish) without audio files, with a sound menu and a mute key (N), and SHALL keep running silently when no audio device is available (§20.7).

`status: implemented`

#### Scenario: Head wind switched off
- **WHEN** the user switches the head-wind sound off in the sound menu
- **THEN** the wind sound and the air noise in the motor sound are both silent

### Requirement: Windows operation

The simulator SHALL run on Windows from source (`simulator/windows/setup.ps1`, `Freiflug.bat`) and as a standalone program (`EasyPilotFreiflug.exe`, built by `.github/workflows/windows-exe.yml`), with an installer for start menu and desktop shortcuts (`Installieren.bat`), the DJI FPV RC 3 and gamepads via SDL and a graphical controller calibration in the game. Platform specifics stay in `freefly/plat.py` and `freefly/pad.py` so behaviour on macOS does not change (§20.7).

`status: implemented`

#### Scenario: Starting on Windows
- **WHEN** a user runs `windows\setup.ps1` once and then double-clicks `Freiflug.bat`
- **THEN** the simulator opens full screen and can be flown with the keyboard or a connected controller

#### Scenario: Calibrating in the game
- **WHEN** the user opens "Fernsteuerung kalibrieren …" on Windows and moves the sticks as the graphic shows
- **THEN** rest positions and end points are measured, tested live and saved in the same format as `pilot.calibrate`

### Requirement: Save game transfer

The simulator SHALL export settings, best times, ghosts, Copium times and calibration into a ZIP file and import such a file on another PC, keeping the better value of each entry and backing up the old state first; importing SHALL be refused while the simulator is running (§20.7).

`status: implemented`

#### Scenario: Loading a save game
- **WHEN** a save game with a faster best time for track "profi" is loaded
- **THEN** that best time and its ghost replace the local ones, while local settings stay and the old state is kept in `sicherungen`

### Requirement: Remote control from EasyPilot Studio

The simulator SHALL accept commands from EasyPilot Studio as JSON lines over a local TCP socket (settings, prepare, go, stop, messages, window layout, quit) and SHALL report run results back, so that Studio can run the open-day flow and leaderboards with the own simulator as an alternative to Liftoff (§20.5, §20.7).

`status: implemented`

#### Scenario: Run started from Studio
- **WHEN** Studio sends `prepare` and then `go` with the autopilot enabled
- **THEN** the drone starts from the start pad, the autopilot flies and the result is sent back to Studio
