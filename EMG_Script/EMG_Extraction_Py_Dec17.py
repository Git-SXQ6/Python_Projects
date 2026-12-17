# ===========================================
# EMG extraction (Converted from Matlab)
# ===========================================

# %% [0] Imports + settings -------------------------------------------------
# [GOAL]   Put every number you might want to change at the top of the file.
#          Everything further down only uses these variable NAMES, so changing
#          a setting means editing one line here, never hunting through the code.
# [MATLAB] clear all / dataPath = ... / participant_folder = ...
#          (Python has no "clear all": each run of the script starts fresh.)

# --- Standard-library imports (come with Python, nothing to install) ----------
from pathlib import Path   # Path objects: safe way to build/join file paths
                           # (MATLAB: fullfile). Works on Windows and Linux.
import re                  # Regular expressions: pattern matching on text,
                           # used in step [1] to recognise "run13" folder names.
import sys                 # Access to the Python interpreter itself; used just
                           # below to fix the console text encoding.
import warnings            # warnings.warn(...) prints a warning but keeps the
                           # script running (MATLAB: warning(...)).

# Windows consoles are sometimes not UTF-8 (e.g. code page cp1252). Printing
# Chinese text or symbols such as a tick mark then crashes with
# "UnicodeEncodeError". Here we switch the console output to UTF-8.
#   errors="replace" -> any character that still cannot be shown is printed
#                       as "?" instead of stopping the whole script.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except AttributeError:
    # Some IDE consoles (older Spyder / Jupyter) replace sys.stdout with an
    # object that has no .reconfigure(). Those consoles already handle UTF-8,
    # so it is safe to simply skip this step.
    pass

# --- Third-party imports (installed with: pip install numpy scipy matplotlib pandas)
import numpy as np                # arrays and maths, the core of everything here
                                  # (a numpy array = a MATLAB matrix)
import pandas as pd               # tables (MATLAB: table), used for TTL results
import scipy.io as sio            # read/write .mat files (MATLAB: load / save)
from scipy import signal          # filters, Welch PSD (MATLAB: butter, filtfilt, pwelch)
import matplotlib.pyplot as plt   # plotting (MATLAB: figure, plot, subplot)

# --- Paths --------------------------------------------------------------------
# The r"..." prefix makes a "raw string": backslashes are kept as they are.
# Without r, "\T" or "\n" inside a Windows path could be read as special
# characters (e.g. "\n" = new line) and silently break the path.
# DATA_PATH: the recording folder that contains run1, run2, ...
DATA_PATH = Path(r"D:\Tina_Shen\pilot_data\Sub_03\Sub_03_right_pinch_off_dopamine_0519_BothArms_1")
# OUT_ROOT: where the Python results are saved. Deliberately a DIFFERENT folder
# from the MATLAB output, so the two never overwrite each other and can be compared.
OUT_ROOT = Path(r"D:\Tina_Shen\pilot_data\Extracted_Sub_03_python")

# Switch for testing on your laptop without the real data.
#   True  -> use the fake recording made by make_fake_data.py (run that first)
#   False -> use the real DATA_PATH / OUT_ROOT above
# Remember to set it back to False before processing real data!
USE_FAKE_DATA = False
if USE_FAKE_DATA:
    FAKE_ROOT = Path(r"C:\Users\25022\Desktop\EMG_scripts\fake_data")
    DATA_PATH = FAKE_ROOT / "Sub_99_right_pinch_off_dopamine_0001_BothArms_1"
    OUT_ROOT = FAKE_ROOT / "Extracted_Sub_99_python"   # fake output stays in fake_data/

# --- Recording constants ------------------------------------------------------
FS = 2000          # Sampling rate in Hz (samples per second). Tina's MATLAB
                   # version forces recInfo.Fs_Hz = 2000, so we do the same.
N_AUX = 16         # The LAST 16 rows of the data matrix are AUX inputs
                   # (force, TTL trigger, accelerometers), not EMG.
# Conversion factor from raw ADC counts to volts:
#   5      -> input range of the amplifier, in volts
#   2**16  -> a 16-bit converter has 65,536 possible levels (** means "power of")
#   0.5    -> gain of the AUX channel
# So: volts = raw_value * VOLTS_PER_COUNT  (MATLAB: volts_per_count = 5/2^16/0.5)
VOLTS_PER_COUNT = 5 / 2**16 / 0.5
# Force calibration in kgf per volt, one value per device. A dict maps a name
# (key) to a value, so later we can write FORCE_SCALE["Pinchmeter"] -> 5.040.
FORCE_SCALE = {"Pinchmeter": 5.040, "Grasp-Dynamometer": 20.163}

