# Barney Baseball League: turning on the 2027 season

Live tracking is built and tested, but it's switched off. Nothing changes on the site until you do the steps below.

## Once, now: upload these files to GitHub

Upload everything in this zip to the zosebaum-maker/barneyball repo, keeping the folders as they are:

- `index.html` (replaces the old one)
- `seasons.json`
- `data/2026/players.json` and `data/2026/draft.json`
- `scripts/update_stats.py`
- `.github/workflows/update-stats.yml`

Leave the old `players.json`, `draft.json` and `engine.js` where they are. The site still uses them as a backup.

Tip: GitHub's "Add file > Upload files" page accepts whole folders if you drag them in. The `.github` folder can be hidden on a Mac. Press Cmd+Shift+. in Finder to show it.

## Before Opening Day 2027

1. **Turn on the nightly update.** In the repo, go to Settings > Secrets and variables > Actions > Variables tab > New repository variable. Use the name `LIVE_SEASON` and the value `2027`.
2. **Allow it to save its work.** Go to Settings > Actions > General > Workflow permissions and pick "Read and write permissions".
3. **Add the 2027 draft.** Send Claude the draft, or create `data/2027/draft.json` in the same format as `data/2026/draft.json`.

On the first night after Opening Day, the update creates the 2027 season. The site then opens on 2027, and 2026/2027 buttons appear under the title.

To run an update right away, go to the Actions tab, open "Update stats" and click "Run workflow".

## During the season

- Every night at about 5:15 AM Eastern, the site gets the full stats, including new call-ups.
- Whenever someone opens the site, it also pulls up-to-the-minute totals from MLB. A line under the header shows "Live scores · updated 2:47 PM". If MLB can't be reached, the line says "Scores as of last night" instead.

## After the season

Once the last regular-season game is played, the update marks the season "final" by itself. You can delete the `LIVE_SEASON` variable in October to turn the update off.
