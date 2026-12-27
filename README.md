# Mission Recorder

Mission Recorder is a Windows app for reviewing EVE Online missions. It matches screenshots with GameLog entries, LogLite events, and text recognized by Windows OCR. Open the timeline in a browser and select an event to see the nearest frame. No web server is required.

The recorder guides you through each step while you control the game.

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

### Client and language settings

- For Eden, set `RECORDER_EDEN` to the full executable path and run `.\Start.ps1 -Client Eden`. If you configure both clients, use different executables.
- To use a different Python environment, set `RECORDER_PYTHON` to the full path to its python.exe. Environment variables set in PowerShell last for the current session.
- Use `-Lang ru` for Russian OCR. The recorder interface and report headings remain in English. Some objective and column recognition relies on English text. Check the frames when a result is uncertain.

## Review a recording

Open the local `INDEX.md` or the recording folder under `Samples`. The `review` state in `analysis.json` means the report is ready for manual review. If the state is `failed`, check the processing stage, OCR language, and whether the LogLite export belongs to the recorded session.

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

For an optional comparison, set `RECORDER_MISSIONS` to the path of a JSON catalog and pass a numeric mission ID with `-Mission`. The catalog must contain a `missions` array in the Eden career mission format. Recording works without a catalog.

## Privacy

The recorder stores data locally. A LogLite export may include earlier sessions. Screenshots, logs, and reports can contain character names, private messages, wallet details, timestamps, and process IDs. Keep `Samples`, `INDEX.md`, and raw reports private. Delete recordings you no longer need after analysis finishes.

The repository uses an explicit list of permitted files in `.gitignore`. Review new source files before adding their names to the list.

## Run tests without the game

The tests use temporary synthetic data. Run each script in a separate process.

```powershell
foreach ($test in Get-ChildItem test_*.py) {
    & .\.venv\Scripts\python.exe -B -X utf8 $test.FullName
    if ($LASTEXITCODE) { throw $test.Name }
}
```