# --- EMG grid channel indices --------------------------------------------------
# [PITFALL] Python counts from 0, MATLAB counts from 1!
#   MATLAB 1:96 (rows 1..96, both ends included) = Python rows 0..95.
#   np.arange(start, stop) includes start but EXCLUDES stop, so:
#     - subtract 1 from the MATLAB start  (1   -> 0)
#     - keep the MATLAB end as it is      (96  -> 96, which is excluded,
#                                          so the last row used is 95)
#   Each grid therefore still has exactly 96 channels.
# The gaps between grids (e.g. MATLAB rows 97..102) are unused amplifier inputs.
GRID_IDX = [
    np.arange(0, 96),      # MATLAB 1:96     -> right Brachioradialis (BR)
    np.arange(102, 198),   # MATLAB 103:198  -> right Flexor Carpi Radialis (FCR)
    np.arange(204, 300),   # MATLAB 205:300  -> left Brachioradialis (BR)
    np.arange(306, 402),   # MATLAB 307:402  -> left Flexor Carpi Radialis (FCR)
]
# Human-readable names, in the SAME order as GRID_IDX:
# GRID_NAMES[0] describes GRID_IDX[0], and so on.
GRID_NAMES = ["Brachioradialis Right", "Flexor Carpi Radialis Right",
              "Brachioradialis Left", "Flexor Carpi Radialis Left"]

# --- Plotting -----------------------------------------------------------------
# Run NUMBERS (as in folder names run1, run2, ...) that get figures.
# ALL runs are always processed and saved; this list only controls plotting,
# because ~8 full-screen figures x 13 runs is very slow over remote desktop.
#   [2]                    -> plot only run2 (the run we compare with MATLAB)
#   []                     -> no plots at all (fastest)
#   list(range(1, 14))     -> plot all 13 runs, like the MATLAB script
PLOT_RUNS = [2]


# %% [1] Find all run folders ------------------------------------------------
# [GOAL]   Get a list of paths run1, run2, ..., runN, sorted by run NUMBER.
# [MATLAB] files = dir(fullfile(dataPath, 'run*')); nFiles = numel(files);
# [PITFALL] Sorting as text puts "run10" BEFORE "run2" (because the character
#           '1' comes before '2'). We must sort by the number inside the name.
# [CHECK]  The printout should read run1, run2, ..., run13 in numeric order.

# A "regular expression" (regex) describing what a valid run-folder name looks like.
#   ^       -> the match must start at the very beginning of the name
#   run     -> the literal letters "run"
#   (\d+)   -> one or more digits; the brackets "capture" them so we can read
#              the number back later with m.group(1)
#   $       -> the match must end at the very end of the name
#              (so "run2_old" is rejected: there is "_old" after the digits)
#   re.IGNORECASE -> "Run3" or "RUN3" are accepted as well
# re.compile() turns the pattern text into a reusable pattern object, so it is
# parsed once here instead of every time we use it.
# Accepted: run1, run13.   Rejected: run_notes.txt, run2_old, backup_run4.
RUN_PATTERN = re.compile(r"^run(\d+)$", re.IGNORECASE)


def run_number(run_dir: Path) -> int:
    """Return the run number of a run folder.

    Example: Path(".../run13") -> 13

    Used as the sort key in find_runs(), and later in the main loop to know
    which run we are processing (e.g. to build "walkdata13.bin").
    """
    # run_dir.name is only the last part of the path, e.g. "run13"
    # (not the whole "D:\...\run13"). .match() tests it against RUN_PATTERN.
    # If the name fits, m is a "match object"; if not, m is None.
    m = RUN_PATTERN.match(run_dir.name)

    # Fail loudly with a clear message instead of crashing later with a
    # confusing error such as "'NoneType' object has no attribute 'group'".
    if m is None:
        raise ValueError(f"Not a run folder: {run_dir}")

    # m.group(1) is the text captured by (\d+), e.g. the string "13".
    # int() converts that string to the integer 13, so that sorting compares
    # numbers (2 < 10) rather than text ("10" < "2").
    return int(m.group(1))


