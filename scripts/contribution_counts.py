"""Read aggregate counts of voluntary training examples. Does not export user text."""

import argparse
import sqlite3
from pathlib import Path

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    db = sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)
    print(
        "Consenting accounts:",
        db.execute("select count(*) from training_consent").fetchone()[0],
    )
    for (
        model,
        rating,
        n,
    ) in db.execute("""select g.model,coalesce(f.rating,'unrated'),count(*) from guide_example g
      join training_consent c on c.user_id=g.user_id left join chat_feedback f on f.response_id=g.response_id
      group by g.model,f.rating"""):
        print(model, rating, n)
    for (
        row
    ) in db.execute("""select p.surface,count(*),sum(exists(select 1 from pick_outcome o
        where o.user_id=p.user_id and o.anime_id=p.anime_id and o.surface=p.surface
        and o.action in ('save','watching') and o.created_at>=p.created_at))
        from pick_outcome p join training_consent c on c.user_id=p.user_id
        where p.action='shown' group by p.surface"""):
        print(
            "Surface, unique exposed viewer/title pairs, later saved or started:", *row
        )
    for row in db.execute("""
        select g.model, g.prompt_version, p.action, count(*), count(distinct g.response_id)
        from guide_pick_outcome p join guide_example g on g.response_id=p.response_id
        join training_consent c on c.user_id=g.user_id and c.version=g.consent_version
        group by g.model, g.prompt_version, p.action order by 1, 2, 3
    """):
        print("Guide model, prompt version, card action, reply/title pairs, distinct replies:", *row)
