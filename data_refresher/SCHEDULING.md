# Running the refresher — runbook (do this on the company network)

These commands fetch fresh Uniformance/PHD data into `Frac prototype.xlsm`.
They only work on the **Windows PC that has the Uniformance/PHD Excel add-in
installed and can reach the PHD server (`HPCLMR`)**.

> Paths below assume the project lives at
> `C:\Users\31980250\Desktop\dht_flare_project1`.
> If it's somewhere else on the plant PC, replace that path everywhere.

---

## 0. One-time setup (first time on that PC only)

Install the one dependency the refresher needs:

```powershell
cd C:\Users\31980250\Desktop\dht_flare_project1\data_refresher
pip install -r requirements.txt
```

Make sure `python` works from the terminal (`python --version`). If it doesn't,
use the full path to python.exe in the commands below.

---

## 1. Run it ONCE (do this first to confirm it works)

**Close `Frac prototype.xlsm` in Excel first** — if it's open, the script can
only open it read-only and can't save.

```powershell
cd C:\Users\31980250\Desktop\dht_flare_project1\data_refresher
python refresh.py --once
```

A successful run on the network shows:

```
last data: 2026-06-19 09:27:00  ->  2026-06-27 <now>      <- moved forward
rows added: <a positive number>   data advanced: True
saved: True
RESULT: fresh PHD data was pulled. ✅
```

Optional variants:

```powershell
python refresh.py --once --visible        # watch Excel do it (debug)
python refresh.py --once --no-save        # dry run, don't write the file
python refresh.py --once --start-days 7   # rolling 7-day window (also moves A1)
```

---

## 2. Schedule it EVERY 10 MINUTES (Windows Task Scheduler)

Windows' equivalent of a cron job. The task runs `run_refresh.bat`, which calls
`refresh.py --once` and logs to `refresh.log`.

**Create the task** (run this PowerShell/cmd once):

```powershell
schtasks /Create ^
  /TN "FracRefresh" ^
  /TR "C:\Users\31980250\Desktop\dht_flare_project1\data_refresher\run_refresh.bat" ^
  /SC MINUTE /MO 10 ^
  /IT /RL LIMITED /F
```

What the flags mean:
- `/SC MINUTE /MO 10` → every 10 minutes.
- `/IT` → run **only while you are logged on**, inside your interactive desktop
  session. **This is required** — Excel automation fails in a background/
  session-0 task. Do **not** use "run whether user is logged on or not".
- `/RL LIMITED` → normal (non-admin) rights, which is what Excel + the add-in use.
- `/F` → overwrite an existing task of the same name.

> In PowerShell the line-continuation character is a backtick `` ` ``, in cmd.exe
> it's `^` (shown above). If you paste into PowerShell, either put it all on one
> line or swap `^` for `` ` ``.

**Run it once immediately to test the schedule:**

```powershell
schtasks /Run /TN "FracRefresh"
```

Then check the log:

```powershell
Get-Content C:\Users\31980250\Desktop\dht_flare_project1\data_refresher\refresh.log -Tail 20
```

**Inspect / verify the task:**

```powershell
schtasks /Query /TN "FracRefresh" /V /FO LIST
```

**Pause, resume, or remove it:**

```powershell
schtasks /Change /TN "FracRefresh" /DISABLE     # pause
schtasks /Change /TN "FracRefresh" /ENABLE      # resume
schtasks /Delete /TN "FracRefresh" /F           # remove completely
```

### GUI alternative (if you prefer clicking)
Task Scheduler → Create Task → General: "Run only when user is logged on" →
Triggers: Daily, repeat task every 10 minutes for a duration of 1 day →
Actions: Start a program → `run_refresh.bat`.

---

## 3. Built-in loop (alternative to Task Scheduler)

If you'd rather not use the scheduler, keep a terminal open and let the script
loop itself:

```powershell
cd C:\Users\31980250\Desktop\dht_flare_project1\data_refresher
python refresh.py --loop --interval 10
```

Press `Ctrl+C` to stop. (The scheduled task is better for unattended running —
it survives the terminal being closed and restarts after a reboot/login.)

---

## 4. Linux / macOS cron — note

`cron` can call the script on those platforms, **but the PHD add-in only runs on
Windows**, so it cannot fetch data there. Use cron only if you later split out a
read/processing job that runs on a non-Windows box against an already-refreshed
file. For the actual data pull, use the Windows task above.

---

## Reminders

- Keep `Frac prototype.xlsm` **closed** while the task runs, or it opens
  read-only and won't save (the log will say so).
- First refresh of the day re-pulls Jan 1 → now (~244k+ rows) and takes a bit;
  later runs are incremental from the workbook's point of view.
- The correlation dashboard (`frac_correlation_app`) recomputes automatically
  the next time it's opened after the file is saved — no extra step needed.


short commands:-

cd frac_correlation_app

 .\env\Scripts\Activate.ps1 

 cd C:\Users\31980250\Desktop\dht_flare_project1\data_refresher
  python refresh.py --once

  Schedule every 10 minutes (Windows Task Scheduler — the cron equivalent):
  schtasks /Create /TN "FracRefresh" ^
    /TR "C:\Users\31980250\Desktop\dht_flare_project1\data_refresher\run_refresh.bat" ^
    /SC MINUTE /MO 10 /IT /RL LIMITED /F

  Test / check / remove the task:
  schtasks /Run    /TN "FracRefresh"                 # fire it now
  Get-Content .\refresh.log -Tail 20                 # see the result
  schtasks /Query  /TN "FracRefresh" /V /FO LIST     # inspect
  schtasks /Delete /TN "FracRefresh" /F              # remove