def find_runs(data_path: Path) -> list[Path]:
    """Return the run folders inside data_path, sorted by run number.

    Input : data_path - the recording folder that contains run1, run2, ...
    Output: a list of Path objects, e.g. [.../run1, .../run2, ..., .../run13]
    """
    # Convert the input to a Path object. This lets the caller pass either a
    # plain string ("D:\\...") or a Path; both work the same from here on.
    data_path = Path(data_path)

    # Stop early if the folder does not exist (typo in DATA_PATH, drive not
    # mounted, ...). The error message shows exactly which path was tried.
    if not data_path.is_dir():
        raise FileNotFoundError(f"Data folder not found: {data_path}")

    # --- Step 1: collect the run folders --------------------------------------
    # data_path.iterdir() goes through everything directly inside the folder
    # (files AND sub-folders, in no guaranteed order).
    # The list comprehension keeps an item p only if BOTH conditions are true:
    #   p.is_dir()                  -> it is a folder, not a file
    #   RUN_PATTERN.match(p.name)   -> its name is exactly "run" + digits
    # This is stricter than MATLAB's dir('run*'), which would also pick up
    # things like "run_notes.txt" or "run2_old".
    run_dirs = [p for p in data_path.iterdir()
                if p.is_dir() and RUN_PATTERN.match(p.name)]

    # An empty list means no run folders were found: most likely DATA_PATH
    # points one level too high or too low. Stop with a clear message.
    if not run_dirs:
        raise FileNotFoundError(f"No run folders found in {data_path}")

    # --- Step 2: sort by run number -------------------------------------------
    # .sort() sorts the list in place. key=run_number means: "for each folder,
    # call run_number() and sort by the integer it returns".
    # Result: run1, run2, run3, ..., run10 (NOT run1, run10, run2, ...).
    run_dirs.sort(key=run_number)

    # --- Step 3: check that the numbers are consecutive -----------------------
    # The MATLAB script builds paths as ['run', num2str(i)] for i = 1:nFiles,
    # so it silently assumes the runs are exactly 1, 2, ..., N. If one run is
    # missing (e.g. run4 was deleted), MATLAB would fail or read the wrong
    # folder. Python does not need that assumption, but we warn so you notice.
    # numbers  -> the actual run numbers found, e.g. [1, 2, 3, 5]
    numbers = [run_number(p) for p in run_dirs]
    # list(range(1, len(numbers) + 1)) -> what we expect, e.g. [1, 2, 3, 4]
    # (range stops BEFORE its end value, hence the "+ 1").
    if numbers != list(range(1, len(numbers) + 1)):
        # warnings.warn prints a warning but lets the script keep running.
        warnings.warn(f"Run numbers are not consecutive: {numbers}")

    # Hand the sorted list back to whoever called find_runs().
    return run_dirs


# [CHECK] Running this cell should print run1, run2, ..., run13 in numeric order.
# __name__ == "__main__" is True when this file is run directly (or cell by cell
# in VS Code / Spyder), and False when another script imports it. That way the
# check does not run if the file is only imported.
# DATA_PATH.exists() skips the check on a computer that does not have the data
# (e.g. your laptop), instead of crashing.
if __name__ == "__main__" and DATA_PATH.exists():
    # Call the function and keep the result; later cells use run_dirs too.
    run_dirs = find_runs(DATA_PATH)
    # len(run_dirs) is the number of runs found (MATLAB: nFiles).
    print(f"Found {len(run_dirs)} runs:")
    # Print each folder name on its own line, indented, to eyeball the order.
    for p in run_dirs:
        print("  ", p.name)


# %% [2] Read recinfo (the recording's "instruction sheet") -------------------
# [GOAL]   Read the variable walkrecinfo from walkdataN_recinfo.mat into a
#          plain Python dict ({field name: value}).
#          recinfo describes the recording: number of channels, number of
#          samples, data format, which arm was used, which AUX input carries
#          force / TTL / accelerometer, the task blueprint, etc.
# [MATLAB] tmp = load(recInfoPath, 'walkrecinfo'); recInfo{i} = tmp.walkrecinfo;
# [PITFALL]
#   - sio.loadmat(path, squeeze_me=True, struct_as_record=False) returns a
#     MATLAB struct as a "mat_struct" object; its field names are listed in
#     obj._fieldnames. We convert it into a normal dict (easier to use).
#   - Files saved in MATLAB with '-v7.3' are really HDF5 files and loadmat
#     cannot read them (you would need h5py). recinfo files normally are not -v7.3.
# [TINA'S VERSION] After loading, the MATLAB script changes a few fields IN
#   MEMORY ONLY (the .mat file on disk is never modified):
#     Fs_Hz = 2000, MovementType = 'isometric_contraction',
#     TraceType == 2  ->  Requested_MVC = 0.9
#   All of these live in normalise_recinfo(), so the [CHECK] below must be
#   done on the info AFTER normalise_recinfo().
# [CHECK]  info["Fs_Hz"] == 2000 and info["NumberOfChannels"] == 424

