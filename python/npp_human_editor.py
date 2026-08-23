"""
Notepad++ human-like editor simulator.

WHAT THIS DOES
--------------
1. Launches Notepad++ (Windows only — Notepad++ has no native Mac/Linux
   build; [Unverified] whether it works if you're running it via Wine)
   and opens a brand-new, empty tab (Ctrl+N) to edit in — it never
   touches any file/tab you already had open.
2. The document is kept to at most MAX_LINES (100) lines. Once that
   cap is reached, the "add a line" action is skipped/unavailable
   until a delete brings the line count back down.
3. Every random interval (uniform between MIN_INTERVAL and MAX_INTERVAL
   seconds, MAX_INTERVAL capped at 100 as requested), it randomly does
   ONE of:
     a) ADD: types a random sentence into the document, word by word,
        with human-ish pauses between words/keystrokes. If the current
        (last) line already has text, it presses Enter first so the
        new sentence starts on a fresh line.
     b) DELETE: reliably navigates the text cursor to a random existing
        line via keyboard (Ctrl+Home then Down arrow N times — not
        mouse clicking, which proved unreliable), selects that line's
        text, and deletes it word by word via repeated Ctrl+Backspace.
        The mouse is still moved during this action, but purely as a
        cosmetic human-like gesture: it drifts ~30% of the window's
        width/height away from the window's center, in one randomly
        chosen direction (up/down/left/right). The mouse movement does
        NOT determine which line gets edited.

IMPORTANT ASSUMPTIONS / LIMITATIONS (please read)
--------------------------------------------------
- [Inference] The script tracks line count and "which lines have text"
  itself (since it's the only thing editing the file in this scenario).
  If you manually edit the file at the same time, the script's internal
  model of the document will drift out of sync with reality and the
  keyboard-based line navigation (Down arrow x N) will land on the
  wrong line.
- Line targeting for deletion no longer depends on mouse pixel
  accuracy — it uses Ctrl+Home + Down arrow, which should be reliable
  regardless of font/zoom/word-wrap settings. The mouse movement during
  delete is cosmetic only (see move_cursor_cosmetically).
- I have not run this script myself (no GUI available in this
  environment), so I cannot verify it works end-to-end on your machine.
  Test it on a throwaway/unsaved document first.

DEPENDENCIES
------------
pip install pyautogui pygetwindow pyperclip pywin32
"""

import random
import subprocess
import time
import shutil
import sys

import pyautogui
import pygetwindow as gw
import pyperclip


# ----------------------------------------------------------------------
# CONFIG — adjust these for your machine
# ----------------------------------------------------------------------
NOTEPADPP_PATHS = [
    r"C:\Program Files\Notepad++\notepad++.exe",
    r"C:\Program Files (x86)\Notepad++\notepad++.exe",
]

MIN_INTERVAL = 5      # seconds, minimum wait between actions
MAX_INTERVAL = 100    # seconds, maximum wait between actions (per your spec)
MAX_LINES = 100        # document line count should never exceed this

# [Inference] Note: earlier versions of this script estimated line
# pixel positions to click directly on a line. That proved unreliable
# (font/zoom/word-wrap dependent), so line targeting is now done via
# keyboard navigation only (Ctrl+Home + Down arrow N times). The mouse
# is still moved each delete cycle, but only cosmetically — see
# move_cursor_cosmetically().

WORD_POOL = (
    "the quick brown fox jumps over lazy dog while testing random "
    "notepad automation script runs quietly writing words one by one "
    "system checks interval timing carefully before next action begins"
).split()

pyautogui.FAILSAFE = True


# ----------------------------------------------------------------------
# STATE — the script's own model of the document
# ----------------------------------------------------------------------
class DocState:
    def __init__(self):
        # Document starts as a single empty line (fresh Notepad++ tab).
        self.line_has_text = [False]

    @property
    def total_lines(self):
        return len(self.line_has_text)


doc = DocState()


