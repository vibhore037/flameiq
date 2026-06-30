# GO LIVE GUIDE — DHT Flare Intelligence

This is the step-by-step guide to take the prototype from "I can run
it once" to "it's monitoring continuously and operators can see a
live dashboard."

## STEP 0 — FIX THE PREDICTION ERROR FIRST

Your last run showed "No module named '\_loss'" in Step 4. This is a
scikit-learn version mismatch. Fix in ONE of these two ways before
doing anything else — without this, there is no live prediction to
display.

### Option A (preferred): Upgrade scikit-learn

```
pip install --upgrade scikit-learn
```

Then re-run `python run\_prototype.py` to confirm Step 4 now works.

### Option B (fallback): Retrain the model on your machine

```
python train\_model.py
```

This takes 1–3 minutes. It overwrites `models/model\_a.pkl` and
`models/feat\_cols.txt` using your local scikit-learn version, then
the original prototype runs without error.



## STEP 1 — INSTALL THE LIVE DEPENDENCIES

The live dashboard needs two extra libraries:

```
pip install -r requirements.txt
```

Or directly:

```
pip install streamlit plotly
```



## STEP 2 — TEST THE LIVE COMPONENTS INDIVIDUALLY

Before running them as a system, sanity-check each piece on its own.

### 2.1 Test a single live cycle

```
python live\_monitor.py --once
```

You should see something like:

```
\[2026-06-18 14:32:01] -- cycle start
   risk = 0.018  (smoothed = 0.018)  --  NORMAL
   flow = 0.0 kg/hr,  cost = Rs 0/hr
```

This proves the live prediction step works end to end. It also
creates `outputs/live\_log.csv` with one row.

### 2.2 Test the continuous monitor

```
python live\_monitor.py
```

Leave it running — every 60 seconds it should print one new line.
After 3–5 cycles, stop it with Ctrl+C. Check that
`outputs/live\_log.csv` now has 3–5 rows.

### 2.3 Test the dashboard

In another terminal/window, with the live\_log.csv populated:

```
streamlit run live\_dashboard.py
```

Your browser should open to http://localhost:8501 showing the
dashboard. You'll see the risk gauge, alert level, current cost,
and a trend chart (sparse at first, fills in as the monitor runs).



## STEP 3 — RUN BOTH CONTINUOUSLY

### Easy way (Windows): double-click `start\_live.bat`

This opens two windows:

* "DHT Live Monitor" — prints a new prediction every minute
* "DHT Live Dashboard" — running Streamlit; access it in any browser

To stop: close either window.

### Manual way (any OS): two separate terminals

Terminal 1:

```
python live\_monitor.py
```

Terminal 2:

```
python -m streamlit run live\_dashboard.py
```



## STEP 4 — MAKE THE DASHBOARD ACCESSIBLE TO OTHER OPERATORS

By default, Streamlit only listens on localhost (you can only see it on
the machine running it). To share it with other workstations on the
plant network:

```
streamlit run live\_dashboard.py --server.address 0.0.0.0
```

Or use the `start\_live.bat` file — it already includes this flag.

Then any operator on the same network can open a browser and go to:

```
http://<the-PC's-IP-address>:8501
```

To find the PC's IP address on Windows: open Command Prompt and run
`ipconfig`. Look for the "IPv4 Address" under your active network
adapter (usually `192.168.x.x` or `10.x.x.x`).

> \*\*IT/security note:\*\* if the corporate firewall blocks port 8501,
> ask IT to whitelist it on your machine for inbound LAN connections.
> The dashboard is read-only — it can't change anything in the
> historian — so it's a low-risk request.



## STEP 5 — KEEP IT RUNNING WHEN YOU LOG OFF (Windows Task Scheduler)

Option A and B below trade off simplicity vs robustness. Pick one.

### Option A: Use Windows Task Scheduler to run a single cycle every minute

This is the simplest production deployment. Task Scheduler runs
`live\_monitor.py --once` once a minute. The script exits immediately
after each run, so no long-running process to babysit.

1. Open Task Scheduler (Win+R, type `taskschd.msc`, Enter)
2. Action menu → "Create Task..."
3. **General tab:**

   * Name: `DHT Flare Monitor`
   * "Run whether user is logged on or not"
   * "Run with highest privileges"
4. **Triggers tab:**

   * "New..." → Schedule: Daily, Start: today, Recur every 1 day
   * Check "Repeat task every 1 minute, for a duration of Indefinitely"