# mat_struct is the class scipy uses for MATLAB structs when
# struct_as_record=False. We import it only to RECOGNISE such objects
# (with isinstance) inside _mat_to_python() below.
from scipy.io.matlab import mat_struct


def _mat_to_python(obj):
    """Recursively turn what loadmat returns into plain Python objects.

    - MATLAB struct                         -> dict
    - struct array / cell array
      (a numpy array with dtype=object)      -> list
    - anything else (numbers, strings,
      numeric arrays)                        -> returned unchanged

    "Recursively" means: if a struct contains another struct (or a cell array
    of structs), the function calls itself on that inner part too, so the whole
    nested structure becomes dicts and lists all the way down.

    The leading underscore in the name is a Python convention meaning
    "internal helper, not meant to be called from outside this file".
    """
    # Case 1: a MATLAB struct.
    # obj._fieldnames is a list such as ["Fs_Hz", "NumberOfChannels", ...].
    # getattr(obj, name) reads the field called `name` (like obj.Fs_Hz).
    # The {key: value for ...} "dict comprehension" builds one dict entry per
    # field, converting each value with _mat_to_python() as well.
    if isinstance(obj, mat_struct):
        return {name: _mat_to_python(getattr(obj, name)) for name in obj._fieldnames}

    # Case 2: a numpy array of dtype=object. This is how loadmat represents
    # MATLAB cell arrays and struct arrays (each element can be anything).
    # .ravel() flattens it to 1-D so we can loop over every element, then each
    # element is converted and the results are collected in a Python list.
    if isinstance(obj, np.ndarray) and obj.dtype == object:
        return [_mat_to_python(x) for x in obj.ravel()]

    # Case 3: everything else (a number, a string, a numeric array such as
    # Task_blueprint) is already easy to use, so it is returned as it is.
    return obj


def load_recinfo(path: Path) -> dict:
    """Read a recinfo .mat file and return {field name: value} as a dict.

    This function only READS the file. It does not change any values;
    that is normalise_recinfo()'s job.
    """
    # Accept either a string or a Path, like in find_runs().
    path = Path(path)

    try:
        # sio.loadmat options:
        #   squeeze_me=True          -> drop MATLAB's extra size-1 dimensions,
        #                               so a scalar comes back as 2000.0 rather
        #                               than [[2000.0]], and text as a plain str
        #   struct_as_record=False   -> return structs as mat_struct objects
        #                               (fields reachable by name), not as
        #                               awkward numpy "record" arrays
        #   variable_names=[...]     -> load only walkrecinfo, ignore any other
        #                               variables in the file
        #                               (MATLAB: load(path, 'walkrecinfo'))
        # The result `mat` is a dict: {variable name: value}.
        mat = sio.loadmat(path, squeeze_me=True, struct_as_record=False,
                          variable_names=["walkrecinfo"])
    except NotImplementedError as e:
        # loadmat raises NotImplementedError for '-v7.3' (HDF5) files.
        # We re-raise it with a clearer message. "from e" keeps the original
        # error attached, so the full technical details stay visible.
        raise NotImplementedError(
            f"{path.name} is a -v7.3 .mat file; it must be read with h5py instead") from e

    # If the file exists but was saved without a variable called walkrecinfo,
    # say so explicitly instead of failing later with a vague KeyError.
    if "walkrecinfo" not in mat:
        raise KeyError(f"{path.name} does not contain a variable named walkrecinfo")

    # Convert the struct (and anything nested inside it) to a plain dict.
    return _mat_to_python(mat["walkrecinfo"])