# ----------------------------------------------------------------------
# LAUNCH + FOCUS
# ----------------------------------------------------------------------
def find_notepadpp_exe():
    exe = shutil.which("notepad++")
    if exe:
        return exe
    for path in NOTEPADPP_PATHS:
        try:
            with open(path, "rb"):
                return path
        except OSError:
            continue
    return None


def launch_notepadpp():
    exe = find_notepadpp_exe()
    if not exe:
        print(
            "Could not find notepad++.exe automatically. "
            "Edit NOTEPADPP_PATHS in this script with the correct path."
        )
        sys.exit(1)

    subprocess.Popen([exe])
    time.sleep(2)  # [Inference] give the app time to open; adjust if slow

    window = None
    for _ in range(20):
        matches = [w for w in gw.getWindowsWithTitle("Notepad++") if w.visible]
        if matches:
            window = matches[0]
            break
        time.sleep(0.5)

    if window is None:
        print("Notepad++ window not found after launch.")
        sys.exit(1)

    window.activate()
    time.sleep(0.5)

    # Open a fresh new tab so we never touch whatever files/tabs the
    # user already had open. Ctrl+N is Notepad++'s standard "new
    # document" shortcut. [Inference] assumes default keybindings.
    pyautogui.hotkey("ctrl", "n")
    time.sleep(0.3)

    return window


def get_window():
    matches = [w for w in gw.getWindowsWithTitle("Notepad++") if w.visible]
    if not matches:
        return None
    return matches[0]


def focus_window(window):
    try:
        window.activate()
        time.sleep(0.2)
    except Exception:
        pass


# ----------------------------------------------------------------------
# ACTION 1: type a sentence word by word
# ----------------------------------------------------------------------
def type_word_by_word(window):
    # Only start a NEW line if doing so won't exceed MAX_LINES. If the
    # document is already at the cap, we still allow typing onto the
    # current last line (if it's empty), but never add another line.
    would_add_new_line = doc.line_has_text[-1]
    if would_add_new_line and doc.total_lines >= MAX_LINES:
        print(f"[ADD] skipped — already at MAX_LINES ({MAX_LINES})")
        return

    focus_window(window)
    pyautogui.hotkey("ctrl", "end")  # jump to end of document

    if doc.line_has_text[-1]:
        pyautogui.press("enter")
        doc.line_has_text.append(False)

    sentence_len = random.randint(3, 8)
    words = random.sample(WORD_POOL, k=min(sentence_len, len(WORD_POOL)))

    for i, word in enumerate(words):
        for ch in word:
            pyautogui.write(ch, interval=0)
            time.sleep(random.uniform(0.03, 0.15))  # per-keystroke pause
        if i < len(words) - 1:
            pyautogui.write(" ", interval=0)
            time.sleep(random.uniform(0.1, 0.4))  # pause between words

    doc.line_has_text[-1] = True
    print(f"[ADD] typed {len(words)} words on line {doc.total_lines}")


# ----------------------------------------------------------------------
# ACTION 2: move mouse to a random line, select it, backspace it away
# ----------------------------------------------------------------------
def move_cursor_cosmetically(window):
    """
    Purely cosmetic mouse movement — moves the mouse to a point roughly
    30% of the window's width/height away from the window's center, in
    one randomly chosen direction (up / down / left / right). This does
    NOT determine which line gets edited; it's just there to make the
    session look human (mouse drifting around) while the actual line
    targeting is done reliably via keyboard below.
    """
    center_x = (window.left + window.right) // 2
    center_y = (window.top + window.bottom) // 2

    direction = random.choice(["up", "down", "left", "right"])
    if direction == "up":
        target_x, target_y = center_x, center_y - int(window.height * 0.30)
    elif direction == "down":
        target_x, target_y = center_x, center_y + int(window.height * 0.30)
    elif direction == "left":
        target_x, target_y = center_x - int(window.width * 0.30), center_y
    else:  # right
        target_x, target_y = center_x + int(window.width * 0.30), center_y

    target_x = min(max(target_x, window.left + 1), window.right - 1)
    target_y = min(max(target_y, window.top + 1), window.bottom - 1)

    move_duration = random.uniform(0.3, 0.9)
    pyautogui.moveTo(target_x, target_y, duration=move_duration, tween=pyautogui.easeInOutQuad)