5. **Actions tab:**

   * "New..." → "Start a program"
   * Program: `C:\\Path\\To\\Python\\python.exe` (run `where python` to find this)
   * Arguments: `live\_monitor.py --once`
   * Start in: `C:\\Users\\31980250\\Desktop\\dht\_flare\_project`
6. **Settings tab:**

   * "If the task is already running, then... Do not start a new instance"

The dashboard you'd still start manually (or also schedule its own
task to launch on system boot using a similar approach with
`streamlit run live\_dashboard.py`).

### Option B: Run live\_monitor.py as a long-running background process

For continuous operation that survives system idle but not reboot,
just leave the cmd window from `start\_live.bat` open. Pin it to your
secondary monitor.

For survive-a-reboot operation, package it with `nssm`
(Non-Sucking Service Manager) as a Windows service — that's a deeper
IT setup though, do this only after the prototype proves itself.



## STEP 6 — SWITCHING FROM EXCEL TO LIVE PI HISTORIAN

The prototype reads Excel because that's what you have today. When
you're ready for true real-time deployment from PI:

1. Install `PIconnect` library:

```
   pip install PIconnect
   ```

2. Open `scripts/data\_fetcher.py` and add a new function:

```python
   import PIconnect as PI

   def fetch\_from\_pi(minutes=90):
       """Live PI historian query — replaces Excel read in production."""
       tags = {pi\_tag: friendly for pi\_tag, friendly in config.TAG\_MAP.items()
               if pi\_tag not in \['Timestamp', 'Unnamed: 30', 'Unnamed: 29']}
       with PI.PIServer() as server:
           pi\_points = server.search(list(tags.keys()))
           # Pull last `minutes` of data
           data = {}
           for pt in pi\_points:
               vals = pt.recorded\_values(
                   start\_time=f"\*-{minutes}m", end\_time="\*"
               )
               data\[tags\[pt.name]] = vals
       df = pd.DataFrame(data)
       df.index.name = 'ts'
       return df.ffill().bfill()
   ```

3. In `live\_monitor.py`, change one line:

```python
   # from:
   from data\_fetcher import fetch\_latest\_window
   # to:
   from data\_fetcher import fetch\_from\_pi as fetch\_latest\_window
   ```

Nothing else changes. The feature engine, model, predictor, and
dashboard all keep working exactly the same way — that was the whole
point of separating concerns into modules.



## STEP 7 — WRITE RISK SCORE BACK TO PI AS A CALCULATED TAG (OPTIONAL)

Once running on live PI, you can also write the risk score back to
PI as a calculated tag, so it appears in all your existing
ProcessBook / PI Vision displays alongside other process tags:

```python
import PIconnect as PI

def write\_risk\_to\_pi(risk\_score, tag\_name="DHT\_FLARE\_RISK\_SCORE"):
    with PI.PIServer() as server:
        tag = server.search(tag\_name)\[0]
        tag.update\_value(risk\_score, time="\*")
```

Call this from inside `live\_monitor.run\_one\_cycle()` after computing
the risk. Your DCS engineer first has to create the empty PI tag
`DHT\_FLARE\_RISK\_SCORE` on the historian for you to write to.



## SUMMARY — THE FULL PRODUCTION STACK

```
┌─────────────────────────────────────────────────────┐
│  Historian (PI / PHD / Excel)                       │
└──────────────────┬──────────────────────────────────┘
                    │  (1) fetch\_latest\_window()
                    ▼
┌─────────────────────────────────────────────────────┐
│  scripts/data\_fetcher.py                            │
│  scripts/feature\_engine.py                          │
│  scripts/predictor.py                                │
└──────────────────┬──────────────────────────────────┘
                    │  (2) risk\_score + alert + flow
                    ▼
┌─────────────────────────────────────────────────────┐
│  live\_monitor.py        (runs every 60 sec)         │
│  appends to outputs/live\_log.csv                    │
└──────────────────┬──────────────────────────────────┘
                    │  (3) read latest rows
                    ▼
┌─────────────────────────────────────────────────────┐
│  live\_dashboard.py      (Streamlit web UI)          │
│  http://localhost:8501 / http://<ip>:8501           │
└─────────────────────────────────────────────────────┘
```

Each piece can be tested and replaced independently. The Excel-read
in `data\_fetcher.py` swaps to live PI in one line. The Streamlit
dashboard can be replaced with PI Vision, Grafana, Power BI, or
anything else that can read a CSV — without changing the rest of
the pipeline.