def normalise_recinfo(info: dict) -> dict:
    """Bring every recinfo to the same (new) format, so the .mat files
    themselves never have to be edited.

    - Old field names Force_Aux / Trigger_Aux -> Force_Aux_ch / Trigger_Aux_ch
    - Old single set Accel_X/Y/Z -> Right_ or Left_{X,Y,Z}_accel_ch for the arm
      that did the task; the other arm's accelerometer channels are set to 0
    - Dopamine given as text 'ON' / 'OFF' -> 1 / 0
    - TraceType == 2 -> Requested_MVC = 0.9 (rule from the MATLAB script)
    - Tina's version: Fs_Hz is fixed to FS, MovementType = 'isometric_contraction'
    """
    # dict(info) makes a COPY. Without it, every change below would also
    # modify the dict the caller passed in (Python passes dicts by reference),
    # and the original "as read from the file" values would be lost.
    info = dict(info)

    # --- 1) Rename old field names to the new ones ------------------------------
    # Loop over (old name, new name) pairs.
    for old, new in [("Force_Aux", "Force_Aux_ch"), ("Trigger_Aux", "Trigger_Aux_ch")]:
        # Only rename if the file uses the old name AND does not already have
        # the new name (never overwrite a value that is already correct).
        if old in info and new not in info:
            # info.pop(old) removes the old entry and returns its value;
            # that value is stored under the new name.
            info[new] = info.pop(old)

    # --- 2) Old format: one set Accel_X/Y/Z -> assign it to the task arm ---------
    # Old recordings have a single Accel_X/Y/Z set and no Right_/Left_ fields.
    if "Accel_X" in info and "Right_X_accel_ch" not in info:
        # info.get("Right_arm") returns None instead of crashing if the field
        # is missing. If the right arm was used, the accelerometer was on it.
        task_side = "Right" if info.get("Right_arm") == 1 else "Left"
        # The other arm had no accelerometer.
        other_side = "Left" if task_side == "Right" else "Right"
        # Looping over the string "XYZ" gives the letters "X", "Y", "Z".
        for axis in "XYZ":
            # f-strings build the field names, e.g. "Right_X_accel_ch".
            # Move the old channel number to the task arm's field...
            info[f"{task_side}_{axis}_accel_ch"] = info.pop(f"Accel_{axis}")
            # ...and mark the other arm as "no accelerometer" (channel 0).
            # Step [7] checks for 0 and then does NOT read that channel.
            info[f"{other_side}_{axis}_accel_ch"] = 0

    # --- 3) Dopamine stored as text -> number ----------------------------------
    dopa = info.get("Dopamine")
    # Only convert if it is text; if it is already 1 or 0, leave it alone.
    if isinstance(dopa, str):
        mapping = {"ON": 1, "OFF": 0}
        # .strip() removes spaces around the text, .upper() makes it upper
        # case, so " on", "On" and "ON" are all treated the same.
        if dopa.strip().upper() not in mapping:
            # Anything else (e.g. a typo) is an error: guessing could put the
            # data in the wrong ON/OFF folder in step [11].
            # !r prints the value with quotes, so hidden spaces are visible.
            raise ValueError(f"Unrecognised Dopamine value: {dopa!r}")
        info["Dopamine"] = mapping[dopa.strip().upper()]

    # --- 4) Fixed rules copied from Tina's MATLAB script --------------------------
    # MATLAB: if TraceType == 2 && TraceType ~= 6, Requested_MVC = 0.9.
    # (The "~= 6" part is always true when TraceType == 2, so it is dropped.)
    # TraceType 2 is the REST condition, whose MVC level must be 90 %.
    if info.get("TraceType") == 2:
        info["Requested_MVC"] = 0.9
    # MATLAB: recInfo{1, i}.Fs_Hz = 2000;  -> always use the FS setting from step [0].
    info["Fs_Hz"] = FS
    # MATLAB: recInfo{1, i}.MovementType = 'isometric_contraction';
    info["MovementType"] = "isometric_contraction"

    # Return the corrected copy; the caller's original dict is unchanged.
    return info


# [CHECK] Read the recinfo of the first run and print the key fields.
# Same guards as in step [1]: only when run directly, and only if the data exist.
# run_dirs comes from the step [1] check, so run step [1] first.
if __name__ == "__main__" and DATA_PATH.exists():
    # The first run folder, e.g. .../run1
    first = run_dirs[0]
    # Its number, e.g. 1, used to build the file name "walkdata1_recinfo.mat".
    n = run_number(first)
    # The "/" operator on a Path joins path parts (MATLAB: fullfile).
    # Read the file, then normalise it, in one line.
    info = normalise_recinfo(load_recinfo(first / f"walkdata{n}_recinfo.mat"))
    # Print the fields that later steps depend on.
    for key in ["Fs_Hz", "NumberOfChannels", "SampleLength", "DataFormat", "Offset",
                "Right_arm", "Left_arm", "Force_Aux_ch", "Trigger_Aux_ch",
                "Dopamine", "nCycles", "Requested_MVC", "TraceType"]:
        # {key:18s} pads the field name to 18 characters so the "=" signs line up.
        # info.get(key, "<missing field>") shows "<missing field>" instead of
        # crashing if this recording does not have that field.
        print(f"  {key:18s} = {info.get(key, '<missing field>')}")