def delete_random_line(window):
    # Only consider lines that actually contain text — clicking/deleting
    # on an already-empty line is not a "valid" target for this action.
    candidate_lines = [i for i, has_text in enumerate(doc.line_has_text) if has_text]
    if not candidate_lines:
        print("[DELETE] skipped — no lines currently contain text")
        return

    focus_window(window)

    # Cosmetic mouse movement only — line targeting below is 100%
    # keyboard-driven, since pixel-based clicking on a specific line
    # proved unreliable (font/zoom/word-wrap dependent).
    move_cursor_cosmetically(window)

    line_index = random.choice(candidate_lines)

    # Reliable, pixel-independent way to reach the target line: go to
    # the very top of the document, then press Down N times.
    pyautogui.hotkey("ctrl", "home")
    for _ in range(line_index):
        pyautogui.press("down")

    pyautogui.press("home")
    pyautogui.hotkey("shift", "end")

    pyperclip.copy("")  # clear clipboard so we can detect an empty selection
    pyautogui.hotkey("ctrl", "c")
    time.sleep(0.15)
    selected_text = pyperclip.paste()

    pyautogui.press("end")  # deselect, cursor at end of line

    # [Inference] Ctrl+Backspace deletes one word at a time moving
    # backward from the cursor in Notepad++ (standard Scintilla-editor
    # behavior). Pressing it once per word in the line, working from
    # the end, should clear the line word by word rather than char by
    # char. I have not verified this against your actual Notepad++
    # settings/keyboard shortcut config — if a custom keybinding remaps
    # Ctrl+Backspace, this will behave differently than expected.
    word_count = len(selected_text.split())
    for _ in range(word_count):
        pyautogui.hotkey("ctrl", "backspace")
        time.sleep(random.uniform(0.15, 0.5))  # human-ish pause between word deletions

    is_last_line = line_index == doc.total_lines - 1
    if not is_last_line or doc.total_lines > 1:
        pyautogui.press("backspace")  # merge with previous line, removing it
        del doc.line_has_text[line_index]
        if not doc.line_has_text:
            doc.line_has_text = [False]
    else:
        doc.line_has_text[line_index] = False

    print(f"[DELETE] cleared line {line_index} ({word_count} words)")


# ----------------------------------------------------------------------
# MAIN LOOP
# ----------------------------------------------------------------------
def main():
    window = launch_notepadpp()
    print("Notepad++ launched. Starting human-like editing loop. Ctrl+C to stop.")

    try:
        while True:
            window = get_window() or window

            can_add = not (doc.total_lines >= MAX_LINES and doc.line_has_text[-1])
            can_delete = any(doc.line_has_text)

            available_actions = []
            if can_add:
                available_actions.append(("ADD", type_word_by_word))
            if can_delete:
                available_actions.append(("DELETE", delete_random_line))

            if not available_actions:
                print("Nothing to do (empty document, at line cap). Waiting...")
                time.sleep(random.uniform(MIN_INTERVAL, MAX_INTERVAL))
                continue

            # Explicit random pick each cycle — every call to random.choice()
            # is independent of the previous one, so ADD/DELETE do not
            # alternate or follow any sequence; whichever is picked can
            # repeat back-to-back purely by chance, same as a coin flip.
            action_name, action_fn = random.choice(available_actions)
            print(f"Chosen action: {action_name}")
            action_fn(window)

            wait_time = random.uniform(MIN_INTERVAL, MAX_INTERVAL)
            print(f"Waiting {wait_time:.1f}s before next action...")
            time.sleep(wait_time)
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
