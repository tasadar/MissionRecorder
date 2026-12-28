# Mission Recorder

**Mission Recorder** is a Windows app for recording and analyzing EVE Online missions. It combines screenshots, GameLog entries, LogLite events, and text recognized by Windows OCR into a searchable timeline.

With a regular video recording, finding a specific event can mean scanning hours of footage. In Mission Recorder, you can search for the event in your browser and select it to see the nearest screenshot. No web server is required.

We use Mission Recorder to compare missions we've completed on Tranquility with their implementation in Eden. We check NPC spawns, objectives, triggers, rewards, and standings changes to identify discrepancies and verify bug fixes.

Structured reports help AI coding agents use fewer tokens when investigating bugs. For example, if a mission objective fails to update in Eden, an agent can start with the relevant events and screenshots from Tranquility and inspect only the log entries it needs.

The recorder guides you through each step while you control the game. It requires no packet interception, process memory reading, client modification, or gameplay automation.

## Recording a mission

| 1. Capture the offer | 2. Fly the mission |
| --- | --- |
| ![Recorder prompting you to show the mission offer and rewards](docs/offer.png) | ![Recorder prompting you to click Done after turning in the mission](docs/flight.png) |
| Open the offer in EVE so the recorder can read the mission details. | Keep recording through turn-in, then click **Done** to capture the final standings. |

The screenshots above use demo data.

## Sample report — Angel of Mercy (2 of 10)

**Did the same enemies appear after the acceleration gate?** Both groups had three ships. Comparing the NPC types revealed a difference that a simple count would have missed.

| NPC type | Tranquility recording | Eden mission definition at the time |
| --- | ---: | ---: |
| Corpii Follower | 2 | 3 |
| Corpii Worshipper | 1 | 0 |
| **Total** | **3** | **3** |

We used the gate activation in LogLite to find the arrival sequence, then checked the ship names in the recorded Overview. A second run would help determine whether the group composition varies before we change Eden's mission definition.

## Installation

Use Windows with PowerShell 7, Windows PowerShell 5.1, Python 3.12 with Tk, LogLite, and the Windows OCR language pack for your game client. Open PowerShell 7 in the project folder and run the following commands.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Record a mission

1. Make sure you have at least 3 GiB of free space. Close private windows and disable desktop notifications. Anything covering the game window can appear in screenshots.
2. Before signing in to the game, run the commands below. At the prompt, enter the full path to the Tranquility client executable without quotation marks.

   ```powershell
   $env:RECORDER_TQ = Read-Host "Full path to exefile.exe"
   .\Start.ps1 -Client TQ -Lang en-US
   ```

3. Check the client name and LogLite connection on the recorder panel. If LogLite does not start, open it from the official launcher.
4. While docked, click **Start**, return to the game, and follow the prompts. Keep the **Distance**, **Name**, and **Type** columns visible in the Overview.
5. Turn in the mission, click **Done**, and show your updated standings. Click **Stop**, then **Copy path**. In LogLite, choose **File → Export as text**, paste the path into the file name field, and save.
6. Wait for the recorder to verify the export. Close the panel when you are finished, or follow the prompts to record the next mission.

### Warp-in ranges

Keep Overview visible during arrival. **Warp-in ranges** in `overview.md` and `report.html` links to the first three frames within two seconds of LogLite's `StopWarpIndication`. The next gate activation ends the window immediately. A stop after an acceleration gate is marked `gate`. Other unnamed stops are marked `siteCandidate`. Check the mission and pocket before comparing TQ with Eden. Named travel destinations are skipped.

Only Overview distances in metres and kilometres are measured. AU rows are excluded. Compare the same objects at similar delays and pilot speeds. A displayed zero can mean contact with the gate. Ranges alone cannot determine direction or spawn coordinates. Missing readings can reflect OCR errors or a hidden tab.

`summary.json` stores separate frames in `measured.warpIns`, also available as `movement.json` → `warpIns`. Run the full analysis for older recordings to sample the extra frames. Reports-only mode uses existing OCR.

### Loot from wrecks, warehouses and containers

Select the loot source and open it in the English inventory icon view. Leave the inventory tree, Selected Item panel, item labels, stack numbers and **Loot All** visible for a second before taking the items. The analyzer searches every saved frame, including frames between regular OCR samples. It was tested with the blue inventory theme at 3840 × 2160. Different themes, UI scaling, hidden panels and list view can prevent detection.

