# quit-at-2000

Do chess players stop for the night when their rating gets to a round number? This is the code behind the Stat Snacks video "Why Chess Players Quit at 2000". It goes through 9.7 million Lichess games and checks how often people stop after a win, by the rating the win left them with.

The video: https://youtu.be/XMGo9i22U4k

## Running it

Needs Python 3 with numpy and zstandard:

```
pip install numpy zstandard
```

The games come from https://database.lichess.org, as one .pgn.zst file for each month. The video used the first 3 GB of October 2026, because the whole month is 31 GB. You can get the same part with:

```
curl -r 0-3221225471 -o lichess_db_standard_rated_2026-10.head3gb.pgn.zst https://database.lichess.org/standard/lichess_db_standard_rated_2026-10.pgn.zst
```

In Windows PowerShell write curl.exe instead of curl.

Put it in this folder, no need to unpack it, and run:

```
python quit_at_2000.py 2026-10.head3gb
```

The first run takes a few minutes and keeps the ratings and times in a games file, so after that it takes about a minute. It holds all the games in memory, about 3 GB for this file, so a whole month would need around ten times that.

To look around another rating:

```
python quit_at_2000.py 2026-10.head3gb --line 1800
```

## What it prints

```
9,833,642 games in the file, 9,733,970 used, 1,029,789 players, 8,333,798 wins

How many stop after a win, around 2000
  new rating      wins   stopped
   1975-1979    33,405     10.2%
   1980-1984    33,485      9.8%
   1985-1989    33,038      9.4%
   1990-1994    32,334      9.1%
   1995-1999    32,210      8.4%
   2000-2004    31,982     13.3%
   2005-2009    31,368     11.2%
   2010-2014    31,205     10.8%
   2015-2019    31,059     10.3%
   2020-2024    30,703     10.5%
   only 1999     6,499      8.5%
   only 2000     6,390     13.2%

Every round number, 5 points under it and 5 points from it up
  line    under     over   times
  1000    18.6%    21.7%    1.17
  1050    20.5%    20.4%    0.99
  1100    18.9%    21.0%    1.11
  1150    19.1%    19.3%    1.01
  1200    17.8%    20.2%    1.13
  1250    18.5%    18.9%    1.02
  1300    17.4%    19.7%    1.13
  1350    17.3%    17.7%    1.02
  1400    16.1%    18.5%    1.15
  1450    17.0%    16.7%    0.98
  1500    15.1%    17.6%    1.16
  1550    15.1%    16.0%    1.07
  1600    13.8%    16.6%    1.20
  1650    14.3%    14.8%    1.04
  1700    12.6%    15.7%    1.25
  1750    13.3%    13.5%    1.02
  1800    11.1%    14.8%    1.33
  1850    11.5%    12.4%    1.08
  1900     9.9%    13.4%    1.36
  1950    10.6%    11.2%    1.05
  2000     8.4%    13.3%    1.57
  2050     9.7%    10.7%    1.10
  2100     7.9%    12.4%    1.57
  2150     8.6%    10.1%    1.17
  2200     7.3%    12.5%    1.71
  2250     8.2%     9.7%    1.17
  2300     6.5%    12.1%    1.88
  2350     7.2%     8.9%    1.24
  2400     6.1%    12.6%    2.07
  2450     7.7%     9.0%    1.16
  2500     5.2%    12.5%    2.40

35,105 wins took somebody over 2000, and 14.1% of them stopped there
  played on: 38.7% were under 2000 at the end of the same session (29,626 counted)
  came back: 38.4% were under 2000 at the end of their next session (3,294 counted)

Stopped at 2000-2004 and played again within two days: 89.5% of 1,730
```

The round numbers are also in round_numbers_2026-10.head3gb.csv, and stops_2026-10.head3gb.csv has every step of 5 points from 1000 to 2549.

## How it works

- Somebody stopped if they didn't start another rated game, at any speed, for three hours. The last three hours of the file are left out, because the file ends before their three hours are up.
- It only looks at wins, in bullet, blitz and rapid. After a loss the jump at 2000 is much smaller.
- Games against bots, games without a result and games with no rating change recorded in the file are left out, and they don't count as playing on either. Wins worth more than 12 points are left out of the tables too, because those are mostly new accounts and their ratings still jump around.
- The part under the tables follows the wins that took somebody over 2000, or over the rating you gave with --line. A session is a run of games with less than three hours between them. For the ones who kept playing it checks where they were at the end of that session, and for the ones who stopped it checks the end of their next session at the same speed. The ones who never came back at that speed before the file ends aren't counted there, and neither are sessions that run into the last three hours.

## What it can't tell you

- Why people stop, because the file only has the times and the ratings.
- If stopping makes a difference to your rating. People chose to stop or to keep playing, so the two groups could be different in other ways.
- If anybody quits chess for good. The October file is a bit over three days long, and 9 out of 10 of the ones who stopped at 2000 were back within two days.

Careful with old months. In July 2014 the jump is barely there, but Lichess used to have one rating for all speeds, and around the end of that month it changed that and worked out the old games again for each speed, so the ratings in the file might not be the ones people saw on their screens.

## Data

Lichess open database, rated standard games, October 2026, the first 3 GB (1 Oct to 4 Oct). CC0.

Ashton Anderson and Etan Green found the same thing first, in 133 million games from another chess site: "Personal bests as reference points", PNAS, 2018, https://pmc.ncbi.nlm.nih.gov/articles/PMC5828569/
