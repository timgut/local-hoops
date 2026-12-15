# Local Hoops

One calendar feed of nearby varsity boys basketball games, built from each school's Bound link.

## Setup

1. Create a **public** GitHub repo named `local-hoops` with no README.
2. In the repo, go to Settings > Pages and set Source to **GitHub Actions**. Do this before pushing.
3. From this folder:

   ```
   git init -b main
   git add .
   git commit -m "Local hoops calendar"
   git remote add origin https://github.com/YOUR-USERNAME/local-hoops.git
   git push -u origin main
   ```

4. Open the Actions tab and wait for a green check.
5. In Google Calendar on the web: Other calendars > + > From URL, then paste
   `https://YOUR-USERNAME.github.io/local-hoops/local-hoops.ics`

## What it keeps

- Varsity games this season at a gym listed in `config.json`
- Named events at those gyms, such as the Hardwood Classic, as all-day entries

It skips Evanston games, TBD opponents, and postponed or canceled games. Repeats are merged.

## Changing things

Everything is in `config.json`:

- `feeds`: Bound links. Choose boys basketball, then copy the link.
- `gyms`: places you would drive to. The name must appear in Bound's location text.
- `skip_teams`: teams to leave out.
- `extra_games`: games not on Bound, as date and time, away team, home team. If Bound later
  lists the same two teams within 10 days, Bound's version wins. These do not update themselves.

## If a run fails

GitHub emails you. If only some feeds failed, the calendar was still published using the last
good copy of each in `cache/`. If one school keeps failing, make a new link on Bound.

## Each fall

Make new Bound links if the old ones stop showing games, clear `extra_games`, and re-enable the
workflow in the Actions tab if GitHub paused it (public repos pause after 60 days of inactivity).