Use the **Loot** timeline filter or **Loot by source** in the summary to check the original frame. Each entry describes one continuous opening. A second opening of the same object can repeat items. The observations show visible contents. Transfers to cargo are unverified. A question mark indicates missing evidence. Check rows marked **review** for an uncertain source, unreadable quantities, ambiguous names or missing stacks. A missing observation does not establish an empty wreck.

Each recording stores `sourceType`, `sourceName` and items in `loot.json`. Shortened names are expanded from a unique matching mission offer item or local catalog entry. The original label and evidence are retained as `ocrLabel` and `nameSource`. The catalog is optional. Set `RECORDER_CATALOG` to an Eden catalog SQLite file for read-only lookup.

In `summary.json`, see `measured.loot` for frame references, `derived.lootBySource` for totals across readable openings and `derived.lootByShip` for wrecks only. Rows marked for review are excluded. Rebuild an older calibrated recording with `./Analyze.ps1 -Run TQ-009 -ReportsOnly`, substituting its folder name. The first run scans saved frames for loot even when panel OCR is cached.

### Client and language settings

- For Eden, set `RECORDER_EDEN` to the full executable path and run `.\Start.ps1 -Client Eden`. If you configure both clients, use different executables.
- To use a different Python environment, set `RECORDER_PYTHON` to the full path to its python.exe. Environment variables set in PowerShell last for the current session.
- The worker inherits the PowerShell 7 executable from the startup script. For direct Python launches without PowerShell on PATH, set `RECORDER_PWSH` to the full path of pwsh.exe.
- The panel and reports are in English. Use `-Lang ru` to recognize text from the Russian game client. Some objective and column recognition relies on English text. Check the frames when a result is uncertain.

## Review a recording

Open the local `INDEX.md` or the recording folder under `Samples`. In `analysis.json`, `ready` means a mission was identified and `review` means the recording needs manual identification. Check the report for the separate catalog comparison results. If the state is `failed`, check the processing stage, OCR language, and whether the LogLite export belongs to the recorded session.

| File | Contents |
| --- | --- |
| `report.html` | Searchable timeline with links to frames |
| `play.html` | Frame playback with speed and navigation controls |
| `overview.md` | Mission summary, standings, rewards, and combat |
| `summary.json` | Structured observations and calculations |

Events close together in time may be unrelated. Use the original frames to verify suspected triggers.

### Run analysis again

Enter the folder name of a completed recording. Add `-ReportsOnly` to reuse cached OCR results.

```powershell
$run = Read-Host "Recording folder name"
.\Analyze.ps1 -Run $run
```

### Local settings

To keep your preferences between sessions, create an untracked `recorder.local.json` file next to Start.ps1. Use environment variable names as JSON keys, for example `{"RECORDER_EDEN_ROOT": "D:/Eden"}`. You can also set `RECORDER_TQ`, `RECORDER_EDEN`, `RECORDER_PYTHON` and `RECORDER_MISSIONS` there. Use forward slashes in paths. Environment variables take priority. Keep this file private.

## Match a regular mission

Show the agent conversation, the offer with the Objectives heading and the tracked title for several seconds each. The recorder checks the same title in all three panels and requires two distinct tracker frames. A follow-up offer alone does not replace the tracked mission.

With `RECORDER_EDEN_ROOT` pointing to EpochServer, the recorder reads the adjacent Data/catalog.sqlite in read-only mode. Set `RECORDER_CATALOG` to override its location. Without the database, the report still shows the recorded title and agent. Several IDs may share one title. The report lists candidates and compares only when the compatible definitions in missions-3662168.json agree. Regular missions skip the career pilot audit.

When titles coincide, the recorder compares the agent level, the opposing faction in the conversation and combat log, NPC names, objective text and overlapping three-word phrases from the briefing. It uses client dungeon difficulty when the installed mission has no level. The report lists the IDs supported by each signal. See `identity.resolution` in summary.json for all candidates. Conflicting evidence or indistinguishable variants leave the ID open.

## Compare regular mission recordings

After identifying a regular mission, the recorder adds **Map and comparison** to the timeline and overview. Open `comparison.html` offline to inspect the tracker, compare ranges since warp exit, and jump to the supporting frames. The catalog map shows the positions in the client data. Range measurements alone cannot establish bearings or spawn coordinates.

An Eden recording uses a completed TQ recording from the same Samples folder when the title, agent ID, level, client build and candidate mission IDs are compatible. Exact mission IDs take priority, followed by the latest capture. Without a reliable reference you still get a single recording report. If the reference becomes available later, rerun the analysis on the Eden recording with `-ReportsOnly`.

