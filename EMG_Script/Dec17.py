# ===========================================
# EMG extraction (Converted from Matlab)
# ===========================================

# %% [0] Import ---------------------------------------------------
# 【目标】把所有"可能要改的数字"放在最上面，后面只用变量名。
# 【MATLAB】clear all / dataPath = ... / participant_folder = ...

from pathlib import Path
import re
import sys
import warnings

# Windows 终端有时不是 UTF-8，打印中文或特殊符号会报 UnicodeEncodeError。
# 这里统一改成 UTF-8；实在显示不了的字符会变成 "?"，但程序不会因此停下。
# try:
#     sys.stdout.reconfigure(encoding="utf-8", errors="replace")
# except AttributeError:      # 某些 IDE 的控制台没有 reconfigure，忽略即可
#     pass
# Do not use Unicode 

import numpy as np
import pandas as pd
import scipy.io as sio
from scipy import signal
import matplotlib.pyplot as plt

DATA_PATH = Path(r"D:\Tina_Shen\pilot_data\Sub_03\Sub_03_right_pinch_off_dopamine_0519_BothArms_1")
OUT_ROOT = Path(r"D:\Tina_Shen\pilot_data\Extracted_Sub_03_python")

FS = 2000                     # 采样率 Hz
N_AUX = 16                    # Numbers of auxiliary channels is 16
VOLTS_PER_COUNT = 5 / 2**16 / 0.5
FORCE_SCALE = {"Pinchmeter": 5.040, "Grasp-Dynamometer": 20.163}

# Python started counting from 0, and does not take account into the final 
# number - BR ranges from 0-95

GRID_IDX = [
    np.arange(0, 96),      # MATLAB 1:96     右手 BR
    np.arange(102, 198),   # MATLAB 103:198  右手 FCR
    np.arange(204, 300),   # MATLAB 205:300  左手 BR
    np.arange(306, 402),   # MATLAB 307:402  左手 FCR
]
GRID_NAMES = ["Brachioradialis Right", "Flexor Carpi Radialis Right",
              "Brachioradialis Left", "Flexor Carpi Radialis Left"]

PLOT_RUNS = [2] 
