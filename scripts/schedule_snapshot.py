"""Export the public title identifiers and episode baselines used by a season review."""

import argparse
from datetime import date
import gzip
import json
from pathlib import Path
import sqlite3

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("database", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("start", type=date.fromisoformat)
    p.add_argument("end", type=date.fromisoformat)
    args = p.parse_args()
    if args.end <= args.start:
        p.error("Use an exclusive end date after the start.")
    db = sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("begin")
    titles = db.execute(
        "select id,anilist_id,mal_id,title,title_english,title_japanese,status,episodes,year from anime order by id"
    ).fetchall()
    # Include both sides of rows near the window so a dub repair cannot erase the broadcast.
    dates = (args.start.isoformat(), args.end.isoformat())
    episodes = db.execute(
        """select anime_id,episode_number,air_date_sub,air_date_dub,sub_source,dub_source
        from episode where (air_date_sub>=? and air_date_sub<?) or (air_date_dub>=? and air_date_dub<?)
        or sub_source='research_hold'""",
        dates + dates,
    ).fetchall()
    db.close()
    with gzip.open(args.output, "wt", encoding="utf8") as out:
        json.dump(dict(anime=titles, episodes=episodes), out, ensure_ascii=False)
    print(len(titles), "titles and", len(episodes), "episode rows")