- `implementation.md` lists the route, rooms, guard assignments, objectives, rewards, uncertainties and regression checks.
- `implementation.json` includes the readings, changes in tracker controls, grouped client exceptions and evidence links. Exception summaries exclude raw messages, arguments and stack variables.
- `comparison.json` records the selected reference, other compatible runs, check results and tracker gaps. Review differences against the linked frames. The route and reward amounts can vary by offer.

The recorder checks for a blank objective independently of mission turn-in. It requires repeated readings of a visible card. Two simultaneous ranges on consecutive frames during a close pass give an estimated separation interval using the range difference and sum, with a margin for rounding and object radii. Duplicate or ambiguous targets are excluded from pair estimates.

These reports stay in the recording folder and can contain private information. The share ZIP excludes them.

## Match a career mission

Matching runs automatically after the LogLite export and during manual analysis. The bundled directory covers 100 career agents in 20 systems and 180 distinct stages across 20 chains in build 3662168. It contains public NPC identifiers, names, systems, divisions, and stage titles derived from the static NPC, station, solar system, and mission catalogs. English and Russian aliases are used for recognition.

Keep the agent name, home system, and full title with its stage number visible for a few seconds. The recorder looks for a complete mission heading in the offer, dialog, or objectives panel. It ignores agent lists and standings history when selecting the agent. If OCR finds conflicting evidence or cannot confirm the match, open the report to see why.

The report and INDEX.md show whether the match was automatic or manual. The identity field in summary.json includes the mission ID and stage. A match identifies the mission even when Eden is unavailable.

### Compare with Eden

To compare waves, NPC types, and gates, set the installation directory before starting the recorder. The server can be offline.

```powershell
$env:RECORDER_EDEN_ROOT = Read-Host "Eden installation or server source directory"
```

The recorder looks for `career-missions-3662168.json` in `content/Agents`, `src/Eden.World/Agents`, `Agents`, and the selected directory. To specify a file directly, set `RECORDER_MISSIONS` to its full path. This takes precedence over the directory. If the file is missing or the chain differs, the report explains why comparison was skipped.

### Correct a match

After analysis finishes, run the following command and pick the system, agent, and mission from the numbered lists. Press Enter to cancel. The recorder reuses existing events and saves your choice in the recording folder.

```powershell
$run = Read-Host "Recording folder name"
.\Analyze.ps1 -Run $run -Rematch -ChooseMission
```

- If you already know the ID, use `-Rematch -Mission 15111` instead. An ID alone does not identify a specific agent.
- Use `-Rematch -AutoMatch` to remove the manual choice and try OCR matching again.
- Use `-Rematch` on its own to refresh the comparison after configuring a catalog. Manual choices survive reanalysis.

## Share a mission for development

1. Click **Export ZIP** before recording or while the panel is waiting for the next mission. You can also run `python share.py` from the recorder folder without opening EVE. Select a recording and click **Refresh** if analysis is still running.
2. The preview includes mission data automatically. With **Filter personal data** unchecked (the default), recognized names, matching OCR panels and credit notifications can contain private information. Check the preview before sharing.
3. Check **Filter personal data** to hide unrecognized names and free text outside standings. This can hide NPC and mission names too. Both modes include the same standing snapshots, entity names, changes and reasons. Numeric rewards, credit amounts and mission IDs remain visible. Review the updated preview and click **Save ZIP**. Nothing is uploaded automatically.

The only file is `mission.json`. Its `privacy.personalDataFiltered` flag records the setting even when nothing was removed. The notice and counts describe the omissions. The timeline uses milliseconds from capture start. It includes combat, repairs, hostile icons, ranges, tracker changes, gate activations, rewards and wreck contents when available. The `labels` map resolves entity references in unfiltered exports. All observations are unverified. Payments can be unrelated, distances are relative to the pilot, tracks are provisional and timing alone cannot confirm a trigger. Neither mode attaches screenshots, raw log files or original reports.

## Privacy

The recorder stores data locally. A LogLite export may include earlier sessions. Screenshots, logs, and reports can contain character names, private messages, wallet details, timestamps, and process IDs. Keep `Samples`, `INDEX.md`, and raw reports private. Delete recordings you no longer need after analysis finishes.

The repository uses an explicit list of permitted files in `.gitignore`. Review new source files before adding their names to the list.

## Run tests without the game

The tests use temporary synthetic data. Run each script in a separate process.

```powershell
foreach ($test in 'test_cycle.py','test_index.py','test_log_status.py','test_missions.py','test_standalone.py') {
    & .\.venv\Scripts\python.exe -B -X utf8 $test
    if ($LASTEXITCODE) { throw $test }
}
```
